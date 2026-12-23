"""Request and response models for podcast endpoints."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.insights import PodcastInsights


class IngestRequest(BaseModel):
    youtube_url: str = Field(min_length=10, max_length=500)


class IngestResponse(BaseModel):
    podcast_id: uuid.UUID
    status: str
    already_exists: bool


class PodcastOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source_type: str
    youtube_video_id: str | None
    youtube_url: str | None
    title: str | None
    channel_name: str | None
    duration_seconds: int | None
    language: str | None
    status: str
    progress: int
    error_message: str | None
    created_at: datetime
    updated_at: datetime


class PodcastListResponse(BaseModel):
    items: list[PodcastOut]
    total: int
    status_counts: dict[str, int]


class PodcastStatusOut(BaseModel):
    podcast_id: uuid.UUID
    status: str
    progress: int
    error_message: str | None


class TranscriptSegment(BaseModel):
    start: float
    end: float
    text: str


class TranscriptOut(BaseModel):
    podcast_id: uuid.UUID
    source: str
    word_count: int
    segments: list[TranscriptSegment]


class SummaryOut(BaseModel):
    podcast_id: uuid.UUID
    short_summary: str
    detailed_summary: str
    insights: PodcastInsights
    model_name: str
    created_at: datetime