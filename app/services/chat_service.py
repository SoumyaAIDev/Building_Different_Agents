"""Chat with one podcast and research across podcasts (async RAG)."""

import uuid
from collections import OrderedDict

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError
from app.models.enums import PodcastStatus
from app.rag.pipeline import GroundedAnswer, build_answer_messages
from app.rag.retriever import RetrievedChunk, search_chunks_async
from app.schemas.chat import SourceOut
from app.schemas.research import PodcastMatch
from app.services.llm import get_llm
from app.services.podcast_service import get_podcast_or_404

NO_RESULTS = "I couldn't find anything about that in the podcast transcripts."
RESEARCH_HINT = (
    "\n\nThis is research across several podcasts: group the answer by podcast "
    "and name each podcast you use."
)


def to_sources(
    chunks: list[RetrievedChunk],
    cited: set[int],
) -> list[SourceOut]:
    """Convert retrieved chunks to API sources. Cited sources come first."""
    sources = [
        SourceOut(
            index=i,
            chunk_id=c.chunk_id,
            podcast_id=c.podcast_id,
            podcast_title=c.podcast_title,
            snippet=c.content[:600],
            start_seconds=c.start_seconds,
            end_seconds=c.end_seconds,
            timestamp_label=c.timestamp_label,
            youtube_url=c.youtube_url,
            score=round(c.score, 4),
            cited=i in cited,
        )
        for i, c in enumerate(chunks, start=1)
    ]
    return sorted(sources, key=lambda s: (not s.cited, s.index))


async def _answer(
    session: AsyncSession,
    question: str,
    podcast_ids: list[uuid.UUID] | None,
    top_k: int,
    history: list[dict] | None,
    research: bool,
) -> tuple[GroundedAnswer, list[RetrievedChunk]]:
    llm = get_llm()
    vector = await llm.aembed_query(question)

    chunks = await search_chunks_async(
        session,
        question,
        vector,
        podcast_ids,
        top_k,
    )

    if not chunks:
        return (
            GroundedAnswer(
                answer=NO_RESULTS,
                found_in_sources=False,
                cited_sources=[],
            ),
            [],
        )

    messages = build_answer_messages(question, chunks, history)

    if research:
        messages[-1]["content"] += RESEARCH_HINT

    result = await llm.astructured(messages, GroundedAnswer)

    if not result.found_in_sources:
        result.cited_sources = []

    return result, chunks


async def chat_with_podcast(
    session: AsyncSession,
    podcast_id: uuid.UUID,
    question: str,
    history: list[dict],
    top_k: int,
) -> tuple[GroundedAnswer, list[SourceOut]]:
    podcast = await get_podcast_or_404(session, podcast_id)

    if podcast.status != PodcastStatus.COMPLETED:
        raise ConflictError(
            "This podcast is still processing. Try again when it is completed.",
            "PODCAST_NOT_READY",
        )

    result, chunks = await _answer(
        session,
        question,
        [podcast_id],
        top_k,
        history,
        research=False,
    )

    return result, to_sources(chunks, set(result.cited_sources))


async def research(
    session: AsyncSession,
    query: str,
    podcast_ids: list[uuid.UUID],
    top_k: int,
) -> tuple[GroundedAnswer, list[SourceOut], list[PodcastMatch]]:
    result, chunks = await _answer(
        session,
        query,
        podcast_ids or None,
        top_k,
        None,
        research=True,
    )

    sources = to_sources(chunks, set(result.cited_sources))
    matches: OrderedDict[uuid.UUID, PodcastMatch] = OrderedDict()

    for source in sources:
        if source.podcast_id not in matches:
            matches[source.podcast_id] = PodcastMatch(
                podcast_id=source.podcast_id,
                title=source.podcast_title,
                source_count=0,
            )

        matches[source.podcast_id].source_count += 1

    return result, sources, list(matches.values())