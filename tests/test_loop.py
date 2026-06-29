import pytest
from core.models import ToolResult
from tools.registry import ToolRegistry
from orchestrator.loop import run_orchestration
from config.settings import Settings

def _s():
    return Settings("k","u","p","f","t","mo","ma",4,100,5,4,120,30,2,180,2)

class FakeTool:
    name = "perplexity_search"
    description = "d"
    parameters = {"type":"object","properties":{"query":{"type":"string"}},"required":["query"]}
    async def run(self, **kw):
        return ToolResult(source="perplexity", content="RESULT:" + kw["query"])

class ScriptedLLM:
    """Первый ответ — tool_call, второй — финальный текст."""
    def __init__(self):
        self.calls = 0
    async def complete(self, role, messages, tools=None):
        self.calls += 1
        if self.calls == 1:
            return {"content": None, "tool_calls": [
                {"id": "1", "name": "perplexity_search", "arguments": '{"query": "x"}'}
            ]}
        return {"content": "done", "tool_calls": None}

@pytest.mark.asyncio
async def test_loop_executes_tool_and_collects_results():
    reg = ToolRegistry([FakeTool()])
    results = await run_orchestration("x", "L1", ScriptedLLM(), reg, _s())
    assert len(results) == 1
    assert results[0].content == "RESULT:x"

@pytest.mark.asyncio
async def test_tool_error_is_skipped_not_fatal():
    class BoomTool(FakeTool):
        async def run(self, **kw):
            raise RuntimeError("boom")
    reg = ToolRegistry([BoomTool()])
    results = await run_orchestration("x", "L1", ScriptedLLM(), reg, _s())
    assert results == []  # ошибка инструмента → пропуск, без исключения
