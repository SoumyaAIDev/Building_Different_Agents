import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class EvaluationRunRequest(BaseModel):
    top_k: int = Field(default=5, ge=1, le=20)
    mode: Literal["hybrid", "vector"] = "hybrid"
    use_judge: bool = True


class EvaluationRunCreated(BaseModel):
    evaluation_run_id: uuid.UUID
    status: str


class EvaluationRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    run_id: uuid.UUID = Field(validation_alias="id")
    status: str
    config: dict
    metrics: dict | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime


class EvaluationResultOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    question: str
    expected_answer: str
    answerable: bool
    generated_answer: str
    retrieved: list[dict]
    precision_at_k: float | None
    recall_at_k: float | None
    hit: bool | None
    reciprocal_rank: float | None
    answer_relevance: float | None
    faithfulness: float | None
    abstained: bool


class EvaluationResultsResponse(BaseModel):
    run: EvaluationRunOut | None
    results: list[EvaluationResultOut]
    history: list[EvaluationRunOut]
    dataset_available: bool
