"""YouTube helpers for URL validation, metadata, captions, and audio fallback."""

import logging
import re
from dataclasses import dataclass
from pathlib import Path

import httpx
import requests
import yt_dlp
from youtube_transcript_api import (
    IpBlocked,
    NoTranscriptFound,
    RequestBlocked,
    TranscriptsDisabled,
    VideoUnavailable,
    YouTubeTranscriptApi,
    YouTubeTranscriptApiException,
)

logger = logging.getLogger(__name__)

_VIDEO_ID = r"([A-Za-z0-9_-]{11})"
_PATTERNS = [
    re.compile(
        rf"^https?://(?:www\.|m\.|music\.)?youtube\.com/watch\?(?:.*&)?v={_VIDEO_ID}(?:[&#].*)?$"
    ),
    re.compile(rf"^https?://youtu\.be/{_VIDEO_ID}(?:[?&#].*)?$"),
    re.compile(
        rf"^https?://(?:www\.|m\.)?youtube\.com/(?:shorts|embed|live)/{_VIDEO_ID}(?:[/?&#].*)?$"
    ),
]


class CaptionsUnavailableError(Exception):
    """The video does not provide captions, so automatic audio transcription is needed."""


class CaptionsFetchError(Exception):
    """YouTube refused or failed the request (for example, blocked server IP)."""


@dataclass
class VideoMetadata:
    title: str | None
    channel_name: str | None


def extract_video_id(url: str) -> str | None:
    """Return the 11-character video id, or None if this is not a YouTube video URL."""
    url = url.strip()
    for pattern in _PATTERNS:
        match = pattern.match(url)
        if match:
            return match.group(1)
    return None


def canonical_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def fetch_metadata(video_id: str) -> VideoMetadata:
    """Title and channel from YouTube's public oEmbed endpoint (no API key needed)."""
    try:
        response = httpx.get(
            "https://www.youtube.com/oembed",
            params={"url": canonical_url(video_id), "format": "json"},
            timeout=10,
        )
        response.raise_for_status()
        data = response.json()
        return VideoMetadata(
            title=data.get("title"),
            channel_name=data.get("author_name"),
        )
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("oEmbed lookup failed for %s: %s", video_id, exc)
        return VideoMetadata(title=None, channel_name=None)


def fetch_captions(video_id: str, languages: list[str]) -> tuple[list[dict], str]:
    """Return (segments, language_code). Segments are [{start, end, text}].

    Tries the preferred languages first, then any available transcript.
    """
    api = YouTubeTranscriptApi()
    try:
        try:
            fetched = api.fetch(video_id, languages=languages)
        except NoTranscriptFound:
            available = list(api.list(video_id))
            if not available:
                raise
            fetched = available[0].fetch()
    except (TranscriptsDisabled, NoTranscriptFound, VideoUnavailable) as exc:
        raise CaptionsUnavailableError(str(exc).splitlines()[0]) from exc
    except (RequestBlocked, IpBlocked) as exc:
        raise CaptionsFetchError(
            "YouTube blocked the caption request from this server. "
            "The worker will try automatic audio transcription."
        ) from exc
    except requests.RequestException as exc:
        raise CaptionsFetchError(
            "Could not reach YouTube to fetch captions. The worker will try audio transcription."
        ) from exc
    except YouTubeTranscriptApiException as exc:
        raise CaptionsFetchError(
            f"Could not fetch captions: {str(exc).splitlines()[0]}"
        ) from exc

    segments = []
    for snippet in fetched.snippets:
        text = " ".join(snippet.text.split())  # collapse newlines and extra spaces
        if text:
            segments.append(
                {
                    "start": float(snippet.start),
                    "end": float(snippet.start + snippet.duration),
                    "text": text,
                }
            )

    return segments, fetched.language_code


def download_audio(video_id: str, output_dir: Path) -> Path:
    """Download a video's audio track for transcription; never download video."""
    output_dir.mkdir(parents=True, exist_ok=True)
    prefix = f"youtube_{video_id}"
    options = {
        "format": "bestaudio/best",
        "outtmpl": str(output_dir / f"{prefix}.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "max_filesize": 500 * 1024 * 1024,
    }
    try:
        with yt_dlp.YoutubeDL(options) as downloader:
            downloader.download([canonical_url(video_id)])
    except Exception as exc:
        raise CaptionsFetchError(
            f"Could not retrieve audio from YouTube: {str(exc)[:300]}"
        ) from exc

    matches = sorted(output_dir.glob(f"{prefix}.*"))
    if not matches:
        raise CaptionsFetchError("YouTube did not provide a downloadable audio track.")
    return matches[0]
