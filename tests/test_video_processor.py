import json
import pytest
from core.models import VideoItem, VideoAnalysis
from config.settings import Settings
from tools.video import processor


def _s():
    return Settings("k", "u", "p", "f", "t", "mo", "ma", 4, 100, 5, 4, 120, 30, 2, 180, 2,
                    model_vision="mv", model_processor="mp", vision_frames=2)


class FakeRepo:
    def __init__(self):
        self.store = {}
    async def cache_get_json(self, key, ttl, now=None):
        return self.store.get(key)
    async def cache_put_json(self, key, value, now=None):
        self.store[key] = value


class ProcLLM:
    """Возвращает JSON хуков/смыслов для роли processor."""
    def __init__(self):
        self.calls = 0
    async def complete(self, role, messages, tools=None):
        self.calls += 1
        return {"content": json.dumps({"hooks": ["хук1"], "meanings": "смысл"}), "tool_calls": None}


class BoomTranscriber:
    async def transcribe(self, media_path):
        raise AssertionError("не должен вызываться при наличии субтитров")


@pytest.mark.asyncio
async def test_process_video_uses_native_captions_and_caches():
    item = VideoItem(platform="youtube", video_id="abc", url="http://y/abc",
                     views=1500, captions_text="готовый транскрипт")
    repo = FakeRepo()
    llm = ProcLLM()
    analysis = await processor.process_video(item, _s(), llm, repo, BoomTranscriber())
    assert isinstance(analysis, VideoAnalysis)
    assert analysis.transcript == "готовый транскрипт"
    assert analysis.hooks == ["хук1"]
    assert analysis.meanings == "смысл"
    # закэшировано
    key = "video:youtube:abc"
    assert key in repo.store
    # повторный вызов берёт из кэша → processor LLM не вызывается снова
    calls_before = llm.calls
    again = await processor.process_video(item, _s(), llm, repo, BoomTranscriber())
    assert again.hooks == ["хук1"]
    assert llm.calls == calls_before
