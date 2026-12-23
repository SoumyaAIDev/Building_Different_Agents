import uuid

from fastapi import APIRouter, status

from app.api.deps import DbSession
from app.schemas.agent import (
    AgentConfirmRequest,
    AgentRunCreated,
    AgentRunOut,
    AgentRunRequest,
    AgentRunSummary,
)
from app.services import agent_service

router = APIRouter(prefix="/agent", tags=["agent"])


@router.post(
    "/run",
    response_model=AgentRunCreated,
    status_code=status.HTTP_202_ACCEPTED,
)
async def run_agent(
    body: AgentRunRequest,
    session: DbSession,
) -> AgentRunCreated:
    run = await agent_service.create_run(
        session,
        body.message,
        body.podcast_ids,
        body.user_email,
    )
    return AgentRunCreated(run_id=run.id, status=run.status)


@router.get("/runs", response_model=list[AgentRunSummary])
async def list_runs(session: DbSession) -> list[AgentRunSummary]:
    return [
        AgentRunSummary.model_validate(r)
        for r in await agent_service.list_runs(session)
    ]


@router.get("/{run_id}/status", response_model=AgentRunOut)
async def get_status(
    run_id: uuid.UUID,
    session: DbSession,
) -> AgentRunOut:
    return AgentRunOut.model_validate(
        await agent_service.get_run(session, run_id)
    )


@router.post(
    "/{run_id}/confirm",
    response_model=AgentRunCreated,
    status_code=status.HTTP_202_ACCEPTED,
)
async def confirm(
    run_id: uuid.UUID,
    body: AgentConfirmRequest,
    session: DbSession,
) -> AgentRunCreated:
    run = await agent_service.confirm_action(
        session,
        run_id,
        body.approved,
    )
    return AgentRunCreated(run_id=run.id, status=run.status)