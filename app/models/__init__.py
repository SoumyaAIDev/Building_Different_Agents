"""Import every model here so Alembic and SQLAlchemy can see all tables."""

from app.models.agent import AgentRun, ResearchReport
from app.models.evaluation import EvaluationResult, EvaluationRun
from app.models.podcast import Podcast, Summary, Transcript, TranscriptChunk

__all__ = [
    "AgentRun",
    "EvaluationResult",
    "EvaluationRun",
    "Podcast",
    "ResearchReport",
    "Summary",
    "Transcript",
    "TranscriptChunk",
]