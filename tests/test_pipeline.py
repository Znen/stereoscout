import asyncio
import dataclasses
import pytest
from core.models import ResearchRequest, FinalReport, ToolResult
from bot.pipeline import handle_query, Deps
from config.settings import Settings

def _s():
    return Settings("k","u","p","f","t","mo","ma",4,100,5,4,120,30,2,180,2)

class FakeRepo:
    def __init__(self, cached=None):
        self._cached = cached
        self.saved = None
    async def get_cached(self, query, ttl, now=None):
        return self._cached
    async def save(self, req, report, now=None):
        self.saved = (req, report)

class FakeLLM:
    async def complete(self, role, messages, tools=None):
        if role == "orchestrator":
            return {"content": None, "tool_calls": [
                {"id":"1","name":"perplexity_search","arguments":'{"query":"x"}'}]}
        return {"content": "## Итог\nрезюме", "tool_calls": None}

class FakeTool:
    name="perplexity_search"; description="d"
    parameters={"type":"object","properties":{"query":{"type":"string"}},"required":["query"]}
    async def run(self, **kw): return ToolResult(source="perplexity", content="c", citations=["http://a"])

@pytest.mark.asyncio
async def test_cache_hit_short_circuits():
    cached = FinalReport(summary="s", body_md="b")
    from tools.registry import ToolRegistry
    deps = Deps(_s(), FakeLLM(), ToolRegistry([FakeTool()]), FakeRepo(cached=cached))
    req = ResearchRequest(user_id=1, chat_id=1, query="q", level="L1")
    rep = await handle_query(req, deps)
    assert rep is cached

@pytest.mark.asyncio
async def test_full_path_runs_and_saves():
    from tools.registry import ToolRegistry
    repo = FakeRepo(cached=None)
    deps = Deps(_s(), FakeLLM(), ToolRegistry([FakeTool()]), repo)
    req = ResearchRequest(user_id=1, chat_id=1, query="Кто такой X?", level="L1")
    rep = await handle_query(req, deps)
    assert "резюме" in rep.body_md
    assert repo.saved is not None
    assert rep.sources == ["http://a"]


class SlowLLM:
    async def complete(self, role, messages, tools=None):
        await asyncio.sleep(1)
        return {"content": "## Итог\nрезюме", "tool_calls": None}


@pytest.mark.asyncio
async def test_request_timeout_raises():
    from tools.registry import ToolRegistry
    tiny_settings = dataclasses.replace(_s(), request_timeout=0.05)
    deps = Deps(tiny_settings, SlowLLM(), ToolRegistry([FakeTool()]), FakeRepo(cached=None))
    req = ResearchRequest(user_id=1, chat_id=1, query="slow query", level="L1")
    with pytest.raises(asyncio.TimeoutError):
        await handle_query(req, deps)
