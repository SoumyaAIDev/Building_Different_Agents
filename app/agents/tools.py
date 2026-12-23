"""The 8 tools the agent can call. Each tool opens its own database session.

Tools return text (also for errors), so the agent can read the problem and recover.
"""

import json
import uuid
from collections.abc import Callable

from langchain_core.tools import BaseTool, tool
from sqlalchemy import select

from app.agents import prompts
from app.agents.state import AgentContext
from app.core.config import get_settings
from app.database.connection import sync_session
from app.models import Podcast, ResearchReport, Summary, Transcript
from app.rag.pipeline import format_sources
from app.rag.retriever import search_chunks_sync
from app.services.email_service import EmailError, send_email as smtp_send
from app.services.llm import get_llm
from app.utils.time_format import format_timestamp, parse_timestamp

MAX_TRANSCRIPT_CHARS = 12_000
SEND_EMAIL = "send_email"


def _uuid(value: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value).strip())
    except ValueError:
        return None


def _transcript_with_times(
    segments: list[dict],
    every_seconds: int = 60,
) -> str:
    """Join segments, adding a [mm:ss] marker about once a minute."""
    parts, next_mark = [], 0.0
    for seg in segments:
        if seg["start"] >= next_mark:
            parts.append(f"\n[{format_timestamp(seg['start'])}] ")
            next_mark = seg["start"] + every_seconds
        parts.append(seg["text"] + " ")
    return "".join(parts).strip()


