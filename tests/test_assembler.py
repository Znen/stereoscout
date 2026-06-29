import pytest
from core.models import ToolResult, FinalReport
from assembler.assembler import assemble


class FakeLLM:
    async def complete(self, role, messages, tools=None):
        assert role == "assembler"
        return {"content": "## Итог\nКраткое резюме.\n\nДетали...", "tool_calls": None}


@pytest.mark.asyncio
async def test_assemble_builds_report_with_sources():
    results = [
        ToolResult(source="perplexity", content="c1", citations=["http://a"]),
        ToolResult(source="firecrawl", content="c2", meta={"url": "http://b"}),
    ]
    rep = await assemble("q", results, FakeLLM())
    assert isinstance(rep, FinalReport)
    assert "Краткое резюме" in rep.summary
    assert rep.sources == ["http://a", "http://b"]


@pytest.mark.asyncio
async def test_assemble_empty_results_is_honest():
    rep = await assemble("q", [], FakeLLM())
    assert rep.sources == []
