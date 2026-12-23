"""Podcast use cases called by the API routes (async)."""

import logging
import uuid
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import (
    AppError,
    ConflictError,
    ExternalServiceError,
    NotFoundError,
)
from app.ingestion.transcription import ALLOWED_EXTENSIONS
from app.ingestion.youtube import canonical_url, extract_video_id
from app.models import Podcast, Summary, Transcript
from app.models.enums import PodcastStatus, SourceType
from app.tasks.podcast_task import process_podcast_task
from app.tasks.queue import enqueue

logger = logging.getLogger(__name__)
RETRYABLE = {PodcastStatus.FAILED, PodcastStatus.NEEDS_AUDIO}


async def enqueue_processing(session: AsyncSession, podcast: Podcast) -> None:
    """Queue processing; if the queue is down, mark the podcast failed so it is never stuck."""
    try:
        enqueue(process_podcast_task, str(podcast.id))
    except ExternalServiceError as exc:
        podcast.status, podcast.error_message = PodcastStatus.FAILED, exc.detail
        await session.commit()
        raise


async def get_podcast_or_404(
    session: AsyncSession,
    podcast_id: uuid.UUID,
) -> Podcast:
    podcast = await session.get(Podcast, podcast_id)
    if podcast is None:
        raise NotFoundError("Podcast not found")
    return podcast


async def ingest_youtube(
    session: AsyncSession,
    url: str,
) -> tuple[Podcast, bool]:
    """Create (or reuse) a podcast for a YouTube URL and queue processing.

    Returns (podcast, already_exists).
    """
    video_id = extract_video_id(url)
    if video_id is None:
        raise AppError("Please enter a valid YouTube video URL.", "INVALID_URL", 400)

    existing = await session.scalar(
        select(Podcast).where(Podcast.youtube_video_id == video_id)
    )
    if existing is not None:
        if existing.status == PodcastStatus.FAILED:
            # allow a retry after a failure
            existing.status = PodcastStatus.QUEUED
            existing.progress = 0
            existing.error_message = None
            await session.commit()
            await enqueue_processing(session, existing)
        return existing, True

    podcast = Podcast(
        source_type=SourceType.YOUTUBE,
        youtube_video_id=video_id,
        youtube_url=canonical_url(video_id),
        status=PodcastStatus.QUEUED,
    )
    session.add(podcast)
    await session.commit()
    await enqueue_processing(session, podcast)
    return podcast, False


async def save_upload(file: UploadFile) -> Path:
    """Stream the upload to disk, enforcing type and size limits."""
    settings = get_settings()
    suffix = Path(file.filename or "").suffix.lower()

    if suffix not in ALLOWED_EXTENSIONS:
        raise AppError(
            f"Unsupported file type '{suffix or 'none'}'. "
            f"Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
            "INVALID_FILE",
            400,
        )

    max_bytes = settings.max_upload_mb * 1024 * 1024
    destination = settings.upload_path / f"{uuid.uuid4().hex}{suffix}"
    size = 0

    with destination.open("wb") as out:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > max_bytes:
                out.close()
                destination.unlink(missing_ok=True)
                raise AppError(
                    f"File is larger than {settings.max_upload_mb} MB.",
                    "FILE_TOO_LARGE",
                    413,
                )
            out.write(chunk)

    if size == 0:
        destination.unlink(missing_ok=True)
        raise AppError("The uploaded file is empty.", "INVALID_FILE", 400)

    return destination


async def upload_audio(
    session: AsyncSession,
    file: UploadFile,
    podcast_id: uuid.UUID | None,
    title: str | None,
) -> Podcast:
    """Attach audio to a podcast that needs it, or create a new audio-only podcast."""
    if podcast_id is not None:
        podcast = await get_podcast_or_404(session, podcast_id)
        if podcast.status not in RETRYABLE:
            raise ConflictError(
                "This podcast does not need an audio upload.",
                "AUDIO_NOT_NEEDED",
            )

    path = await save_upload(file)

    if podcast_id is None:
        podcast = Podcast(
            source_type=SourceType.AUDIO_UPLOAD,
            title=(title or Path(file.filename or "Uploaded audio").stem)[:500],
        )
        session.add(podcast)

    podcast.audio_path = str(path)
    podcast.status = PodcastStatus.QUEUED
    podcast.progress = 0
    podcast.error_message = None

    await session.commit()
    await enqueue_processing(session, podcast)
    return podcast


async def list_podcasts(
    session: AsyncSession,
    status: str | None,
    limit: int,
    offset: int,
) -> tuple[list[Podcast], int, dict[str, int]]:
    query = select(Podcast)
    count_query = select(func.count()).select_from(Podcast)

    if status:
        query = query.where(Podcast.status == status)
        count_query = count_query.where(Podcast.status == status)

    items = (
        await session.scalars(
            query.order_by(Podcast.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()

    total = await session.scalar(count_query) or 0

    counts = dict(
        (
            await session.execute(
                select(Podcast.status, func.count()).group_by(Podcast.status)
            )
        ).all()
    )

    return list(items), total, counts


async def get_transcript(
    session: AsyncSession,
    podcast_id: uuid.UUID,
) -> Transcript:
    await get_podcast_or_404(session, podcast_id)

    transcript = await session.scalar(
        select(Transcript).where(Transcript.podcast_id == podcast_id)
    )
    if transcript is None:
        raise ConflictError("The transcript is not ready yet.", "NOT_READY")

    return transcript


async def get_summary(
    session: AsyncSession,
    podcast_id: uuid.UUID,
) -> Summary:
    await get_podcast_or_404(session, podcast_id)

    summary = await session.scalar(
        select(Summary).where(Summary.podcast_id == podcast_id)
    )
    if summary is None:
        raise ConflictError("The summary is not ready yet.", "NOT_READY")

    return summary


async def delete_podcast(
    session: AsyncSession,
    podcast_id: uuid.UUID,
) -> None:
    podcast = await get_podcast_or_404(session, podcast_id)
    audio_path = podcast.audio_path

    await session.delete(podcast)
    await session.commit()

    if audio_path:
        Path(audio_path).unlink(missing_ok=True)
