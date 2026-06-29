import asyncio
from dataclasses import dataclass

from assembler.assembler import assemble
from config.settings import Settings
from core.models import FinalReport, ResearchRequest
from orchestrator.classifier import looks_like_video_intent
from orchestrator.loop import run_orchestration
from orchestrator.recon import run_recon_chain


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

    if req.level == "L3":
        async def _recon() -> FinalReport:
            report = await run_recon_chain(req.query, deps)
            await deps.repo.save(req, report)
            return report
        return await asyncio.wait_for(_recon(), timeout=deps.settings.recon_request_timeout)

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
