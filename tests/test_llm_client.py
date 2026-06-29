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
    )

@pytest.mark.asyncio
async def test_complete_uses_role_model(monkeypatch):
    captured = {}

    class FakeMessage:
        content = "hi"
        tool_calls = None

    class FakeResp:
        choices = [type("C", (), {"message": FakeMessage()})()]

    class FakeCompletions:
        async def create(self, **kwargs):
            captured.update(kwargs)
            return FakeResp()

    class FakeChat:
        completions = FakeCompletions()

    class FakeClient:
        chat = FakeChat()

    client = LLMClient(_settings())
    monkeypatch.setattr(client, "_client", FakeClient())

    msg = await client.complete("assembler", [{"role": "user", "content": "q"}])
    assert captured["model"] == "m-asm"
    assert msg["content"] == "hi"
