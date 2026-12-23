"""Allowed status values, stored as plain strings in the database."""

from enum import StrEnum


class SourceType(StrEnum):
    YOUTUBE = "youtube"
    AUDIO_UPLOAD = "audio_upload"


class TranscriptSource(StrEnum):
    CAPTIONS = "captions"
    WHISPER = "whisper"


class PodcastStatus(StrEnum):
    QUEUED = "queued"
    FETCHING_TRANSCRIPT = "fetching_transcript"
    NEEDS_AUDIO = "needs_audio"
    TRANSCRIBING = "transcribing"
    CHUNKING = "chunking"
    EMBEDDING = "embedding"
    SUMMARIZING = "summarizing"
    COMPLETED = "completed"
    FAILED = "failed"


class AgentRunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class EvaluationStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"