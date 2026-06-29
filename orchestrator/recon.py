import json
import logging

from core.models import FinalReport, Idea, ReconData

logger = logging.getLogger(__name__)

_MEANINGS_SYSTEM = (
    "Ты — аналитик контента. По данным о видео (транскрипты, хуки, метаданные) "
    "выдели базовые смыслы темы, повторяющиеся паттерны и почему это заходит "
    "аудитории. Кратко, по делу, без воды."
)


async def _collect_videos(query: str, deps) -> tuple[str, list[str]]:
    try:
        tool = deps.registry.get("analyze_videos")
        result = await tool.run(query)
    except Exception as exc:  # noqa: BLE001 — деградация: цепь продолжается без видео
        logger.warning("recon: analyze_videos failed: %s", exc)
        return "", []
    if not result.citations:
        return "", []
    return result.content, list(result.citations)


async def _study_meanings(data: ReconData, llm) -> str:
    source = data.video_md or f"Видео по теме не найдено. Запрос: {data.query}"
    msg = await llm.complete("meanings", [
        {"role": "system", "content": _MEANINGS_SYSTEM},
        {"role": "user", "content": source},
    ])
    return msg.get("content") or ""
