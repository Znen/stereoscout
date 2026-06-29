import json
import pytest
from core.models import ToolResult, FinalReport
from orchestrator import recon


class ChainLLM:
    """Ветвится по роли: meanings → текст; ideate → JSON; final_ideas → JSON."""
    async def complete(self, role, messages, tools=None):
        if role == "meanings":
            return {"content": "смыслы", "tool_calls": None}
        if role == "ideate":
            return {"content": json.dumps({"hypotheses": ["h1"], "claims": ["c1"]}), "tool_calls": None}
        if role == "final_ideas":
            return {"content": json.dumps({"ideas": [
                {"title": "идея1", "rationale": "r", "sources": ["http://src"]},
            ]}), "tool_calls": None}
        raise AssertionError(f"unexpected role {role}")


class FakeVideoTool:
    async def run(self, query):
        return ToolResult(source="video", content="VID", citations=["http://y/a"])


class FakePerplexity:
    async def run(self, query):
        return ToolResult(source="perplexity", content="факты", citations=["http://pp"])


class Registry:
    def __init__(self):
        self._tools = {"analyze_videos": FakeVideoTool(), "perplexity_search": FakePerplexity()}
    def get(self, name):
        return self._tools[name]


class Settings:
    idea_count = 5


class Deps:
    def __init__(self):
        self.settings = Settings()
        self.llm = ChainLLM()
        self.registry = Registry()


@pytest.mark.asyncio
async def test_run_recon_chain_full():
    report = await recon.run_recon_chain("тренды и идеи для рилс", Deps())
    assert isinstance(report, FinalReport)
    assert "VID" in report.body_md          # видео
    assert "смыслы" in report.body_md       # meanings
    assert "факты" in report.body_md        # factcheck
    assert "идея1" in report.body_md        # финальные идеи
    # источники из видео + фактчека
    assert "http://y/a" in report.sources
    assert "http://pp" in report.sources


@pytest.mark.asyncio
async def test_run_recon_chain_no_video_degrades():
    class EmptyVideo:
        async def run(self, query):
            return ToolResult(source="video", content="нет", citations=[])
    deps = Deps()
    deps.registry._tools["analyze_videos"] = EmptyVideo()
    report = await recon.run_recon_chain("идеи", deps)
    assert isinstance(report, FinalReport)
    assert report.body_md  # не падает, отчёт собран
