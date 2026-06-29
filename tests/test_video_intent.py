# tests/test_video_intent.py
import asyncio
import pytest
from config.settings import Settings
from core.models import ResearchRequest, FinalReport
from orchestrator.classifier import looks_like_video_intent
from bot.pipeline import Deps, handle_query


def test_video_intent_detection():
    assert looks_like_video_intent("разбери видео про котов") is True
    assert looks_like_video_intent("что в тренде на TikTok") is True
    assert looks_like_video_intent("сколько весит Юпитер") is False


class SlowLLM:
    async def complete(self, role, messages, tools=None):
        await asyncio.sleep(0.05)
        return {"content": "x", "tool_calls": None}


class NoTools:
    def schemas(self):
        return []
    def get(self, name):
        raise KeyError(name)


class FakeRepo:
    async def get_cached(self, query, ttl, now=None):
        return None
    async def save(self, req, report, now=None):
        return None


def _deps():
    # request_timeout=0 (12-я позиция) → не-видео мгновенно ловит TimeoutError;
    # video_request_timeout=5 → видео-запрос успевает.
    s = Settings("k", "u", "p", "f", "t", "mo", "ma", 4, 100, 5, 4,
                 0, 30, 2, 180, 2, video_request_timeout=5)
    return Deps(settings=s, llm=SlowLLM(), registry=NoTools(), repo=FakeRepo())


@pytest.mark.asyncio
async def test_non_video_query_uses_short_timeout():
    req = ResearchRequest(user_id=1, chat_id=1, query="факт про Юпитер", level="L1")
    with pytest.raises(asyncio.TimeoutError):
        await handle_query(req, _deps())


@pytest.mark.asyncio
async def test_video_query_uses_long_timeout():
    req = ResearchRequest(user_id=1, chat_id=1, query="разбери видео про Юпитер", level="L1")
    report = await handle_query(req, _deps())
    assert isinstance(report, FinalReport)
