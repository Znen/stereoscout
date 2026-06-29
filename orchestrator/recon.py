import json
import logging

from core.models import FinalReport, Idea, ReconData

logger = logging.getLogger(__name__)

_MEANINGS_SYSTEM = (
    "Ты — аналитик контента. По данным о видео (транскрипты, хуки, метаданные) "
    "выдели базовые смыслы темы, повторяющиеся паттерны и почему это заходит "
    "аудитории. Кратко, по делу, без воды."
)

_IDEATE_SYSTEM = (
    "На основе смыслов и данных о видео предложи идеи-гипотезы для нового контента "
    "и выдели фактические утверждения, которые стоит проверить. Верни строго JSON "
    '{"hypotheses": ["..."], "claims": ["..."]} без пояснений.'
)

_FINAL_SYSTEM = (
    "Сформулируй финальные идеи для нового контента с учётом смыслов, гипотез и "
    "результатов проверки фактов. Для каждой идеи дай краткое обоснование и, если "
    "есть, ссылки-пруфы. Верни строго JSON "
    '{"ideas": [{"title": "...", "rationale": "...", "sources": ["..."]}]} без пояснений.'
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
    try:
        msg = await llm.complete("meanings", [
            {"role": "system", "content": _MEANINGS_SYSTEM},
            {"role": "user", "content": source},
        ])
    except Exception as exc:  # noqa: BLE001 — деградация: смыслы не выделены
        logger.warning("recon: study_meanings failed: %s", exc)
        return ""
    return msg.get("content") or ""


async def _generate_hypotheses(data: ReconData, llm) -> tuple[list[str], list[str]]:
    user = f"Запрос: {data.query}\n\nСмыслы:\n{data.meanings}\n\nВидео:\n{data.video_md}"
    msg = await llm.complete("ideate", [
        {"role": "system", "content": _IDEATE_SYSTEM},
        {"role": "user", "content": user},
    ])
    raw = msg.get("content") or "{}"
    try:
        parsed = json.loads(raw)
    except (ValueError, TypeError):
        parsed = {}
    hyps = parsed.get("hypotheses")
    claims = parsed.get("claims")
    return (
        hyps if isinstance(hyps, list) else [],
        claims if isinstance(claims, list) else [],
    )


async def _factcheck(claims: list[str], deps) -> tuple[str, list[str]]:
    if not claims:
        return "", []
    query = "Проверь достоверность утверждений:\n" + "\n".join(f"- {c}" for c in claims)
    try:
        tool = deps.registry.get("perplexity_search")
        result = await tool.run(query)
    except Exception as exc:  # noqa: BLE001 — деградация: идеи без пруфов
        logger.warning("recon: factcheck failed: %s", exc)
        return "", []
    return result.content, list(result.citations)


async def _final_ideas(data: ReconData, llm, count: int) -> list[Idea]:
    user = (
        f"Запрос: {data.query}\n\nСмыслы:\n{data.meanings}\n\n"
        f"Гипотезы:\n{chr(10).join(data.hypotheses)}\n\n"
        f"Проверка фактов:\n{data.factcheck_md}\n\n"
        f"Дай ровно {count} идей."
    )
    try:
        msg = await llm.complete("final_ideas", [
            {"role": "system", "content": _FINAL_SYSTEM},
            {"role": "user", "content": user},
        ])
    except Exception as exc:  # noqa: BLE001 — деградация: идеи не сгенерированы
        logger.warning("recon: final_ideas failed: %s", exc)
        return []
    raw = msg.get("content") or "{}"
    try:
        parsed = json.loads(raw)
    except (ValueError, TypeError):
        return []
    items = parsed.get("ideas")
    if not isinstance(items, list):
        return []
    ideas: list[Idea] = []
    for it in items[:count]:
        if not isinstance(it, dict):
            continue
        title = it.get("title")
        if not title:
            continue
        srcs = it.get("sources")
        ideas.append(Idea(
            title=str(title),
            rationale=str(it.get("rationale", "")),
            sources=[str(s) for s in srcs] if isinstance(srcs, list) else [],
        ))
    return ideas


async def run_recon_chain(query: str, deps) -> FinalReport:
    data = ReconData(query=query)
    data.video_md, data.video_sources = await _collect_videos(query, deps)
    data.meanings = await _study_meanings(data, deps.llm)
    data.hypotheses, data.claims = await _generate_hypotheses(data, deps.llm)
    data.factcheck_md, data.factcheck_sources = await _factcheck(data.claims, deps)
    data.ideas = await _final_ideas(data, deps.llm, deps.settings.idea_count)
    return assemble_recon(data)


def _dedup(items: list[str]) -> list[str]:
    seen: list[str] = []
    for it in items:
        if it and it not in seen:
            seen.append(it)
    return seen


def assemble_recon(data: ReconData) -> FinalReport:
    video = data.video_md or "_Видео по теме не найдено._"
    meanings = data.meanings or "_Смыслы не выделены._"
    factcheck = data.factcheck_md or "_Проверка фактов недоступна._"
    if data.ideas:
        ideas_md = "\n".join(
            f"{i}. **{idea.title}** — {idea.rationale}"
            + (f"\n   Источники: {', '.join(idea.sources)}" if idea.sources else "")
            for i, idea in enumerate(data.ideas, 1)
        )
    else:
        ideas_md = "_Идеи не сгенерированы._"
    body_md = (
        f"# Разведка темы: {data.query}\n\n"
        f"## 🎬 Аналитика видео\n{video}\n\n"
        f"## 🧠 Смыслы и паттерны\n{meanings}\n\n"
        f"## ✅ Проверка фактов\n{factcheck}\n\n"
        f"## 💡 Идеи\n{ideas_md}\n"
    )
    if data.ideas:
        summary = f"{len(data.ideas)} идей по теме «{data.query}»: " + "; ".join(
            idea.title for idea in data.ideas
        )
    else:
        summary = (data.meanings or f"Разведка темы «{data.query}»")[:400]
    sources = _dedup(list(data.video_sources) + list(data.factcheck_sources))
    return FinalReport(summary=summary[:400], body_md=body_md, sources=sources)