def build_tools(ctx: AgentContext) -> list[BaseTool]:
    """Create the tools for one run. They 'close over' ctx, so the LLM can't change it."""
    settings = get_settings()

    def scope(podcast_id: str | None) -> list[uuid.UUID] | None:
        if podcast_id:
            pid = _uuid(podcast_id)
            return [pid] if pid else []
        return ctx.podcast_ids or None  # None = all podcasts

    @tool
    def get_transcript(podcast_id: str) -> str:
        """Get a podcast's title and transcript with [mm:ss] time markers (long ones are trimmed)."""
        pid = _uuid(podcast_id)
        if pid is None:
            return "Error: podcast_id must be a UUID."
        with sync_session() as session:
            podcast = session.get(Podcast, pid)
            transcript = session.scalar(
                select(Transcript).where(Transcript.podcast_id == pid)
            )
            if podcast is None or transcript is None:
                return "Error: podcast or transcript not found."
            text = _transcript_with_times(transcript.segments)
            note = ""
            if len(text) > MAX_TRANSCRIPT_CHARS:
                text = text[:MAX_TRANSCRIPT_CHARS]
                note = "\n\n[Transcript trimmed. Use search_chunks or summarize_section for later parts.]"
            return (
                f"Title: {podcast.title}\n"
                f"Duration: {format_timestamp(podcast.duration_seconds or 0)}\n\n"
                f"{text}{note}"
            )

    @tool
    def search_chunks(
        query: str,
        podcast_id: str | None = None,
    ) -> str:
        """Search transcripts by meaning and keywords. Leave podcast_id empty to search all podcasts in scope."""
        ids = scope(podcast_id)
        if ids == []:
            return "Error: podcast_id must be a UUID."
        with sync_session() as session:
            chunks = search_chunks_sync(
                session,
                query,
                get_llm().embed_query(query),
                ids,
                top_k=settings.retrieval_top_k,
            )
        if not chunks:
            return "No matching passages found."
        lines = [
            f"[{i}] {c.podcast_title} | podcast_id={c.podcast_id} | {c.timestamp_label}"
            f"{' | ' + c.youtube_url if c.youtube_url else ''}\n{c.content}"
            for i, c in enumerate(chunks, start=1)
        ]
        return "\n\n".join(lines)

    @tool
    def summarize_section(
        podcast_id: str,
        start_time: str,
        end_time: str,
    ) -> str:
        """Summarise the part of a podcast between two times ('12:30' or seconds)."""
        pid = _uuid(podcast_id)
        try:
            start, end = parse_timestamp(start_time), parse_timestamp(end_time)
        except ValueError as exc:
            return f"Error: {exc}"
        if pid is None or end <= start:
            return "Error: need a valid podcast_id and end_time after start_time."
        with sync_session() as session:
            transcript = session.scalar(
                select(Transcript).where(Transcript.podcast_id == pid)
            )
        if transcript is None:
            return "Error: transcript not found."
        text = " ".join(
            s["text"]
            for s in transcript.segments
            if s["end"] > start and s["start"] < end
        )
        if not text:
            return "No speech found in that time range."
        summary = get_llm().chat(
            [
                {"role": "system", "content": prompts.SECTION_SUMMARY_PROMPT},
                {"role": "user", "content": text[:30_000]},
            ],
            model=settings.llm_small_model,
        )
        return f"Summary of {format_timestamp(start)}-{format_timestamp(end)}:\n{summary}"

    @tool
    def extract_action_items(podcast_id: str) -> str:
        """Get the action items and practical advice from a podcast."""
        pid = _uuid(podcast_id)
        if pid is None:
            return "Error: podcast_id must be a UUID."
        with sync_session() as session:
            summary = session.scalar(
                select(Summary).where(Summary.podcast_id == pid)
            )
            if summary and summary.insights.get("action_items"):
                return "\n".join(
                    f"{i}. {item}"
                    for i, item in enumerate(
                        summary.insights["action_items"],
                        start=1,
                    )
                )
            transcript = session.scalar(
                select(Transcript).where(Transcript.podcast_id == pid)
            )
        if transcript is None:
            return "Error: podcast not found or not processed yet."
        return get_llm().chat(
            [
                {"role": "system", "content": prompts.ACTION_ITEMS_PROMPT},
                {"role": "user", "content": transcript.full_text[:30_000]},
            ],
            model=settings.llm_small_model,
        )

    @tool
    def extract_recommendations(podcast_id: str) -> str:
        """Get the books, resources, tools and technologies recommended or mentioned in a podcast."""
        pid = _uuid(podcast_id)
        if pid is None:
            return "Error: podcast_id must be a UUID."
        with sync_session() as session:
            summary = session.scalar(
                select(Summary).where(Summary.podcast_id == pid)
            )
        if summary is None:
            return "Error: summary not ready for this podcast."
        resources = summary.insights.get("resources", [])
        techs = summary.insights.get("technologies", [])
        lines = ["Resources:"] + [
            f"- {r['title']} ({r['kind']}): {r['mentioned_context']}"
            for r in resources
        ]
        lines += ["", "Technologies and tools:"] + [f"- {t}" for t in techs]
        return "\n".join(lines) if resources or techs else "No resources or tools were mentioned."

    @tool
    def compare_podcasts(podcast_ids: list[str]) -> str:
        """Compare two or more podcasts (topics, agreements, differences, unique insights)."""
        ids = [pid for pid in (_uuid(p) for p in podcast_ids) if pid]
        if len(ids) < 2:
            return "Error: give at least two valid podcast ids."
        with sync_session() as session:
            rows = session.execute(
                select(Podcast.title, Summary.detailed_summary, Summary.insights)
                .join(Summary, Summary.podcast_id == Podcast.id)
                .where(Podcast.id.in_(ids))
            ).all()
        if len(rows) < 2:
            return "Error: fewer than two of these podcasts have summaries."
        material = "\n\n".join(
            f"## {title}\nTopics: {', '.join(ins.get('main_topics', []))}\n{detail}"
            for title, detail, ins in rows
        )
        return get_llm().chat(
            [
                {"role": "system", "content": prompts.COMPARE_PROMPT},
                {"role": "user", "content": material},
            ]
        )

    @tool
    def generate_research_report(query: str) -> str:
        """Write and save a cited research report answering a question across the podcasts in scope."""
        with sync_session() as session:
            chunks = search_chunks_sync(
                session,
                query,
                get_llm().embed_query(query),
                ctx.podcast_ids or None,
                top_k=10,
            )
            if not chunks:
                return "No relevant passages found; no report was created."
            report = get_llm().chat(
                [
                    {"role": "system", "content": prompts.REPORT_PROMPT},
                    {
                        "role": "user",
                        "content": (
                            f"Sources:\n\n{format_sources(chunks)}"
                            f"\n\nResearch question: {query}"
                        ),
                    },
                ]
            )
            sources = [
                {
                    "index": i,
                    "podcast_id": str(c.podcast_id),
                    "podcast_title": c.podcast_title,
                    "timestamp": c.timestamp_label,
                    "youtube_url": c.youtube_url,
                }
                for i, c in enumerate(chunks, start=1)
            ]
            saved = ResearchReport(
                agent_run_id=ctx.run_id,
                query=query,
                podcast_ids=[str(p) for p in ctx.podcast_ids],
                report_markdown=report,
                sources=sources,
            )
            session.add(saved)
            session.commit()
            return (
                f"{report}\n\nSources: {json.dumps(sources)}"
                f"\n(Report saved with id {saved.id})"
            )

    @tool
    def send_email(recipient: str, subject: str, content: str) -> str:
        """Email the user. Only runs after a human approves it."""
        if not ctx.user_email:
            return "Error: the user did not provide an email address."
        if recipient.strip().lower() != ctx.user_email.lower():
            return f"Error: emails can only be sent to the user's address ({ctx.user_email})."
        try:
            smtp_send(ctx.user_email, subject[:200], content)
        except EmailError as exc:
            return f"Error: {exc}"
        return f"Email sent to {ctx.user_email}."

    return [
        get_transcript,
        search_chunks,
        summarize_section,
        extract_action_items,
        extract_recommendations,
        compare_podcasts,
        generate_research_report,
        send_email,
    ]