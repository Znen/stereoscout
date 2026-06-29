from dataclasses import dataclass

from assembler.assembler import assemble
from config.settings import Settings
from core.models import FinalReport, ResearchRequest
from orchestrator.loop import run_orchestration


@dataclass
class Deps:
    settings: Settings
    llm: object
    registry: object
    repo: object


async def handle_query(req: ResearchRequest, deps: Deps) -> FinalReport:
    cached = await deps.repo.get_cached(req.query, deps.settings.cache_ttl)
    if cached is not None:
        return cached
    results = await run_orchestration(
        req.query, req.level, deps.llm, deps.registry, deps.settings
    )
    report = await assemble(req.query, results, deps.llm)
    await deps.repo.save(req, report)
    return report
