import uuid

from fastapi import APIRouter, Query, status

from app.api.deps import DbSession
from app.schemas.evaluation import (
    EvaluationResultOut,
    EvaluationResultsResponse,
    EvaluationRunCreated,
    EvaluationRunOut,
    EvaluationRunRequest,
)
from app.services import evaluation_service

router = APIRouter(prefix="/evaluation", tags=["evaluation"])


@router.post(
    "/run",
    response_model=EvaluationRunCreated,
    status_code=status.HTTP_202_ACCEPTED,
)
async def run(
    body: EvaluationRunRequest,
    session: DbSession,
) -> EvaluationRunCreated:
    created = await evaluation_service.start_evaluation(
        session,
        body.top_k,
        body.mode,
        body.use_judge,
    )
    return EvaluationRunCreated(
        evaluation_run_id=created.id,
        status=created.status,
    )


@router.get("/results", response_model=EvaluationResultsResponse)
async def results(
    session: DbSession,
    run_id: uuid.UUID | None = Query(default=None),
) -> EvaluationResultsResponse:
    run, rows, history = await evaluation_service.get_results(
        session,
        run_id,
    )
    return EvaluationResultsResponse(
        run=EvaluationRunOut.model_validate(run) if run else None,
        results=[EvaluationResultOut.model_validate(r) for r in rows],
        history=[EvaluationRunOut.model_validate(h) for h in history],
        dataset_available=evaluation_service.dataset_available(),
    )