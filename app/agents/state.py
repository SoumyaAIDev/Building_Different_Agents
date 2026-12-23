"""What the agent remembers while it works (saved in PostgreSQL by the checkpointer)."""

import uuid
from dataclasses import dataclass, field
from typing import Annotated, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class AgentState(TypedDict):
    # add_messages APPENDS new messages instead of replacing the list
    messages: Annotated[list[AnyMessage], add_messages]


@dataclass
class AgentContext:
    """Fixed facts about one run, given to the tools (not decided by the LLM)."""

    run_id: uuid.UUID
    podcast_ids: list[uuid.UUID] = field(default_factory=list)
    user_email: str | None = None7j