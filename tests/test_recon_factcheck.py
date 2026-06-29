import pytest
from core.models import ToolResult
from orchestrator import recon


class FakeRegistry:
    def __init__(self, tool):
        self._tool = tool
    def get(self, name):
        assert name == "perplexity_search"
        return self._tool


class FakePerplexity:
    def __init__(self, result):
        self._result = result
        self.last_query = None
    async def run(self, query):
        self.last_query = query
        return self._result


class FakeDeps:
    def __init__(self, registry):
        self.registry = registry


@pytest.mark.asyncio
async def test_factcheck_empty_claims_skips():
    deps = FakeDeps(FakeRegistry(FakePerplexity(ToolResult(source="perplexity", content="x"))))
    assert await recon._factcheck([], deps) == ("", [])


@pytest.mark.asyncio
async def test_factcheck_calls_perplexity_and_collects_sources():
    pplx = FakePerplexity(ToolResult(source="perplexity", content="проверено",
                                     citations=["http://a", "http://b"]))
    deps = FakeDeps(FakeRegistry(pplx))
    md, sources = await recon._factcheck(["claim1", "claim2"], deps)
    assert md == "проверено"
    assert sources == ["http://a", "http://b"]
    assert "claim1" in pplx.last_query and "claim2" in pplx.last_query


@pytest.mark.asyncio
async def test_factcheck_degrades_on_error():
    class Boom:
        async def run(self, query):
            raise RuntimeError("pplx down")
    deps = FakeDeps(FakeRegistry(Boom()))
    assert await recon._factcheck(["claim"], deps) == ("", [])
