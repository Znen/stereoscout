import httpx

from config.settings import Settings
from core.models import ToolResult

_ENDPOINT = "https://api.perplexity.ai/chat/completions"


class PerplexityTool:
    name = "perplexity_search"
    description = "Поиск свежих фактов с подтверждающими ссылками. Для фактических вопросов."
    parameters = {
        "type": "object",
        "properties": {"query": {"type": "string", "description": "Поисковый запрос"}},
        "required": ["query"],
    }

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def run(self, query: str) -> ToolResult:
        headers = {"Authorization": f"Bearer {self._settings.perplexity_api_key}"}
        payload = {
            "model": "sonar",
            "messages": [{"role": "user", "content": query}],
        }
        async with httpx.AsyncClient(timeout=self._settings.tool_timeout) as client:
            resp = await client.post(_ENDPOINT, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
        choices = data.get("choices") or []
        content = ""
        if choices:
            content = (choices[0].get("message") or {}).get("content") or ""
        citations = data.get("citations") or []
        return ToolResult(source="perplexity", content=content, citations=citations)
