"""Transcribe uploaded audio with Whisper.

Whisper accepts files up to 25 MB, so we first convert the audio to small mono MP3
parts of 10 minutes each with ffmpeg, transcribe each part, then shift timestamps.
"""

import logging
import shutil
import subprocess
import tempfile
from pathlib import Path

from app.services.llm import get_llm

logger = logging.getLogger(__name__)

PART_SECONDS = 600  # 10 minutes per part
ALLOWED_EXTENSIONS = {".mp3", ".m4a", ".wav", ".mp4", ".webm", ".ogg", ".flac", ".aac"}


class TranscriptionError(Exception):
    pass


def probe_duration(audio_path: Path) -> float | None:
    """Length of the audio in seconds, using ffprobe."""
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(audio_path),
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        )
        return float(result.stdout.strip())
    except (subprocess.SubprocessError, ValueError, FileNotFoundError):
        return None


def split_audio(audio_path: Path, out_dir: Path) -> list[Path]:
    """Convert to 16 kHz mono 32 kbps MP3 (~14 MB/hour) split into 10-minute parts."""
    if shutil.which("ffmpeg") is None:
        raise TranscriptionError("ffmpeg is not installed on this machine.")

    pattern = out_dir / "part_%03d.mp3"

    try:
        subprocess.run(
            [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(audio_path),
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-b:a",
                "32k",
                "-f",
                "segment",
                "-segment_time",
                str(PART_SECONDS),
                str(pattern),
            ],
            check=True,
            capture_output=True,
            timeout=1800,
        )
    except subprocess.CalledProcessError as exc:
        raise TranscriptionError(
            f"ffmpeg could not read the audio: {exc.stderr.decode()[:300]}"
        ) from exc

    parts = sorted(out_dir.glob("part_*.mp3"))

    if not parts:
        raise TranscriptionError("No audio found in the uploaded file.")

    return parts


def transcribe_audio(audio_path: Path) -> list[dict]:
    """Return segments [{start, end, text}] for the whole file."""
    llm = get_llm()
    segments: list[dict] = []

    with tempfile.TemporaryDirectory() as tmp:
        parts = split_audio(audio_path, Path(tmp))
        offset = 0.0

        for index, part in enumerate(parts):
            logger.info("Transcribing part %d/%d", index + 1, len(parts))

            for seg in llm.transcribe(part):
                segments.append(
                    {
                        "start": seg["start"] + offset,
                        "end": seg["end"] + offset,
                        "text": seg["text"],
                    }
                )

            offset += probe_duration(part) or PART_SECONDS

    return [s for s in segments if s["text"]]