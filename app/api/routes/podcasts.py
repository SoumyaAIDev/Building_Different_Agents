"""Podcast endpoints: ingest, upload, list, details, status, transcript, summary, delete."""

import uuid

from fastapi import APIRouter, File, Form, Query, Response, UploadFile, status
from fastapi.responses import JSONResponse

from app.api.deps import DbSession
from app.schemas.insights import PodcastInsights
from app.schemas.podcast import (
    IngestRequest,
    IngestResponse,
    PodcastListResponse,
    PodcastOut,
    PodcastStatusOut,
    SummaryOut,
    TranscriptOut,
)
from app.services import podcast_service

router = APIRouter(prefix="/podcasts", tags=["podcasts"])


@router.post(
    "/ingest",
    response_model=IngestResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def ingest(body: IngestRequest, session: DbSession) -> JSONResponse:
    podcast, exists = await podcast_service.ingest_youtube(
        session,
        body.youtube_url,
    )
    payload = IngestResponse(
        podcast_id=podcast.id,
        status=podcast.status,
        already_exists=exists,
    )
    return JSONResponse(
        status_code=200 if exists else 202,
        content=payload.model_dump(mode="json"),
    )


@router.post(
    "/upload-audio",
    response_model=PodcastStatusOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_audio(
    session: DbSession,
    file: UploadFile = File(...),
    podcast_id: uuid.UUID | None = Form(default=None),
    title: str | None = Form(default=None, max_length=500),
) -> PodcastStatusOut:
    podcast = await podcast_service.upload_audio(
        session,
        file,
        podcast_id,
        title,
    )
    return PodcastStatusOut(
        podcast_id=podcast.id,
        status=podcast.status,
        progress=podcast.progress,
        error_message=podcast.error_message,
    )


@router.get("", response_model=PodcastListResponse)
async def list_podcasts(
    session: DbSession,
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> PodcastListResponse:
    items, total, counts = await podcast_service.list_podcasts(
        session,
        status_filter,
        limit,
        offset,
    )
    return PodcastListResponse(
        items=[PodcastOut.model_validate(p) for p in items],
        total=total,
        status_counts=counts,
    )


@router.get("/{podcast_id}", response_model=PodcastOut)
async def get_podcast(
    podcast_id: uuid.UUID,
    session: DbSession,
) -> PodcastOut:
    return PodcastOut.model_validate(
        await podcast_service.get_podcast_or_404(session, podcast_id)
    )


@router.get("/{podcast_id}/status", response_model=PodcastStatusOut)
async def get_status(
    podcast_id: uuid.UUID,
    session: DbSession,
) -> PodcastStatusOut:
    p = await podcast_service.get_podcast_or_404(session, podcast_id)
    return PodcastStatusOut(
        podcast_id=p.id,
        status=p.status,
        progress=p.progress,
        error_message=p.error_message,
    )


@router.get("/{podcast_id}/transcript", response_model=TranscriptOut)
async def get_transcript(
    podcast_id: uuid.UUID,
    session: DbSession,
) -> TranscriptOut:
    t = await podcast_service.get_transcript(session, podcast_id)
    return TranscriptOut(
        podcast_id=podcast_id,
        source=t.source,
        word_count=t.word_count,
        segments=t.segments,
    )


@router.get("/{podcast_id}/summary", response_model=SummaryOut)
async def get_summary(
    podcast_id: uuid.UUID,
    session: DbSession,
) -> SummaryOut:
    s = await podcast_service.get_summary(session, podcast_id)
    return SummaryOut(
        podcast_id=podcast_id,
        short_summary=s.short_summary,
        detailed_summary=s.detailed_summary,
        insights=PodcastInsights.model_validate(s.insights),
        model_name=s.model_name,
        created_at=s.created_at,
    )


@router.delete("/{podcast_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_podcast(
    podcast_id: uuid.UUID,
    session: DbSession,
) -> Response:
    await podcast_service.delete_podcast(session, podcast_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)