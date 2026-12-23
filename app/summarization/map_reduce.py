"""Map-reduce summarisation for long transcripts.

MAP:    split the transcript into ~10-minute sections and summarise each (cheap model).
REDUCE: combine the section summaries into one structured PodcastInsights (strong model).
"""

import logging

from pydantic import ValidationError

from app.core.config import get_settings
from app.core.exceptions import ExternalServiceError
from app.schemas.insights import PodcastInsights
from app.services.llm import get_llm
from app.utils.time_format import format_timestamp

logger = logging.getLogger(__name__)

SECTION_SECONDS = 600

MAP_PROMPT = """Summarise this section of a podcast transcript ({start} to {end}).
Keep: main points, names of people, tools and technologies, books or resources,
advice and action items, and memorable claims. Write 5-10 bullet points.
Do not invent anything that is not in the text."""

REDUCE_PROMPT = """You are given section summaries of one podcast, in order, each with its time range.
Produce the structured analysis of the whole podcast.
- Use only information in the summaries. Use empty lists when something is not mentioned.
- 'chapters': 4-10 chapters with start_seconds taken from the section time ranges.
- 'guests': only people interviewed or speaking; describe them from what the podcast says.
- Podcast title (use if helpful): {title}"""


def split_into_sections(
    segments: list[dict],
    section_seconds: int = SECTION_SECONDS,
) -> list[dict]:
    """Group segments into sections: [{start, end, text}]."""
    sections: list[dict] = []

    for seg in segments:
        if not sections or seg["start"] - sections[-1]["start"] >= section_seconds:
            sections.append(
                {
                    "start": seg["start"],
                    "end": seg["end"],
                    "text": seg["text"],
                }
            )
        else:
            sections[-1]["end"] = seg["end"]
            sections[-1]["text"] += " " + seg["text"]

    return sections


def summarize_section_text(text: str, start: float, end: float) -> str:
    settings = get_settings()

    return get_llm().chat(
        [
            {
                "role": "system",
                "content": MAP_PROMPT.format(
                    start=format_timestamp(start),
                    end=format_timestamp(end),
                ),
            },
            {"role": "user", "content": text},
        ],
        model=settings.llm_small_model,
        temperature=0.1,
    )


def summarize_transcript(
    segments: list[dict],
    title: str | None,
) -> PodcastInsights:
    """Run map then reduce. Retries the reduce step once if the output is invalid."""
    sections = split_into_sections(segments)
    logger.info("Map step: %d sections", len(sections))

    partials = []

    for section in sections:
        summary = summarize_section_text(
            section["text"],
            section["start"],
            section["end"],
        )

        partials.append(
            f"### {format_timestamp(section['start'])}-{format_timestamp(section['end'])} "
            f"(start_seconds={int(section['start'])})\n{summary}"
        )

    messages = [
        {
            "role": "system",
            "content": REDUCE_PROMPT.format(title=title or "unknown"),
        },
        {"role": "user", "content": "\n\n".join(partials)},
    ]

    llm = get_llm()

    try:
        return llm.structured(messages, PodcastInsights)
    except (ExternalServiceError, ValidationError) as exc:
        logger.warning("Reduce step failed once (%s); retrying", exc)
        messages.append(
            {
                "role": "user",
                "content": f"The previous output was invalid: {exc}. Try again.",
            }
        )
        return llm.structured(messages, PodcastInsights)