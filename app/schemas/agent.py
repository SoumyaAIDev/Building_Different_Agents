import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class AgentRunRequest(BaseModel):
    message: str = Field(min_length=2, max_length=4000)
    podcast_ids: list[uuid.UUID] = Field(default_factory=list)
    user_email: str | None = Field(
        default=None,
        max_length=320,
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
    )


class AgentRunCreated(BaseModel):
    run_id: uuid.UUID
    status: str


class AgentConfirmRequest(BaseModel):
    approved: bool


class AgentRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    run_id: uuid.UUID = Field(validation_alias="id")
    user_message: str
    podcast_ids: list[str]
    status: str
    steps: list[dict]
    pending_action: dict | None
    final_output: str | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime


class AgentRunSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    run_id: uuid.UUID = Field(validation_alias="id")
    user_message: str
    status: str
    created_at: datetime