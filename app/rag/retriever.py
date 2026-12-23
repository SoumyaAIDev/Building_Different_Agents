"""Hybrid retrieval in one SQL query: vector search + keyword search + Reciprocal Rank Fusion.

- Vector search (pgvector, cosine distance) finds chunks with similar MEANING.
- Keyword search (PostgreSQL full-text) finds chunks with the same WORDS (names, tools).
- RRF merges both ranked lists: score = sum(1 / (k + rank)) over the lists a chunk appears in.

The same statement runs on the async session (API) and the sync session (worker/agent).
"""

import uuid
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import TextClause, bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.utils.time_format import format_timestamp, youtube_link

SearchMode = Literal["hybrid", "vector"]


@dataclass
class RetrievedChunk:
    chunk_id: uuid.UUID
    podcast_id: uuid.UUID
    podcast_title: str | None
    youtube_video_id: str | None
    content: str
    start_seconds: float
    end_seconds: float
    score: float
    similarity: float

    @property
    def timestamp_label(self) -> str:
        return format_timestamp(self.start_seconds)

    @property
    def youtube_url(self) -> str | None:
        return youtube_link(self.youtube_video_id, self.start_seconds)


_FILTER = "(:all_podcasts OR c.podcast_id = ANY(:podcast_ids))"

_VECTOR_CTE = f"""
vec AS (
    SELECT c.id, ROW_NUMBER() OVER (ORDER BY c.embedding <=> CAST(:qvec AS vector)) AS rank
    FROM transcript_chunks c
    WHERE c.embedding IS NOT NULL AND {_FILTER}
    ORDER BY c.embedding <=> CAST(:qvec AS vector)
    LIMIT :candidates
)"""

# plainto_tsquery joins words with AND; we swap to OR so questions match partially.
_KEYWORD_CTE = f"""
kw AS (
    SELECT c.id, ROW_NUMBER() OVER (ORDER BY ts_rank_cd(c.search_tsv, q.query) DESC) AS rank
    FROM transcript_chunks c,
         (SELECT CAST(replace(CAST(plainto_tsquery('english', :qtext) AS text), '&', '|') AS tsquery)
            AS query) q
    WHERE c.search_tsv @@ q.query AND {_FILTER}
    ORDER BY ts_rank_cd(c.search_tsv, q.query) DESC
    LIMIT :candidates
)"""


def build_search_statement(mode: SearchMode) -> TextClause:
    lists = "SELECT id, rank FROM vec" + (
        " UNION ALL SELECT id, rank FROM kw" if mode == "hybrid" else ""
    )
    ctes = _VECTOR_CTE + ("," + _KEYWORD_CTE if mode == "hybrid" else "")

    sql = f"""
WITH {ctes},
fused AS (
    SELECT id, SUM(1.0 / (:rrf_k + rank)) AS score
    FROM ({lists}) ranked
    GROUP BY id
)
SELECT c.id AS chunk_id, c.podcast_id, p.title AS podcast_title, p.youtube_video_id,
       c.content, c.start_seconds, c.end_seconds, f.score,
       1 - (c.embedding <=> CAST(:qvec AS vector)) AS similarity
FROM fused f
JOIN transcript_chunks c ON c.id = f.id
JOIN podcasts p ON p.id = c.podcast_id
ORDER BY f.score DESC, c.start_seconds
LIMIT :top_k
"""

    return text(sql).bindparams(
        bindparam("podcast_ids", type_=ARRAY(UUID(as_uuid=True)))
    )


def _params(
    query_text: str,
    query_vector: list[float],
    podcast_ids: list[uuid.UUID] | None,
    top_k: int,
) -> dict:
    settings = get_settings()

    return {
        "qvec": "[" + ",".join(f"{v:.7f}" for v in query_vector) + "]",
        "qtext": query_text,
        "all_podcasts": not podcast_ids,
        "podcast_ids": list(podcast_ids or []),
        "candidates": max(settings.retrieval_candidates, top_k),
        "rrf_k": settings.rrf_k,
        "top_k": top_k,
    }


def _rows_to_chunks(rows) -> list[RetrievedChunk]:
    return [
        RetrievedChunk(
            chunk_id=r.chunk_id,
            podcast_id=r.podcast_id,
            podcast_title=r.podcast_title,
            youtube_video_id=r.youtube_video_id,
            content=r.content,
            start_seconds=float(r.start_seconds),
            end_seconds=float(r.end_seconds),
            score=float(r.score),
            similarity=float(r.similarity),
        )
        for r in rows
    ]


async def search_chunks_async(
    session: AsyncSession,
    query_text: str,
    query_vector: list[float],
    podcast_ids: list[uuid.UUID] | None = None,
    top_k: int = 5,
    mode: SearchMode = "hybrid",
) -> list[RetrievedChunk]:
    result = await session.execute(
        build_search_statement(mode),
        _params(query_text, query_vector, podcast_ids, top_k),
    )

    return _rows_to_chunks(result.all())


def search_chunks_sync(
    session: Session,
    query_text: str,
    query_vector: list[float],
    podcast_ids: list[uuid.UUID] | None = None,
    top_k: int = 5,
    mode: SearchMode = "hybrid",
) -> list[RetrievedChunk]:
    result = session.execute(
        build_search_statement(mode),
        _params(query_text, query_vector, podcast_ids, top_k),
    )

    return _rows_to_chunks(result.all())