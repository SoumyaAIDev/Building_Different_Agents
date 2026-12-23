"""Podcast, transcript, chunk and summary tables."""

import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Computed,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.enums import PodcastStatus

# Must match the embedding model's output size (text-embedding-3-small = 1536).
EMBEDDING_DIM = 1536


class Podcast(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "podcasts"

    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    youtube_video_id: Mapped[str | None] = mapped_column(String(16), unique=True)
    youtube_url: Mapped[str | None] = mapped_column(String(500))
    title: Mapped[str | None] = mapped_column(String(500))
    channel_name: Mapped[str | None] = mapped_column(String(300))
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    language: Mapped[str | None] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(
        String(32),
        default=PodcastStatus.QUEUED,
        nullable=False,
    )
    progress: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    audio_path: Mapped[str | None] = mapped_column(
        String(1000)
    )  # uploaded file on disk

    transcript: Mapped["Transcript | None"] = relationship(
        back_populates="podcast",
        cascade="all, delete-orphan",
        passive_deletes=True,
        uselist=False,
    )
    summary: Mapped["Summary | None"] = relationship(
        back_populates="podcast",
        cascade="all, delete-orphan",
        passive_deletes=True,
        uselist=False,
    )

    __table_args__ = (
        Index("ix_podcasts_status_created", "status", "created_at"),
    )


class Transcript(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "transcripts"

    podcast_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("podcasts.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    full_text: Mapped[str] = mapped_column(Text, nullable=False)
    segments: Mapped[list[dict]] = mapped_column(
        JSONB,
        nullable=False,
    )  # [{start, end, text}]
    word_count: Mapped[int] = mapped_column(Integer, nullable=False)

    podcast: Mapped[Podcast] = relationship(back_populates="transcript")


class TranscriptChunk(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "transcript_chunks"

    podcast_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("podcasts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    start_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    end_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False)
    embedding: Mapped[list[float] | None] = mapped_column(
        Vector(EMBEDDING_DIM)
    )

    # Filled by PostgreSQL itself from `content`, so it can never get out of sync.
    search_tsv = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english', content)", persisted=True),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "podcast_id",
            "chunk_index",
            name="uq_chunk_podcast_index",
        ),
        Index(
            "ix_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        Index(
            "ix_chunks_search_tsv",
            "search_tsv",
            postgresql_using="gin",
        ),
    )


class Summary(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "summaries"

    podcast_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("podcasts.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    short_summary: Mapped[str] = mapped_column(Text, nullable=False)
    detailed_summary: Mapped[str] = mapped_column(Text, nullable=False)
    insights: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
    )  # PodcastInsights as JSON
    model_name: Mapped[str] = mapped_column(String(100), nullable=False)

    podcast: Mapped[Podcast] = relationship(back_populates="summary")