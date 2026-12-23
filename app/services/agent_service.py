"""Agent run use cases called by the API (async). The agent itself runs in the worker."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    AppError,
    ConflictError,
    ExternalServiceError,
    NotFoundError,
)
from app.models import AgentRun, Podcast
from app.models.enums import AgentRunStatus
from app.tasks.agents_task import resume_agent_task, run_agent_task
from app.tasks.queue import enqueue


async def _enqueue_or_fail(
    session: AsyncSession,
    run: AgentRun,
    task,
    *args,
) -> None:
    try:
        enqueue(task, *args)
    except ExternalServiceError as exc:
        run.status = AgentRunStatus.FAILED
        run.error_message = exc.detail
        await session.commit()
        raise


async def create_run(
    session: AsyncSession,
    message: str,
    podcast_ids: list[uuid.UUID],
    user_email: str | None,
) -> AgentRun:
    if podcast_ids:
        found = set(
            (
                await session.scalars(
                    select(Podcast.id).where(Podcast.id.in_(podcast_ids))
                )
            ).all()
        )

        missing = [str(pid) for pid in podcast_ids if pid not in found]

        if missing:
            raise AppError(
                f"Unknown podcast id(s): {', '.join(missing)}",
                "INVALID_PODCAST",
                400,
            )

    run = AgentRun(
        user_message=message,
        podcast_ids=[str(p) for p in podcast_ids],
        user_email=user_email,
        status=AgentRunStatus.QUEUED,
        thread_id=uuid.uuid4().hex,
        steps=[],
    )

    session.add(run)
    await session.commit()

    await _enqueue_or_fail(session, run, run_agent_task, str(run.id))
    return run


async def get_run(
    session: AsyncSession,
    run_id: uuid.UUID,
) -> AgentRun:
    run = await session.get(AgentRun, run_id)

    if run is None:
        raise NotFoundError("Agent run not found")

    return run


async def confirm_action(
    session: AsyncSession,
    run_id: uuid.UUID,
    approved: bool,
) -> AgentRun:
    run = await get_run(session, run_id)

    if run.status != AgentRunStatus.AWAITING_CONFIRMATION:
        raise ConflictError(
            "This run is not waiting for confirmation.",
            "NOT_AWAITING_CONFIRMATION",
        )

    run.status = AgentRunStatus.RUNNING
    # stops a second confirm while resuming
    await session.commit()

    await _enqueue_or_fail(
        session,
        run,
        resume_agent_task,
        str(run.id),
        approved,
    )

    return run


async def list_runs(
    session: AsyncSession,
    limit: int = 20,
) -> list[AgentRun]:
    return list(
        (
            await session.scalars(
                select(AgentRun)
                .order_by(AgentRun.created_at.desc())
                .limit(limit)
            )
        ).all()
    )
