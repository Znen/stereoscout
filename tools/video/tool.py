import logging

from core.models import ToolResult
from tools.video.processor import process_video

logger = logging.getLogger(__name__)


def _render(analyses) -> str:
    blocks = []
    for a in analyses:
        hooks = "\n".join(f"- {h}" for h in a.hooks)
        blocks.append(
            f"### {a.platform} · {a.views} просмотров\n{a.url}\n\n"
            f"Хуки:\n{hooks}\n\nСмыслы: {a.meanings}\n\n"
            f"Транскрипт (фрагмент): {a.transcript[:500]}"
        )
    return "\n\n".join(blocks)


class AnalyzeVideosTool:
    name = "analyze_videos"
    description = (
        "Найти и разобрать видео из соцсетей (YouTube, TikTok): транскрипт, "
        "визуал, хуки и смыслы. Для запросов про видео, ролики, тренды, соцсети."
    )
    parameters = {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Тема для поиска видео"},
            "platform": {"type": "string", "enum": ["youtube", "tiktok"],
                         "description": "Платформа (опционально)"},
            "max_videos": {"type": "integer", "description": "Сколько видео разобрать (опционально)"},
        },
        "required": ["query"],
    }

    def __init__(self, settings, llm, repo, adapter_registry, transcriber) -> None:
        self._settings = settings
        self._llm = llm
        self._repo = repo
        self._adapters = adapter_registry
        self._transcriber = transcriber
        self.timeout = settings.video_request_timeout
        self.max_retries = 0

    async def run(self, query: str, platform: str | None = None, max_videos: int | None = None) -> ToolResult:
        s = self._settings
        n = max_videos or s.max_videos_per_request
        adapters = self._adapters.resolve(platform)

        items = []
        for adapter in adapters:
            try:
                items.extend(await adapter.search(query, {"max_videos": n, "min_views": s.min_views}))
            except Exception as exc:  # noqa: BLE001 — деградация: пропускаем платформу
                logger.warning("adapter %s search failed: %s", getattr(adapter, "name", "?"), exc)

        items = [it for it in items if it.views >= s.min_views]
        items.sort(key=lambda it: it.views, reverse=True)
        items = items[:n]

        analyses = []
        for it in items:
            try:
                analyses.append(
                    await process_video(it, s, self._llm, self._repo, self._transcriber)
                )
            except Exception as exc:  # noqa: BLE001 — деградация: пропускаем видео
                logger.warning("process_video failed for %s: %s", it.url, exc)

        if not analyses:
            return ToolResult(source="video",
                              content="По запросу видео не найдено или не удалось разобрать.",
                              citations=[])
        return ToolResult(
            source="video",
            content=_render(analyses),
            citations=[a.url for a in analyses],
            meta={"count": len(analyses)},
        )
