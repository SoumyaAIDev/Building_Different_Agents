import uuid

from pydantic import BaseModel, Field

from app.schemas.chat import SourceOut


class ResearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=2000)
    podcast_ids: list[uuid.UUID] = Field(default_factory=list)  # empty = all completed podcasts
    top_k: int = Field(default=10, ge=1, le=30)


class PodcastMatch(BaseModel):
    podcast_id: uuid.UUID
    title: str | None
    source_count: int


class ResearchResponse(BaseModel):
    answer: str
    found_in_sources: bool
    sources: list[SourceOut]
    podcasts_matched: list[PodcastMatch]