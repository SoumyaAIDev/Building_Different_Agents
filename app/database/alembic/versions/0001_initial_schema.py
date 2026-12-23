"""Initial schema: pgvector extension and all tables.

Revision ID: 0001
Revises:
Create Date: 2026-11-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EMBEDDING_DIM = 1536


def _timestamps(updated: bool = True) -> list[sa.Column]:
    cols = [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        )
    ]
    if updated:
        cols.append(
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            )
        )
    return cols


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "podcasts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("source_type", sa.String(32), nullable=False),
        sa.Column("youtube_video_id", sa.String(16), unique=True),
        sa.Column("youtube_url", sa.String(500)),
        sa.Column("title", sa.String(500)),
        sa.Column("channel_name", sa.String(300)),
        sa.Column("duration_seconds", sa.Integer()),
        sa.Column("language", sa.String(16)),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_message", sa.Text()),
        sa.Column("audio_path", sa.String(1000)),
        *_timestamps(),
    )
    op.create_index(
        "ix_podcasts_status_created",
        "podcasts",
        ["status", "created_at"],
    )

    op.create_table(
        "transcripts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "podcast_id",
            sa.Uuid(),
            sa.ForeignKey("podcasts.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("full_text", sa.Text(), nullable=False),
        sa.Column("segments", postgresql.JSONB(), nullable=False),
        sa.Column("word_count", sa.Integer(), nullable=False),
        *_timestamps(),
    )

    op.create_table(
        "transcript_chunks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "podcast_id",
            sa.Uuid(),
            sa.ForeignKey("podcasts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("start_seconds", sa.Float(), nullable=False),
        sa.Column("end_seconds", sa.Float(), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=False),
        sa.Column("embedding", Vector(EMBEDDING_DIM)),
        sa.Column(
            "search_tsv",
            postgresql.TSVECTOR(),
            sa.Computed("to_tsvector('english', content)", persisted=True),
        ),
        *_timestamps(updated=False),
        sa.UniqueConstraint(
            "podcast_id",
            "chunk_index",
            name="uq_chunk_podcast_index",
        ),
    )
    op.create_index(
        "ix_transcript_chunks_podcast_id",
        "transcript_chunks",
        ["podcast_id"],
    )
    op.create_index(
        "ix_chunks_embedding_hnsw",
        "transcript_chunks",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.create_index(
        "ix_chunks_search_tsv",
        "transcript_chunks",
        ["search_tsv"],
        postgresql_using="gin",
    )

    op.create_table(
        "summaries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "podcast_id",
            sa.Uuid(),
            sa.ForeignKey("podcasts.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("short_summary", sa.Text(), nullable=False),
        sa.Column("detailed_summary", sa.Text(), nullable=False),
        sa.Column("insights", postgresql.JSONB(), nullable=False),
        sa.Column("model_name", sa.String(100), nullable=False),
        *_timestamps(),
    )

    op.create_table(
        "agent_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_message", sa.Text(), nullable=False),
        sa.Column("podcast_ids", postgresql.JSONB(), nullable=False),
        sa.Column("user_email", sa.String(320)),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("thread_id", sa.String(64), nullable=False),
        sa.Column("steps", postgresql.JSONB(), nullable=False),
        sa.Column("pending_action", postgresql.JSONB()),
        sa.Column("final_output", sa.Text()),
        sa.Column("error_message", sa.Text()),
        *_timestamps(),
    )
    op.create_index(
        "ix_agent_runs_status_created",
        "agent_runs",
        ["status", "created_at"],
    )

    op.create_table(
        "research_reports",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "agent_run_id",
            sa.Uuid(),
            sa.ForeignKey("agent_runs.id", ondelete="SET NULL"),
        ),
        sa.Column("query", sa.Text(), nullable=False),
        sa.Column("podcast_ids", postgresql.JSONB(), nullable=False),
        sa.Column("report_markdown", sa.Text(), nullable=False),
        sa.Column("sources", postgresql.JSONB(), nullable=False),
        *_timestamps(),
    )
    op.create_index(
        "ix_research_reports_agent_run_id",
        "research_reports",
        ["agent_run_id"],
    )

    op.create_table(
        "evaluation_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("config", postgresql.JSONB(), nullable=False),
        sa.Column("metrics", postgresql.JSONB()),
        sa.Column("error_message", sa.Text()),
        *_timestamps(),
    )

    op.create_table(
        "evaluation_results",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "evaluation_run_id",
            sa.Uuid(),
            sa.ForeignKey("evaluation_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("expected_answer", sa.Text(), nullable=False),
        sa.Column("answerable", sa.Boolean(), nullable=False),
        sa.Column("generated_answer", sa.Text(), nullable=False),
        sa.Column("retrieved", postgresql.JSONB(), nullable=False),
        sa.Column("precision_at_k", sa.Float()),
        sa.Column("recall_at_k", sa.Float()),
        sa.Column("hit", sa.Boolean()),
        sa.Column("reciprocal_rank", sa.Float()),
        sa.Column("answer_relevance", sa.Float()),
        sa.Column("faithfulness", sa.Float()),
        sa.Column("abstained", sa.Boolean(), nullable=False),
        *_timestamps(),
    )
    op.create_index(
        "ix_evaluation_results_evaluation_run_id",
        "evaluation_results",
        ["evaluation_run_id"],
    )


def downgrade() -> None:
    for table in [
        "evaluation_results",
        "evaluation_runs",
        "research_reports",
        "agent_runs",
        "summaries",
        "transcript_chunks",
        "transcripts",
        "podcasts",
    ]:
        op.drop_table(table)