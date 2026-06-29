import pytest
from core.models import ResearchRequest, FinalReport
from storage.repository import Repository, normalize_query, query_hash

pytestmark = pytest.mark.asyncio

def test_normalize_and_hash_are_stable():
    assert normalize_query("  Hello   World ") == "hello world"
    assert query_hash("Hello World") == query_hash(" hello   world ")

async def test_save_then_get_cached_within_ttl(tmp_path):
    repo = Repository(str(tmp_path / "t.sqlite3"))
    await repo.init()
    req = ResearchRequest(user_id=1, chat_id=1, query="What is X?", level="L1")
    rep = FinalReport(summary="s", body_md="# b", sources=["u"])
    await repo.save(req, rep, now=1000.0)
    got = await repo.get_cached("what is x?", ttl=100, now=1050.0)
    assert got == rep

async def test_cache_expires_after_ttl(tmp_path):
    repo = Repository(str(tmp_path / "t.sqlite3"))
    await repo.init()
    req = ResearchRequest(user_id=1, chat_id=1, query="q", level="L1")
    await repo.save(req, FinalReport(summary="s", body_md="b"), now=1000.0)
    assert await repo.get_cached("q", ttl=100, now=2000.0) is None
