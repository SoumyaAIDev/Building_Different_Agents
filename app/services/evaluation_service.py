"""Evaluation use cases called by the API (async)."""

import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import (
    ConflictError,
    ExternalServiceError,
    NotFoundError,
)
from app.models import EvaluationResult, EvaluationRun
from app.models.enums import EvaluationStatus
from app.tasks.evaluation_task import run_evaluation_task
from app.tasks.queue import enqueue


def dataset_available() -> bool:
    return Path(get_settings().evaluation_dataset_path).is_file()


async def start_evaluation(
    session: AsyncSession,
    top_k: int,
    mode: str,
    use_judge: bool,
) -> EvaluationRun:
    settings = get_settings()

    if not dataset_available():
        raise ConflictError(
            "No evaluation dataset found. Create one with: "
            "python -m app.evaluation.generate_dataset --help",
            "DATASET_MISSING",
        )

    run = EvaluationRun(
        status=EvaluationStatus.QUEUED,
        config={
            "top_k": top_k,
            "mode": mode,
            "use_judge": use_judge,
            "llm_model": settings.llm_model,
            "judge_model": settings.llm_small_model,
            "embedding_model": settings.embedding_model,
            "chunk_target_seconds": settings.chunk_target_seconds,
            "dataset_path": settings.evaluation_dataset_path,
        },
    )

    session.add(run)
    await session.commit()

    try:
        enqueue(run_evaluation_task, str(run.id))
    except ExternalServiceError as exc:
        run.status = EvaluationStatus.FAILED
        run.error_message = exc.detail
        await session.commit()
        raise

    return run


async def get_results(
    session: AsyncSession,
    run_id: uuid.UUID | None,
) -> tuple[
    EvaluationRun | None,
    list[EvaluationResult],
    list[EvaluationRun],
]:
    history = list(
        (
            await session.scalars(
                select(EvaluationRun)
                .order_by(EvaluationRun.created_at.desc())
                .limit(20)
            )
        ).all()
    )

    if run_id is not None:
        run = await session.get(EvaluationRun, run_id)

        if run is None:
            raise NotFoundError("Evaluation run not found")
    else:
        run = history[0] if history else None

    results: list[EvaluationResult] = []

    if run is not None:
        results = list(
            (
                await session.scalars(
                    select(EvaluationResult)
                    .where(EvaluationResult.evaluation_run_id == run.id)
                    .order_by(EvaluationResult.created_at)
                )
            ).all()
        )

    return run, results, history
