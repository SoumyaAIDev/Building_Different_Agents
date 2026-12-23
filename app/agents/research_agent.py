"""Start and resume agent runs (called by Celery tasks).

The graph's state is saved in PostgreSQL by LangGraph's PostgresSaver, keyed by the run's
thread_id. That is how a run can pause for approval and continue later, even after a restart.
"""

import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.graph import REJECTED, build_graph
from app.agents.prompts import AGENT_SYSTEM_PROMPT
from app.agents.state import AgentContext
from app.agents.tools import SEND_EMAIL, build_tools
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.database.connection import sync_session
from app.models import AgentRun, Podcast
from app.models.enums import AgentRunStatus

logger = logging.getLogger(__name__)
_checkpointer_ready = False


def get_chat_model() -> BaseChatModel:
    """The LLM that drives the agent. Tests replace this function with a fake model."""
    settings = get_settings()
    if not settings.openai_api_key:
        raise AppError("OPENAI_API_KEY is not set in .env", "CONFIG_ERROR", 500)

    return ChatOpenAI(
        model=settings.llm_model,
        temperature=0,
        timeout=settings.openai_timeout_seconds,
        max_retries=settings.openai_max_retries,
        api_key=settings.openai_api_key.get_secret_value(),
    )


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _short(value, limit: int = 800):
    """Trim long strings inside tool args/results before saving them as step logs."""
    if isinstance(value, str):
        return value if len(value) <= limit else value[:limit] + "..."
    if isinstance(value, dict):
        return {k: _short(v, limit) for k, v in value.items()}
    if isinstance(value, list):
        return [_short(v, limit) for v in value]
    return value


def _system_prompt(session: Session, ctx: AgentContext) -> str:
    query = select(Podcast).order_by(Podcast.created_at.desc()).limit(30)

    if ctx.podcast_ids:
        query = select(Podcast).where(Podcast.id.in_(ctx.podcast_ids))

    podcasts = session.scalars(query).all()
    listing = (
        "\n".join(
            f"- {p.id} | {p.title or 'Untitled'} | {p.status}"
            for p in podcasts
        )
        or "- (none yet)"
    )
    email = ctx.user_email or "not provided (you cannot send email)"

    return AGENT_SYSTEM_PROMPT.format(
        podcast_list=listing,
        email_line=email,
    )


@contextmanager
def _compiled_graph(session: Session, run: AgentRun) -> Iterator:
    global _checkpointer_ready

    ctx = AgentContext(
        run_id=run.id,
        podcast_ids=[uuid.UUID(p) for p in run.podcast_ids],
        user_email=run.user_email,
    )

    with PostgresSaver.from_conn_string(
        get_settings().checkpoint_conninfo
    ) as saver:
        if not _checkpointer_ready:
            saver.setup()  # creates LangGraph's own checkpoint tables once
            _checkpointer_ready = True

        yield build_graph(
            get_chat_model(),
            build_tools(ctx),
            _system_prompt(session, ctx),
            saver,
        )


def _record(session: Session, run: AgentRun, update: dict) -> None:
    """Turn one graph update into step logs the UI can show live."""
    steps = [dict(step) for step in run.steps]
    by_id = {s["id"]: s for s in steps}

    for node, payload in update.items():
        if not isinstance(payload, dict):
            continue  # e.g. the "__interrupt__" marker

        for message in payload.get("messages", []):
            if isinstance(message, AIMessage):
                for call in message.tool_calls:
                    waiting = call["name"] == SEND_EMAIL
                    steps.append(
                        {
                            "id": call["id"],
                            "tool": call["name"],
                            "args": _short(call["args"]),
                            "status": (
                                "awaiting_approval" if waiting else "running"
                            ),
                            "result_preview": None,
                            "started_at": _now(),
                        }
                    )

            elif isinstance(message, ToolMessage) and message.tool_call_id in by_id:
                step = by_id[message.tool_call_id]
                content = str(message.content)

                step["status"] = (
                    "rejected"
                    if content == REJECTED
                    else "error"
                    if content.startswith("Error")
                    else "done"
                )
                step["result_preview"] = _short(content, 500)
                step["finished_at"] = _now()

    run.steps = steps
    session.commit()


def _drive(session: Session, run: AgentRun, graph, graph_input) -> None:
    settings = get_settings()
    config = {
        "configurable": {"thread_id": run.thread_id},
        "recursion_limit": settings.agent_recursion_limit,
    }

    for update in graph.stream(graph_input, config, stream_mode="updates"):
        _record(session, run, update)

    snapshot = graph.get_state(config)

    if snapshot.next:
        # the graph stopped at interrupt(): waiting for a human
        interrupts = [
            i
            for task in snapshot.tasks
            for i in task.interrupts
        ]
        run.pending_action = interrupts[0].value if interrupts else None
        run.status = AgentRunStatus.AWAITING_CONFIRMATION
    else:
        final = next(
            (
                m
                for m in reversed(snapshot.values["messages"])
                if isinstance(m, AIMessage)
            ),
            None,
        )
        run.final_output = str(final.content) if final else ""
        run.pending_action = None
        run.status = AgentRunStatus.COMPLETED

    session.commit()


def _fail(session: Session, run_id: uuid.UUID, exc: Exception) -> None:
    logger.exception("Agent run %s failed", run_id)
    session.rollback()

    run = session.get(AgentRun, run_id)
    if run is not None:
        run.status = AgentRunStatus.FAILED
        run.error_message = str(exc)[:1000]
        session.commit()


def start_run(run_id: uuid.UUID) -> None:
    with sync_session() as session:
        run = session.get(AgentRun, run_id)

        if run is None or run.status != AgentRunStatus.QUEUED:
            return

        run.status = AgentRunStatus.RUNNING
        session.commit()

        try:
            with _compiled_graph(session, run) as graph:
                _drive(
                    session,
                    run,
                    graph,
                    {"messages": [HumanMessage(content=run.user_message)]},
                )
        except Exception as exc:
            _fail(session, run_id, exc)


def resume_run(run_id: uuid.UUID, approved: bool) -> None:
    with sync_session() as session:
        run = session.get(AgentRun, run_id)

        if run is None:
            return

        run.pending_action = None
        session.commit()

        try:
            with _compiled_graph(session, run) as graph:
                _drive(
                    session,
                    run,
                    graph,
                    Command(resume={"approved": approved}),
                )
        except Exception as exc:
            _fail(session, run_id, exc)