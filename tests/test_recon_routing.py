import pytest
from config.settings import Settings
from core.models import ResearchRequest, FinalReport
from bot.pipeline import Deps, handle_query
import bot.pipeline as pipeline


class FakeRepo:
    async def get_cached(self, query, ttl, now=None):
        return None
    async def save(self, req, report, now=None):
        return None


def _s():
    return Settings("k", "u", "p", "f", "t", "mo", "ma", 4, 100, 5, 4, 120, 30, 2, 180, 2,
                    recon_request_timeout=5)


@pytest.mark.asyncio
async def test_l3_routes_to_recon_chain(monkeypatch):
    called = {}
    async def fake_recon(query, deps):
        called["recon"] = query
        return FinalReport(summary="s", body_md="b", sources=[])
    async def fake_orch(*a, **k):
        called["orch"] = True
        return []
    monkeypatch.setattr(pipeline, "run_recon_chain", fake_recon)
    monkeypatch.setattr(pipeline, "run_orchestration", fake_orch)
    deps = Deps(settings=_s(), llm=object(), registry=object(), repo=FakeRepo())
    req = ResearchRequest(user_id=1, chat_id=1, query="идеи для рилс", level="L3")
    report = await handle_query(req, deps)
    assert called.get("recon") == "идеи для рилс"
    assert "orch" not in called  # свободный оркестратор НЕ вызван
    assert isinstance(report, FinalReport)


@pytest.mark.asyncio
async def test_l1_still_routes_to_orchestration(monkeypatch):
    called = {}
    async def fake_recon(query, deps):
        called["recon"] = True
        return FinalReport(summary="s", body_md="b", sources=[])
    async def fake_orch(*a, **k):
        called["orch"] = True
        return []
    async def fake_assemble(query, results, llm):
        return FinalReport(summary="s", body_md="b", sources=[])
    monkeypatch.setattr(pipeline, "run_recon_chain", fake_recon)
    monkeypatch.setattr(pipeline, "run_orchestration", fake_orch)
    monkeypatch.setattr(pipeline, "assemble", fake_assemble)
    deps = Deps(settings=_s(), llm=object(), registry=object(), repo=FakeRepo())
    req = ResearchRequest(user_id=1, chat_id=1, query="факт", level="L1")
    await handle_query(req, deps)
    assert called.get("orch") is True
    assert "recon" not in called
