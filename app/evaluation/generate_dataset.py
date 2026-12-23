"""Create a draft evaluation dataset from podcasts you have already processed.

For each podcast it picks evenly spaced chunks and asks the LLM to write one question that the
chunk answers (the chunk's time range becomes the gold span), plus a few questions the podcast
does NOT answer (to test "I don't know"). ALWAYS review and edit the file before using it.

Usage:
    python -m app.evaluation.generate_dataset --podcast-id <ID> --podcast-id <ID2> \
        --per-podcast 8 --unanswerable 2 --output app/evaluation/dataset.json
"""

import argparse
import json
import uuid
from pathlib import Path

from pydantic import BaseModel
from sqlalchemy import select

from app.core.config import get_settings
from app.database.connection import sync_session
from app.models import Podcast, Summary, TranscriptChunk
from app.services.llm import get_llm


class QAPair(BaseModel):
    question: str
    expected_answer: str


class UnanswerableSet(BaseModel):
    questions: list[str]


QA_PROMPT = """Write ONE specific question a listener might ask that is fully answered by this
podcast excerpt, and its correct answer in 1-2 sentences. Do not mention 'the excerpt'."""

UNANSWERABLE_PROMPT = """Here are the topics of a podcast. Write {n} realistic questions on RELATED
subjects that this podcast clearly does NOT discuss, so the correct reply is 'not covered'."""


def pick_evenly(items: list, count: int) -> list:
    if len(items) <= count:
        return items

    step = len(items) / count
    return [items[int(i * step)] for i in range(count)]


def generate(
    podcast_ids: list[uuid.UUID],
    per_podcast: int,
    unanswerable: int,
) -> dict:
    llm, model = get_llm(), get_settings().llm_small_model
    items: list[dict] = []

    with sync_session() as session:
        for pid in podcast_ids:
            podcast = session.get(Podcast, pid)

            if podcast is None:
                raise SystemExit(f"Podcast {pid} not found")

            chunks = session.scalars(
                select(TranscriptChunk)
                .where(TranscriptChunk.podcast_id == pid)
                .order_by(TranscriptChunk.chunk_index)
            ).all()

            ref = (
                {"youtube_video_id": podcast.youtube_video_id}
                if podcast.youtube_video_id
                else {"podcast_id": str(podcast.id)}
            )

            for chunk in pick_evenly(list(chunks), per_podcast):
                qa = llm.structured(
                    [
                        {"role": "system", "content": QA_PROMPT},
                        {"role": "user", "content": chunk.content},
                    ],
                    QAPair,
                    model=model,
                )

                items.append(
                    {
                        "id": f"q{len(items) + 1:02d}",
                        **ref,
                        "question": qa.question,
                        "expected_answer": qa.expected_answer,
                        "answerable": True,
                        "gold_spans": [
                            [chunk.start_seconds, chunk.end_seconds]
                        ],
                    }
                )

            summary = session.scalar(
                select(Summary).where(Summary.podcast_id == pid)
            )

            if unanswerable and summary:
                topics = ", ".join(
                    summary.insights.get("main_topics", [])
                )

                extra = llm.structured(
                    [
                        {
                            "role": "system",
                            "content": UNANSWERABLE_PROMPT.format(
                                n=unanswerable
                            ),
                        },
                        {"role": "user", "content": topics},
                    ],
                    UnanswerableSet,
                    model=model,
                )

                for question in extra.questions[:unanswerable]:
                    items.append(
                        {
                            "id": f"q{len(items) + 1:02d}",
                            **ref,
                            "question": question,
                            "expected_answer": "The podcast does not cover this.",
                            "answerable": False,
                            "gold_spans": [],
                        }
                    )

    return {
        "version": 1,
        "description": "Generated draft. Review every question before trusting results.",
        "items": items,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument(
        "--podcast-id",
        action="append",
        required=True,
        type=uuid.UUID,
    )
    parser.add_argument("--per-podcast", type=int, default=8)
    parser.add_argument("--unanswerable", type=int, default=2)
    parser.add_argument(
        "--output",
        default=get_settings().evaluation_dataset_path,
    )

    args = parser.parse_args()

    dataset = generate(
        args.podcast_id,
        args.per_podcast,
        args.unanswerable,
    )

    Path(args.output).write_text(
        json.dumps(dataset, indent=2),
        encoding="utf-8",
    )

    print(
        f"Wrote {len(dataset['items'])} questions to {args.output}. "
        "Review them before running evaluation."
    )


if __name__ == "__main__":
    main()