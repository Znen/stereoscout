import asyncio
from dataclasses import dataclass

from assembler.assembler import assemble
from config.settings import Settings
from core.models import FinalReport, ResearchRequest
from orchestrator.classifier import looks_like_video_intent
from orchestrator.loop import run_orchestration


@dataclass
class Deps:
    settings: Settings
    llm: object
    registry: object
    repo: object
    transcriber: object = None


async def handle_query(req: ResearchRequest, deps: Deps) -> FinalReport:
    cached = await deps.repo.get_cached(req.query, deps.settings.cache_ttl)
    if cached is not None:
        return cached

    async def _work() -> FinalReport:
        results = await run_orchestration(
            req.query, req.level, deps.llm, deps.registry, deps.settings
        )
        report = await assemble(req.query, results, deps.llm)
        await deps.repo.save(req, report)
        return report

    timeout = (
        deps.settings.video_request_timeout
        if looks_like_video_intent(req.query)
        else deps.settings.request_timeout
    )
    return await asyncio.wait_for(_work(), timeout=timeout)
