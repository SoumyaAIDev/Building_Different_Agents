"""Run the evaluation dataset through retrieval + answering, score it, store the results."""

import json
import logging
import uuid
from pathlib import Path

from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.config import get_settings
from app.database.connection import sync_session
from app.evaluation import metrics
from app.evaluation.jugde import judge_faithfulness, judge_relevance
from app.models import EvaluationResult, EvaluationRun, Podcast
from app.models.enums import EvaluationStatus, PodcastStatus
from app.rag.pipeline import GroundedAnswer, build_answer_messages, format_sources
from app.rag.retriever import search_chunks_sync
from app.services.llm import get_llm

logger = logging.getLogger(__name__)


class DatasetItem(BaseModel):
    id: str
    question: str
    expected_answer: str
    answerable: bool = True
    gold_spans: list[tuple[float, float]] = Field(default_factory=list)
    youtube_video_id: str | None = None
    podcast_id: uuid.UUID | None = None


class Dataset(BaseModel):
    version: int = 1
    description: str = ""
    items: list[DatasetItem]


def load_dataset(path: str) -> Dataset:
    return Dataset.model_validate(
        json.loads(Path(path).read_text(encoding="utf-8"))
    )


def _resolve_podcasts(session, items: list[DatasetItem]) -> dict[str, uuid.UUID]:
    """Map each item id to a completed podcast id; raise if any podcast is missing."""
    mapping, missing = {}, []

    for item in items:
        query = select(Podcast).where(
            Podcast.status == PodcastStatus.COMPLETED
        )

        if item.podcast_id:
            query = query.where(Podcast.id == item.podcast_id)
        elif item.youtube_video_id:
            query = query.where(
                Podcast.youtube_video_id == item.youtube_video_id
            )
        else:
            missing.append(item.id)
            continue

        podcast = session.scalar(query)

        if podcast is None:
            missing.append(item.id)
        else:
            mapping[item.id] = podcast.id

    if missing:
        raise ValueError(
            "These questions refer to podcasts that are missing or not completed: "
            + ", ".join(missing)
        )

    return mapping


def run_evaluation(run_id: uuid.UUID) -> None:
    settings = get_settings()
    llm = get_llm()

    with sync_session() as session:
        run = session.get(EvaluationRun, run_id)

        if run is None:
            return

        run.status = EvaluationStatus.RUNNING
        session.commit()

        try:
            cfg = run.config
            top_k, mode, use_judge = (
                cfg["top_k"],
                cfg["mode"],
                cfg["use_judge"],
            )

            dataset = load_dataset(
                cfg.get("dataset_path") or settings.evaluation_dataset_path
            )
            podcast_for = _resolve_podcasts(session, dataset.items)
            rows = []

            for item in dataset.items:
                chunks = search_chunks_sync(
                    session,
                    item.question,
                    llm.embed_query(item.question),
                    [podcast_for[item.id]],
                    top_k=top_k,
                    mode=mode,
                )

                spans = [
                    (c.start_seconds, c.end_seconds)
                    for c in chunks
                ]
                gold = [tuple(g) for g in item.gold_spans]

                answer = (
                    llm.structured(
                        build_answer_messages(item.question, chunks),
                        GroundedAnswer,
                        temperature=0,
                    )
                    if chunks
                    else GroundedAnswer(
                        answer="No sources found.",
                        found_in_sources=False,
                        cited_sources=[],
                    )
                )

                abstained = not answer.found_in_sources

                row = {
                    "question": item.question,
                    "expected_answer": item.expected_answer,
                    "answerable": item.answerable,
                    "generated_answer": answer.answer,
                    "retrieved": [
                        {
                            "chunk_id": str(c.chunk_id),
                            "start": c.start_seconds,
                            "end": c.end_seconds,
                            "relevant": metrics.is_relevant(s, gold),
                        }
                        for c, s in zip(chunks, spans)
                    ],
                    "precision_at_k": (
                        metrics.precision_at_k(spans, gold, top_k)
                        if item.answerable
                        else None
                    ),
                    "recall_at_k": (
                        metrics.recall_at_k(spans, gold, top_k)
                        if item.answerable
                        else None
                    ),
                    "hit": (
                        metrics.hit_at_k(spans, gold, top_k)
                        if item.answerable
                        else None
                    ),
                    "reciprocal_rank": (
                        metrics.reciprocal_rank(spans, gold)
                        if item.answerable
                        else None
                    ),
                    "faithfulness": None,
                    "answer_relevance": None,
                    "abstained": abstained,
                }

                if use_judge and not abstained and chunks:
                    row["faithfulness"] = judge_faithfulness(
                        answer.answer,
                        format_sources(chunks),
                    )

                if use_judge and item.answerable:
                    row["answer_relevance"] = judge_relevance(
                        item.question,
                        item.expected_answer,
                        answer.answer,
                    )

                rows.append(row)
                session.add(
                    EvaluationResult(
                        evaluation_run_id=run.id,
                        **row,
                    )
                )

            run.metrics = metrics.aggregate(rows)
            run.status = EvaluationStatus.COMPLETED
            session.commit()

        except Exception as exc:
            logger.exception("Evaluation %s failed", run_id)
            session.rollback()

            run = session.get(EvaluationRun, run_id)
            run.status = EvaluationStatus.FAILED
            run.error_message = str(exc)[:1000]
            session.commit()
