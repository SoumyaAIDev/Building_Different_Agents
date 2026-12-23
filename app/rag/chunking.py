"""Group short caption segments into ~75-second chunks that keep their timestamps.

Each chunk overlaps the previous one by one segment, so a sentence cut at a
boundary still appears whole in at least one chunk.
"""

from dataclasses import dataclass


@dataclass
class Chunk:
    index: int
    content: str
    start_seconds: float
    end_seconds: float
    token_count: int


def estimate_tokens(text: str) -> int:
    """Rough token count: about 1.3 tokens per English word."""
    return int(len(text.split()) * 1.3) + 1


def chunk_segments(
    segments: list[dict],
    target_seconds: float = 75,
    max_words: int = 400,
) -> list[Chunk]:
    """Build chunks from [{start, end, text}] segments (sorted by start)."""
    chunks: list[Chunk] = []
    current: list[dict] = []

    def emit() -> None:
        text = " ".join(seg["text"] for seg in current).strip()
        if text:
            chunks.append(
                Chunk(
                    index=len(chunks),
                    content=text,
                    start_seconds=current[0]["start"],
                    end_seconds=current[-1]["end"],
                    token_count=estimate_tokens(text),
                )
            )

    for segment in segments:
        current.append(segment)
        duration = current[-1]["end"] - current[0]["start"]
        words = sum(len(seg["text"].split()) for seg in current)

        if duration >= target_seconds or words >= max_words:
            emit()
            current = [current[-1]]  # overlap: start the next chunk with the last segment

    # Emit the remainder unless it is only the overlap segment already included.
    if current and not (
        chunks
        and len(current) == 1
        and current[0]["end"] <= chunks[-1].end_seconds
    ):
        emit()

    return chunks