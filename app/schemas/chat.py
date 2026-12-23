import uuid

from pydantic import BaseModel, Field

from app.schemas.common import ChatTurn


class SourceOut(BaseModel):
    index: int
    chunk_id: uuid.UUID
    podcast_id: uuid.UUID
    podcast_title: str | None
    snippet: str
    start_seconds: float
    end_seconds: float
    timestamp_label: str
    youtube_url: str | None
    score: float
    cited: bool


class ChatRequest(BaseModel):
    podcast_id: uuid.UUID
    question: str = Field(min_length=2, max_length=2000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=20)
    top_k: int = Field(default=5, ge=1, le=20)


class ChatResponse(BaseModel):
    answer: str
    found_in_sources: bool
    sources: list[SourceOut]