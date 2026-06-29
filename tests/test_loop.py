import asyncio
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
        call_count = 0
        async def run(self, **kw):
            type(self).call_count += 1
            raise RuntimeError("boom")
    reg = ToolRegistry([BoomTool()])
    s = _s()
    results = await run_orchestration("x", "L1", ScriptedLLM(), reg, s)
    assert results == []  # ошибка инструмента → пропуск, без исключения
    assert BoomTool.call_count == s.tool_retries + 1  # ретраи реально срабатывают


class UnknownToolLLM:
    """Первый ответ — tool_call с именем, которого НЕТ в реестре."""
    def __init__(self):
        self.calls = 0
    async def complete(self, role, messages, tools=None):
        self.calls += 1
        if self.calls == 1:
            return {"content": None, "tool_calls": [
                {"id": "1", "name": "unknown_tool", "arguments": '{"query": "x"}'}
            ]}
        return {"content": "done", "tool_calls": None}

@pytest.mark.asyncio
async def test_unknown_tool_name_is_skipped_not_fatal():
    reg = ToolRegistry([FakeTool()])
    results = await run_orchestration("x", "L1", UnknownToolLLM(), reg, _s())
    assert results == []  # неизвестное имя → пропуск, без KeyError


class CapturingLLM:
    """Две итерации: tool_call, затем финал. Сохраняет messages второго вызова."""
    def __init__(self):
        self.calls = 0
        self.second_messages = None
    async def complete(self, role, messages, tools=None):
        self.calls += 1
        if self.calls == 1:
            return {"content": None, "tool_calls": [
                {"id": "1", "name": "perplexity_search", "arguments": '{"query": "x"}'}
            ]}
        self.second_messages = [dict(m) for m in messages]
        return {"content": "done", "tool_calls": None}


@pytest.mark.asyncio
async def test_assistant_tool_calls_use_openai_nested_format():
    # Второй вызов OpenRouter получает assistant-сообщение; его tool_calls
    # обязаны быть в OpenAI-вложенном формате {id,type,function:{name,arguments}},
    # иначе реальный OpenRouter вернёт 400 на многошаговом loop.
    reg = ToolRegistry([FakeTool()])
    llm = CapturingLLM()
    await run_orchestration("x", "L1", llm, reg, _s())
    assistant = [m for m in llm.second_messages if m["role"] == "assistant"][0]
    tc = assistant["tool_calls"][0]
    assert tc["id"] == "1"
    assert tc["type"] == "function"
    assert tc["function"]["name"] == "perplexity_search"
    assert tc["function"]["arguments"] == '{"query": "x"}'
    assert "name" not in tc  # не плоский формат
    # tool-результат сослан на тот же id
    tool_msg = [m for m in llm.second_messages if m["role"] == "tool"][0]
    assert tool_msg["tool_call_id"] == "1"


class _SlowTool:
    name = "perplexity_search"
    description = "d"
    parameters = {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}
    def __init__(self, sleep, timeout=None):
        self._sleep = sleep
        if timeout is not None:
            self.timeout = timeout
    async def run(self, **kw):
        await asyncio.sleep(self._sleep)
        return ToolResult(source="perplexity", content="ok")


def _s_tt(tool_timeout, tool_retries=0):
    return Settings("k", "u", "p", "f", "t", "mo", "ma", 4, 100, 5, 4, 120, tool_timeout, tool_retries, 180, 2)


@pytest.mark.asyncio
async def test_per_tool_timeout_overrides_global():
    # global tool_timeout tiny (0.05), but tool declares timeout=5 → completes
    reg = ToolRegistry([_SlowTool(sleep=0.2, timeout=5)])
    results = await run_orchestration("x", "L1", ScriptedLLM(), reg, _s_tt(0.05))
    assert len(results) == 1
    assert results[0].content == "ok"


@pytest.mark.asyncio
async def test_default_tool_uses_global_timeout_and_times_out():
    # no per-tool timeout → global 0.05 applies, tool sleeps 0.2 → skipped (None)
    reg = ToolRegistry([_SlowTool(sleep=0.2)])
    results = await run_orchestration("x", "L1", ScriptedLLM(), reg, _s_tt(0.05))
    assert results == []


class FailSecondLLM:
    """Первый вызов — tool_call; второй — падает (имитация залипшего/упавшего LLM)."""
    def __init__(self):
        self.calls = 0
    async def complete(self, role, messages, tools=None):
        self.calls += 1
        if self.calls == 1:
            return {"content": None, "tool_calls": [
                {"id": "1", "name": "perplexity_search", "arguments": '{"query": "x"}'}
            ]}
        raise RuntimeError("LLM timeout")


@pytest.mark.asyncio
async def test_orchestrator_llm_failure_returns_partial_results():
    # Если LLM-вызов падает после того, как инструмент уже дал результат,
    # оркестратор отдаёт накопленные результаты, а не пробрасывает исключение.
    reg = ToolRegistry([FakeTool()])
    results = await run_orchestration("x", "L1", FailSecondLLM(), reg, _s())
    assert len(results) == 1
    assert results[0].content == "RESULT:x"


@pytest.mark.asyncio
async def test_tool_max_retries_zero_runs_once():
    class _Boom:
        name = "perplexity_search"
        description = "d"
        parameters = {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}
        max_retries = 0
        calls = 0
        async def run(self, **kw):
            type(self).calls += 1
            raise RuntimeError("boom")
    reg = ToolRegistry([_Boom()])
    results = await run_orchestration("x", "L1", ScriptedLLM(), reg, _s_tt(30, tool_retries=2))
    assert results == []
    assert _Boom.calls == 1  # max_retries=0 honored despite settings.tool_retries=2
