from core.models import FinalReport, ToolResult

_SYSTEM = (
    "Собери из предоставленных данных связный, точный ответ. Опирайся только на данные, "
    "не выдумывай. Приведи ссылки/источники к ключевым утверждениям. Формат: краткое "
    "резюме сверху, затем детали. Markdown. Если данных не хватает — честно укажи пробелы."
)


def _collect_sources(results: list[ToolResult]) -> list[str]:
    seen: list[str] = []
    for r in results:
        for c in r.citations:
            if c not in seen:
                seen.append(c)
        url = r.meta.get("url")
        if url and url not in seen:
            seen.append(url)
    return seen


def _summarize(body_md: str) -> str:
    for para in body_md.split("\n\n"):
        text = para.strip().lstrip("#").strip()
        if text:
            return text[:400]
    return body_md[:400]


async def assemble(query: str, results: list[ToolResult], llm) -> FinalReport:
    data_block = "\n\n".join(
        f"[Источник: {r.source}]\n{r.content}" for r in results
    ) or "[Данные не собраны]"
    messages = [
        {"role": "system", "content": _SYSTEM},
        {"role": "user", "content": f"Запрос: {query}\n\nСобранные данные:\n{data_block}"},
    ]
    msg = await llm.complete("assembler", messages)
    body_md = msg.get("content") or "Недостаточно данных для ответа."
    return FinalReport(
        summary=_summarize(body_md),
        body_md=body_md,
        sources=_collect_sources(results),
    )
