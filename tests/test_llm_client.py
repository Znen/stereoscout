from types import SimpleNamespace

import pytest
from config.settings import Settings
from llm.client import LLMClient

def _settings():
    return Settings(
        openrouter_api_key="k", openrouter_base_url="http://x/v1",
        perplexity_api_key="p", firecrawl_api_key="f", telegram_bot_token="t",
        model_orchestrator="m-orch", model_assembler="m-asm",
        max_tools_per_request=4, cache_ttl=100, rate_limit_per_min=5,
        max_concurrency=4, request_timeout=120, tool_timeout=30, tool_retries=2,
        long_query_chars=180, multi_question_marks=2,
    )


def _fake_client(captured, message):
    class FakeResp:
        choices = [type("C", (), {"message": message})()]

    class FakeCompletions:
        async def create(self, **kwargs):
            captured.update(kwargs)
            return FakeResp()

    class FakeChat:
        completions = FakeCompletions()

    class FakeClient:
        chat = FakeChat()

    return FakeClient()


@pytest.mark.asyncio
async def test_complete_uses_role_model(monkeypatch):
    captured = {}

    class FakeMessage:
        content = "hi"
        tool_calls = None

    client = LLMClient(_settings())
    monkeypatch.setattr(client, "_client", _fake_client(captured, FakeMessage()))

    msg = await client.complete("assembler", [{"role": "user", "content": "q"}])
    assert captured["model"] == "m-asm"
    assert msg["content"] == "hi"
    assert msg["tool_calls"] is None


@pytest.mark.asyncio
async def test_complete_uses_orchestrator_model(monkeypatch):
    captured = {}

    class FakeMessage:
        content = "hi"
        tool_calls = None

    client = LLMClient(_settings())
    monkeypatch.setattr(client, "_client", _fake_client(captured, FakeMessage()))

    await client.complete("orchestrator", [{"role": "user", "content": "q"}])
    assert captured["model"] == "m-orch"


@pytest.mark.asyncio
async def test_complete_normalizes_tool_calls(monkeypatch):
    captured = {}

    tool_call = SimpleNamespace(
        id="x",
        function=SimpleNamespace(name="foo", arguments="{}"),
    )
    message = SimpleNamespace(content=None, tool_calls=[tool_call])

    client = LLMClient(_settings())
    monkeypatch.setattr(client, "_client", _fake_client(captured, message))

    msg = await client.complete("assembler", [{"role": "user", "content": "q"}])
    assert msg["tool_calls"] == [{"id": "x", "name": "foo", "arguments": "{}"}]
    assert msg["content"] is None
