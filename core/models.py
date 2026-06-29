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
    level: Literal["L1", "L2", "L3"]


class FinalReport(BaseModel):
    summary: str
    body_md: str
    sources: list[str] = Field(default_factory=list)


class VideoItem(BaseModel):
    platform: str
    video_id: str
    url: str
    download_url: str | None = None
    title: str = ""
    caption: str = ""
    views: int = 0
    author: str = ""
    duration: float | None = None
    captions_text: str | None = None


class VideoAnalysis(BaseModel):
    platform: str
    video_id: str
    url: str
    views: int = 0
    transcript: str = ""
    visual_notes: str = ""
    hooks: list[str] = Field(default_factory=list)
    meanings: str = ""


class Idea(BaseModel):
    title: str
    rationale: str = ""
    sources: list[str] = Field(default_factory=list)


class ReconData(BaseModel):
    query: str
    video_md: str = ""
    video_sources: list[str] = Field(default_factory=list)
    meanings: str = ""
    hypotheses: list[str] = Field(default_factory=list)
    claims: list[str] = Field(default_factory=list)
    factcheck_md: str = ""
    factcheck_sources: list[str] = Field(default_factory=list)
    ideas: list[Idea] = Field(default_factory=list)
