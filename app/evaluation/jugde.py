"""LLM-as-judge for answer quality (temperature 0 for stability)."""

from pydantic import BaseModel

from app.core.config import get_settings
from app.services.llm import get_llm


class ClaimCheck(BaseModel):
    claim: str
    supported: bool


class FaithfulnessJudgement(BaseModel):
    claims: list[ClaimCheck]


class RelevanceJudgement(BaseModel):
    score: int  # 1 (wrong/irrelevant) to 5 (fully matches the expected answer)
    reason: str


FAITHFULNESS_PROMPT = """Split the ANSWER into its factual claims (ignore citations like [1]).
For each claim decide if it is directly supported by the CONTEXT. Be strict."""


RELEVANCE_PROMPT = """Score from 1 to 5 how well the ANSWER answers the QUESTION compared with the
EXPECTED ANSWER. 5 = same meaning and complete, 3 = partly correct, 1 = wrong or off-topic."""


def judge_faithfulness(answer: str, context: str) -> float | None:
    """Supported claims / all claims. None if the answer makes no claims."""
    result = get_llm().structured(
        [
            {"role": "system", "content": FAITHFULNESS_PROMPT},
            {
                "role": "user",
                "content": f"CONTEXT:\n{context}\n\nANSWER:\n{answer}",
            },
        ],
        FaithfulnessJudgement,
        model=get_settings().llm_small_model,
        temperature=0,
    )

    if not result.claims:
        return None

    return sum(c.supported for c in result.claims) / len(result.claims)


def judge_relevance(question: str, expected: str, answer: str) -> float:
    """Score 1-5 mapped to 0-1."""
    result = get_llm().structured(
        [
            {"role": "system", "content": RELEVANCE_PROMPT},
            {
                "role": "user",
                "content": (
                    f"QUESTION: {question}\n\n"
                    f"EXPECTED ANSWER: {expected}\n\n"
                    f"ANSWER: {answer}"
                ),
            },
        ],
        RelevanceJudgement,
        model=get_settings().llm_small_model,
        temperature=0,
    )

    return (min(max(result.score, 1), 5) - 1) / 4