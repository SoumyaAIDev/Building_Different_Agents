from fastapi import APIRouter

from app.api.deps import DbSession
from app.schemas.research import ResearchRequest, ResearchResponse
from app.services import chat_service

router = APIRouter(prefix="/research", tags=["research"])


@router.post("/search", response_model=ResearchResponse)
async def search(body: ResearchRequest, session: DbSession) -> ResearchResponse:
    result, sources, matches = await chat_service.research(
        session,
        body.query,
        body.podcast_ids,
        body.top_k,
    )
    return ResearchResponse(
        answer=result.answer,
        found_in_sources=result.found_in_sources,
        sources=sources,
        podcasts_matched=matches,
    )