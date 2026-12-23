"""Retrieval metrics. Pure functions, so they are easy to test and fully reproducible.

A retrieved chunk is RELEVANT if its time range overlaps any gold time range where the
answer is spoken. We label time ranges (not chunk ids) so labels survive re-chunking.
"""

from statistics import mean

Span = tuple[float, float]


def overlaps(chunk: Span, gold: Span) -> bool:
    return chunk[0] < gold[1] and chunk[1] > gold[0]


def is_relevant(chunk: Span, gold_spans: list[Span]) -> bool:
    return any(overlaps(chunk, g) for g in gold_spans)


def precision_at_k(retrieved: list[Span], gold: list[Span], k: int) -> float:
    """Relevant chunks in the top k, divided by k."""
    return sum(is_relevant(c, gold) for c in retrieved[:k]) / k


def recall_at_k(retrieved: list[Span], gold: list[Span], k: int) -> float:
    """Gold ranges covered by at least one top-k chunk, divided by the number of gold ranges."""
    if not gold:
        return 0.0

    top = retrieved[:k]
    return sum(any(overlaps(c, g) for c in top) for g in gold) / len(gold)


def hit_at_k(retrieved: list[Span], gold: list[Span], k: int) -> bool:
    return any(is_relevant(c, gold) for c in retrieved[:k])


def reciprocal_rank(retrieved: list[Span], gold: list[Span]) -> float:
    """1 / rank of the first relevant chunk, or 0 if none is relevant."""
    for rank, chunk in enumerate(retrieved, start=1):
        if is_relevant(chunk, gold):
            return 1.0 / rank
    return 0.0


def _avg(values: list[float | None]) -> float | None:
    clean = [v for v in values if v is not None]
    return round(mean(clean), 4) if clean else None


def aggregate(rows: list[dict]) -> dict:
    """Average the per-question results into the run's headline metrics."""
    answerable = [r for r in rows if r["answerable"]]
    unanswerable = [r for r in rows if not r["answerable"]]

    return {
        "questions": len(rows),
        "answerable_questions": len(answerable),
        "unanswerable_questions": len(unanswerable),
        "precision_at_k": _avg([r["precision_at_k"] for r in answerable]),
        "recall_at_k": _avg([r["recall_at_k"] for r in answerable]),
        "hit_rate": _avg([1.0 if r["hit"] else 0.0 for r in answerable]),
        "mrr": _avg([r["reciprocal_rank"] for r in answerable]),
        "faithfulness": _avg([r["faithfulness"] for r in rows]),
        "answer_relevance": _avg([r["answer_relevance"] for r in answerable]),
        "abstention_accuracy": _avg(
            [1.0 if r["abstained"] else 0.0 for r in unanswerable]
        ),
    }