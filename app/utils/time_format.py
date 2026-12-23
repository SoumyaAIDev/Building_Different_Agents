"""Helpers for turning seconds into '12:34' labels and YouTube links."""

import re


def format_timestamp(seconds: float) -> str:
    """754.2 -> '12:34', 3725 -> '1:02:05'."""
    total = max(0, int(seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)

    return (
        f"{hours}:{minutes:02d}:{secs:02d}"
        if hours
        else f"{minutes}:{secs:02d}"
    )


def parse_timestamp(value: str | float | int) -> float:
    """Accept 754, '754', '12:34' or '1:02:05' and return seconds."""
    if isinstance(value, (int, float)):
        return float(value)

    text = str(value).strip()

    if re.fullmatch(r"\d+(\.\d+)?", text):
        return float(text)

    parts = text.split(":")

    if not 2 <= len(parts) <= 3 or not all(p.isdigit() for p in parts):
        raise ValueError(f"Invalid timestamp: {value!r}")

    seconds = 0

    for part in parts:
        seconds = seconds * 60 + int(part)

    return float(seconds)


def youtube_link(video_id: str | None, seconds: float) -> str | None:
    """Link that opens the video at the given second (None for uploaded audio)."""
    if not video_id:
        return None

    return f"https://www.youtube.com/watch?v={video_id}&t={int(seconds)}s"