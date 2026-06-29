import httpx

from config.settings import Settings
from core.models import ToolResult

_ENDPOINT = "https://api.firecrawl.dev/v1/scrape"


class FirecrawlTool:
    name = "firecrawl_scrape"
    description = "Спарсить веб-страницу/статью/PDF в markdown. Для первоисточников и документов."
    parameters = {
        "type": "object",
        "properties": {"url": {"type": "string", "description": "URL для парсинга"}},
        "required": ["url"],
    }

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def run(self, url: str) -> ToolResult:
        headers = {"Authorization": f"Bearer {self._settings.firecrawl_api_key}"}
        payload = {"url": url, "formats": ["markdown"]}
        async with httpx.AsyncClient(timeout=self._settings.tool_timeout) as client:
            resp = await client.post(_ENDPOINT, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
        body = data.get("data", {})
        markdown = body.get("markdown", "")
        source_url = body.get("metadata", {}).get("sourceURL", url)
        return ToolResult(source="firecrawl", content=markdown, meta={"url": source_url})
