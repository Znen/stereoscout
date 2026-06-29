import json
import pytest
from config.settings import Settings
from core.models import VideoItem, ToolResult
from tools.registry import ToolRegistry
from tools.video.adapters.registry import AdapterRegistry
from tools.video.tool import AnalyzeVideosTool
from orchestrator.loop import run_orchestration


def _s():
    return Settings("k", "u", "p", "f", "t", "mo", "ma", 4, 100, 5, 4, 120, 30, 2, 180, 2,
                    model_vision="mv", model_processor="mp", max_videos_per_request=2, min_views=0)


class FakeRepo:
    def __init__(self): self.store = {}
    async def cache_get_json(self, key, ttl, now=None): return self.store.get(key)
    async def cache_put_json(self, key, value, now=None): self.store[key] = value


class ScriptedLLM:
    """1) orchestrator зовёт analyze_videos; 2) processor отдаёт JSON; 3) финал."""
    def __init__(self): self.calls = 0
    async def complete(self, role, messages, tools=None):
        self.calls += 1
        if role == "processor":
            return {"content": json.dumps({"hooks": ["h"], "meanings": "m"}), "tool_calls": None}
        if role == "orchestrator" and self.calls == 1:
            return {"content": None, "tool_calls": [
                {"id": "1", "name": "analyze_videos", "arguments": json.dumps({"query": "котики"})}
            ]}
        return {"content": "готово", "tool_calls": None}


class FakeAdapter:
    name = "youtube"; provides_captions = True
    async def search(self, query, filters):
        return [VideoItem(platform="youtube", video_id="a", url="http://y/a",
                          views=10, captions_text="текст видео")]


class BoomTranscriber:
    async def transcribe(self, p): raise AssertionError("unused")


@pytest.mark.asyncio
async def test_orchestrator_invokes_video_tool():
    llm = ScriptedLLM()
    areg = AdapterRegistry([FakeAdapter()])
    tool = AnalyzeVideosTool(_s(), llm, FakeRepo(), areg, BoomTranscriber())
    registry = ToolRegistry([tool])
    results = await run_orchestration("разбери видео про котиков", "L2", llm, registry, _s())
    assert len(results) == 1
    assert isinstance(results[0], ToolResult)
    assert results[0].source == "video"
    assert results[0].citations == ["http://y/a"]
