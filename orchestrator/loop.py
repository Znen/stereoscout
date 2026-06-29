import asyncio
import json
import logging

from config.settings import Settings
from core.models import ToolResult

logger = logging.getLogger(__name__)

_SYSTEM = (
    "Ты — Агент-разведчик. Используй инструменты, идя от простого к сложному. "
    "Простой фактический вопрос → perplexity_search. Нужны первоисточники, статьи, "
    "PDF или несколько подвопросов → добавь firecrawl_scrape. "
    "Нужны видео, ролики, тренды или контент соцсетей → analyze_videos. "
    "Не вызывай лишних инструментов. Всегда сохраняй источники."
)


async def _run_tool(tool, args: dict, settings: Settings) -> ToolResult | None:
    timeout = getattr(tool, "timeout", None) or settings.tool_timeout
    retries = getattr(tool, "max_retries", None)
    if retries is None:
        retries = settings.tool_retries
    for attempt in range(retries + 1):
        try:
            return await asyncio.wait_for(tool.run(**args), timeout=timeout)
        except Exception as exc:  # noqa: BLE001 — деградация: пропускаем инструмент
            logger.warning("tool %s failed (attempt %d): %s", tool.name, attempt + 1, exc)
            if attempt < retries:
                await asyncio.sleep(2 ** attempt)
    return None


async def run_orchestration(query, level, llm, registry, settings: Settings) -> list[ToolResult]:
    messages = [
        {"role": "system", "content": _SYSTEM},
        {"role": "user", "content": f"[Уровень сложности: {level}] {query}"},
    ]
    results: list[ToolResult] = []
    tool_budget = settings.max_tools_per_request

    while tool_budget > 0:
        try:
            msg = await llm.complete("orchestrator", messages, tools=registry.schemas())
        except Exception as exc:  # noqa: BLE001 — деградация: отдаём накопленные результаты
            logger.warning(
                "orchestrator LLM call failed: %s — возвращаю накопленные результаты", exc
            )
            break
        tool_calls = msg.get("tool_calls")
        if not tool_calls:
            break
        # Назад в OpenRouter assistant.tool_calls обязаны быть в OpenAI-вложенном
        # формате; плоский {id,name,arguments} из llm.complete ломает 2-й вызов (400).
        api_tool_calls = [
            {
                "id": c["id"],
                "type": "function",
                "function": {"name": c["name"], "arguments": c["arguments"]},
            }
            for c in tool_calls
        ]
        messages.append({"role": "assistant", "content": msg.get("content"), "tool_calls": api_tool_calls})
        for call in tool_calls:
            if tool_budget <= 0:
                break
            tool_budget -= 1
            try:
                args = json.loads(call["arguments"]) if call["arguments"] else {}
                tool = registry.get(call["name"])
                res = await _run_tool(tool, args, settings)
            except Exception as exc:  # noqa: BLE001 — деградация: неизвестный/упавший инструмент
                logger.warning("tool lookup/exec failed for %s: %s", call["name"], exc)
                res = None
            if res is not None:
                results.append(res)
                tool_content = res.content
            else:
                tool_content = f"[инструмент {call['name']} недоступен — пропуск]"
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": tool_content})
    return results
