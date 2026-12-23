"""RAG answer generation: retrieved chunks -> prompt -> grounded answer with citations."""

from pydantic import BaseModel, Field

from app.rag.retriever import RetrievedChunk

ANSWER_SYSTEM_PROMPT = """You answer questions about podcasts using ONLY the numbered sources provided.
Rules:
- Use only facts stated in the sources. Never use outside knowledge.
- Cite sources inline like [1] or [2][3] right after the facts they support.
- If the sources do not contain the answer, set found_in_sources to false and say clearly
  that the podcast(s) do not cover it. Do not guess.
- Be concise and clear. Use short paragraphs or a short list when it helps.
- When several podcasts are involved, say which podcast said what."""


class GroundedAnswer(BaseModel):
    answer: str
    found_in_sources: bool
    cited_sources: list[int] = Field(description="Numbers of the sources actually used")


def format_sources(chunks: list[RetrievedChunk]) -> str:
    """Number each chunk and label it with podcast title and time range."""
    blocks = []

    for number, chunk in enumerate(chunks, start=1):
        title = chunk.podcast_title or "Untitled podcast"
        blocks.append(
            f"[{number}] Podcast: {title} | Time: {chunk.timestamp_label}\n{chunk.content}"
        )

    return "\n\n".join(blocks)


def build_answer_messages(
    question: str,
    chunks: list[RetrievedChunk],
    history: list[dict] | None = None,
) -> list[dict]:
    """System rules + recent chat history + sources + the question."""
    messages: list[dict] = [
        {"role": "system", "content": ANSWER_SYSTEM_PROMPT}
    ]

    for turn in (history or [])[-6:]:
        if turn.get("role") in {"user", "assistant"} and turn.get("content"):
            messages.append(
                {
                    "role": turn["role"],
                    "content": str(turn["content"])[:2000],
                }
            )

    sources = format_sources(chunks) if chunks else "(no sources found)"

    messages.append(
        {
            "role": "user",
            "content": f"Sources:\n\n{sources}\n\nQuestion: {question}",
        }
    )

    return messages