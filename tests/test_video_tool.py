import json
import pytest
from core.models import VideoItem, ToolResult
from config.settings import Settings
from tools.video.adapters.registry import AdapterRegistry
from tools.video.tool import AnalyzeVideosTool


def _s():
    return Settings("k", "u", "p", "f", "t", "mo", "ma", 4, 100, 5, 4, 120, 30, 2, 180, 2,
                    model_vision="mv", model_processor="mp", max_videos_per_request=2, min_views=1000)


class FakeRepo:
    def __init__(self):
        self.store = {}
    async def cache_get_json(self, key, ttl, now=None):
        return self.store.get(key)
    async def cache_put_json(self, key, value, now=None):
        self.store[key] = value


class ProcLLM:
    async def complete(self, role, messages, tools=None):
        return {"content": json.dumps({"hooks": ["h"], "meanings": "m"}), "tool_calls": None}


class FakeAdapter:
    name = "youtube"
    provides_captions = True
    def __init__(self, items):
        self._items = items
    async def search(self, query, filters):
        return self._items


class BoomTranscriber:
    async def transcribe(self, media_path):
        raise AssertionError("captions present, transcriber unused")


@pytest.mark.asyncio
async def test_analyze_videos_returns_toolresult_top_n():
    items = [
        VideoItem(platform="youtube", video_id="a", url="http://y/a", views=3000, captions_text="ta"),
        VideoItem(platform="youtube", video_id="b", url="http://y/b", views=5000, captions_text="tb"),
        VideoItem(platform="youtube", video_id="c", url="http://y/c", views=500,  captions_text="tc"),
    ]
    reg = AdapterRegistry([FakeAdapter(items)])
    tool = AnalyzeVideosTool(_s(), ProcLLM(), FakeRepo(), reg, BoomTranscriber())
    res = await tool.run(query="topic")
    assert isinstance(res, ToolResult)
    assert res.source == "video"
    # min_views=1000 отсекает 'c'; max=2 → топ-2 по просмотрам: b(5000), a(3000)
    assert res.citations == ["http://y/b", "http://y/a"]
    assert "h" in res.content


@pytest.mark.asyncio
async def test_analyze_videos_no_results_degrades():
    reg = AdapterRegistry([FakeAdapter([])])
    tool = AnalyzeVideosTool(_s(), ProcLLM(), FakeRepo(), reg, BoomTranscriber())
    res = await tool.run(query="topic")
    assert res.source == "video"
    assert res.citations == []
    assert "не найдено" in res.content.lower()


class BoomAdapter:
    name = "boom"
    provides_captions = True
    async def search(self, query, filters):
        raise RuntimeError("network down")


@pytest.mark.asyncio
async def test_adapter_failure_degrades():
    reg = AdapterRegistry([BoomAdapter()])
    tool = AnalyzeVideosTool(_s(), ProcLLM(), FakeRepo(), reg, BoomTranscriber())
    res = await tool.run(query="topic")
    assert res.source == "video"
    assert res.citations == []
    assert "не найдено" in res.content.lower()


async def _boom_process(*args, **kwargs):
    raise RuntimeError("proc failure")


@pytest.mark.asyncio
async def test_process_video_failure_degrades(monkeypatch):
    items = [VideoItem(platform="youtube", video_id="a", url="http://y/a", views=2000, captions_text="t")]
    reg = AdapterRegistry([FakeAdapter(items)])
    monkeypatch.setattr("tools.video.tool.process_video", _boom_process)
    tool = AnalyzeVideosTool(_s(), ProcLLM(), FakeRepo(), reg, BoomTranscriber())
    res = await tool.run(query="topic")
    assert res.source == "video"
    assert res.citations == []
    assert "не найдено" in res.content.lower()


@pytest.mark.asyncio
async def test_analyze_videos_declares_long_timeout_and_no_retries():
    reg = AdapterRegistry([FakeAdapter([])])
    s = _s()
    tool = AnalyzeVideosTool(s, ProcLLM(), FakeRepo(), reg, BoomTranscriber())
    assert tool.timeout == s.video_request_timeout
    assert tool.max_retries == 0
