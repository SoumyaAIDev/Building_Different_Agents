from fastapi import APIRouter

from app.api.deps import DbSession
from app.schemas.chat import ChatRequest, ChatResponse
from app.services import chat_service

router = APIRouter(tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
async def chat(body: ChatRequest, session: DbSession) -> ChatResponse:
    result, sources = await chat_service.chat_with_podcast(
        session,
        body.podcast_id,
        body.question,
        [t.model_dump() for t in body.history],
        body.top_k,
    )
    return ChatResponse(
        answer=result.answer,
        found_in_sources=result.found_in_sources,
        sources=sources,
    )