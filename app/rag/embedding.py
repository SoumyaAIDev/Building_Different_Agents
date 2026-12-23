"""Embed chunks and store them in PostgreSQL (worker side)."""

import uuid

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.models import TranscriptChunk
from app.rag.chunking import Chunk
from app.services.llm import get_llm


def store_chunks_with_embeddings(
    session: Session,
    podcast_id: uuid.UUID,
    chunks: list[Chunk],
) -> int:
    """Replace a podcast's chunks with new ones and their embeddings. Returns the count."""
    vectors = get_llm().embed([chunk.content for chunk in chunks]) if chunks else []

    session.execute(
        delete(TranscriptChunk).where(
            TranscriptChunk.podcast_id == podcast_id
        )
    )

    session.add_all(
        [
            TranscriptChunk(
                podcast_id=podcast_id,
                chunk_index=chunk.index,
                content=chunk.content,
                start_seconds=chunk.start_seconds,
                end_seconds=chunk.end_seconds,
                token_count=chunk.token_count,
                embedding=vector,
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
    )

    return len(chunks)