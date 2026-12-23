"""The ingestion pipeline that runs in the Celery worker (sync code).

transcript -> chunks -> embeddings -> map-reduce summary, updating status as it goes.
"""

import logging
import uuid
from pathlib import Path

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.connection import sync_session
from app.ingestion.transcription import probe_duration, transcribe_audio
from app.ingestion.youtube import download_audio, fetch_metadata
from app.models import Podcast, Summary, Transcript
from app.models.enums import PodcastStatus, TranscriptSource
from app.rag.chunking import chunk_segments
from app.rag.embedding import store_chunks_with_embeddings
from app.summarization.map_reduce import summarize_transcript

logger = logging.getLogger(__name__)


def _set_status(
    session: Session,
    podcast: Podcast,
    status: PodcastStatus,
    progress: int,
    error: str | None = None,
) -> None:
    podcast.status = status
    podcast.progress = progress
    podcast.error_message = error
    session.commit()  # commit now so the UI sees progress immediately


def _get_segments(
    session: Session,
    podcast: Podcast,
) -> tuple[list[dict], str]:
    settings = get_settings()

    if podcast.audio_path:
        _set_status(session, podcast, PodcastStatus.TRANSCRIBING, 10)
        audio = Path(podcast.audio_path)
        duration = probe_duration(audio)

        if duration and duration > settings.max_podcast_minutes * 60:
            raise ValueError(
                f"Audio is longer than {settings.max_podcast_minutes} minutes."
            )

        return transcribe_audio(audio), TranscriptSource.WHISPER

    _set_status(session, podcast, PodcastStatus.TRANSCRIBING, 10)
    metadata = fetch_metadata(podcast.youtube_video_id)
    podcast.title = podcast.title or metadata.title
    podcast.channel_name = podcast.channel_name or metadata.channel_name
    logger.info("Retrieving YouTube audio for automatic transcription: %s", podcast.id)
    audio_path = download_audio(podcast.youtube_video_id, settings.upload_path)
    try:
        return transcribe_audio(audio_path), TranscriptSource.WHISPER
    finally:
        audio_path.unlink(missing_ok=True)


def process_podcast(podcast_id: uuid.UUID) -> None:
    """Run the full pipeline for one podcast. Safe to re-run (it replaces old data)."""
    settings = get_settings()

    with sync_session() as session:
        podcast = session.get(Podcast, podcast_id)

        if podcast is None:
            logger.warning("Podcast %s not found", podcast_id)
            return

        try:
            segments, source = _get_segments(session, podcast)

            if not segments:
                raise ValueError("The transcript is empty.")

            duration = int(segments[-1]["end"])

            if duration > settings.max_podcast_minutes * 60:
                raise ValueError(
                    f"Podcast is longer than {settings.max_podcast_minutes} minutes."
                )

            podcast.duration_seconds = duration

            if not podcast.title:
                podcast.title = (
                    Path(podcast.audio_path or "podcast").stem
                    if podcast.audio_path
                    else "Untitled podcast"
                )

            full_text = " ".join(s["text"] for s in segments)

            session.execute(
                delete(Transcript).where(
                    Transcript.podcast_id == podcast.id
                )
            )

            session.add(
                Transcript(
                    podcast_id=podcast.id,
                    source=source,
                    full_text=full_text,
                    segments=segments,
                    word_count=len(full_text.split()),
                )
            )

            _set_status(session, podcast, PodcastStatus.CHUNKING, 30)

            chunks = chunk_segments(
                segments,
                target_seconds=settings.chunk_target_seconds,
            )

            _set_status(session, podcast, PodcastStatus.EMBEDDING, 45)

            count = store_chunks_with_embeddings(
                session,
                podcast.id,
                chunks,
            )

            logger.info("Stored %d chunks for %s", count, podcast.id)

            _set_status(session, podcast, PodcastStatus.SUMMARIZING, 65)

            insights = summarize_transcript(segments, podcast.title)

            session.execute(
                delete(Summary).where(
                    Summary.podcast_id == podcast.id
                )
            )

            session.add(
                Summary(
                    podcast_id=podcast.id,
                    short_summary=insights.short_summary,
                    detailed_summary=insights.detailed_summary,
                    insights=insights.model_dump(),
                    model_name=settings.llm_model,
                )
            )

            _set_status(session, podcast, PodcastStatus.COMPLETED, 100)

        except Exception as exc:  # any failure: record it so the UI can show it
            logger.exception("Processing failed for %s", podcast_id)
            session.rollback()

            podcast = session.get(Podcast, podcast_id)

            if podcast is not None:
                _set_status(
                    session,
                    podcast,
                    PodcastStatus.FAILED,
                    podcast.progress,
                    str(exc)[:1000],
                )
