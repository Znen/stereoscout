import pytest
from core.models import ReconData, ToolResult
from orchestrator import recon


class FakeRegistry:
    def __init__(self, tool):
        self._tool = tool
    def get(self, name):
        return self._tool


class FakeVideoTool:
    def __init__(self, result):
        self._result = result
    async def run(self, query):
        return self._result


class FakeDeps:
    def __init__(self, registry, llm=None):
        self.registry = registry
        self.llm = llm


class MeaningsLLM:
    async def complete(self, role, messages, tools=None):
        assert role == "meanings"
        return {"content": "смыслы: тренд на короткие хуки", "tool_calls": None}


@pytest.mark.asyncio
async def test_collect_videos_returns_content_and_sources():
    tool = FakeVideoTool(ToolResult(source="video", content="VID", citations=["http://y/a"]))
    deps = FakeDeps(FakeRegistry(tool))
    content, sources = await recon._collect_videos("тренды", deps)
    assert content == "VID"
    assert sources == ["http://y/a"]


@pytest.mark.asyncio
async def test_collect_videos_empty_when_no_citations():
    tool = FakeVideoTool(ToolResult(source="video", content="По запросу видео не найдено.", citations=[]))
    deps = FakeDeps(FakeRegistry(tool))
    assert await recon._collect_videos("тренды", deps) == ("", [])


@pytest.mark.asyncio
async def test_collect_videos_degrades_on_error():
    class BoomTool:
        async def run(self, query):
            raise RuntimeError("apify down")
    deps = FakeDeps(FakeRegistry(BoomTool()))
    assert await recon._collect_videos("тренды", deps) == ("", [])


@pytest.mark.asyncio
async def test_study_meanings_uses_llm():
    data = ReconData(query="тренды", video_md="VID")
    out = await recon._study_meanings(data, MeaningsLLM())
    assert "тренд" in out


class BoomLLM:
    async def complete(self, role, messages, tools=None):
        raise RuntimeError("llm down")


@pytest.mark.asyncio
async def test_study_meanings_degrades_on_llm_error():
    from core.models import ReconData
    data = ReconData(query="q", video_md="VID")
    assert await recon._study_meanings(data, BoomLLM()) == ""
