import httpx, pytest, respx
from config.settings import Settings
from core.models import ResearchRequest
from bot.pipeline import Deps, handle_query
from bot.delivery import build_delivery
from tools.perplexity import PerplexityTool
from tools.registry import ToolRegistry

def _s():
    return Settings("k","http://x/v1","px","fc","tg","mo","ma",4,100,5,4,120,30,2,180,2)

class ScriptedLLM:
    def __init__(self): self.n = 0
    async def complete(self, role, messages, tools=None):
        if role == "orchestrator":
            self.n += 1
            if self.n == 1:
                return {"content": None, "tool_calls":[
                    {"id":"1","name":"perplexity_search","arguments":'{"query":"x"}'}]}
            return {"content": None, "tool_calls": None}
        return {"content": "## Итог\nПроверенный ответ.", "tool_calls": None}

class MemRepo:
    async def get_cached(self, q, ttl, now=None): return None
    async def save(self, req, report, now=None): pass

@pytest.mark.asyncio
@respx.mock
async def test_end_to_end_smoke():
    respx.post("https://api.perplexity.ai/chat/completions").mock(
        return_value=httpx.Response(200, json={
            "choices":[{"message":{"content":"Факт"}}], "citations":["http://a"]})
    )
    deps = Deps(_s(), ScriptedLLM(), ToolRegistry([PerplexityTool(_s())]), MemRepo())
    req = ResearchRequest(user_id=1, chat_id=1, query="Кто такой X?", level="L1")
    report = await handle_query(req, deps)
    assert "Проверенный ответ" in report.body_md
    assert report.sources == ["http://a"]
    text, file_bytes = build_delivery(report)
    assert file_bytes is None
    assert "Проверенный ответ" in text
