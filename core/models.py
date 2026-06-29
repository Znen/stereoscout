from typing import Literal

from pydantic import BaseModel, Field


class ToolResult(BaseModel):
    source: str
    content: str
    citations: list[str] = Field(default_factory=list)
    meta: dict = Field(default_factory=dict)


class ResearchRequest(BaseModel):
    user_id: int
    chat_id: int
    query: str
    level: Literal["L1", "L2"]


class FinalReport(BaseModel):
    summary: str
    body_md: str
    sources: list[str] = Field(default_factory=list)
