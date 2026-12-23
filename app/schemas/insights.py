"""The structured output the LLM must return for a podcast (validated by Pydantic).

OpenAI 'structured outputs' needs every field to be required, so there are no defaults.
"""

from pydantic import BaseModel, Field


class Guest(BaseModel):
    name: str
    description: str = Field(description="One-sentence introduction of who they are")


class Resource(BaseModel):
    title: str
    kind: str = Field(description="book, article, course, website, paper or other")
    mentioned_context: str = Field(description="Why it was mentioned, in one sentence")


class Chapter(BaseModel):
    title: str
    start_seconds: float
    summary: str


class PodcastInsights(BaseModel):
    title: str
    guests: list[Guest]
    main_topics: list[str]
    short_summary: str = Field(description="2-3 sentences")
    detailed_summary: str = Field(description="3-5 paragraphs")
    key_takeaways: list[str]
    discussion_points: list[str]
    technologies: list[str] = Field(description="Technologies, tools and products mentioned")
    resources: list[Resource]
    action_items: list[str]
    chapters: list[Chapter]