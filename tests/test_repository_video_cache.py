import pytest
from storage.repository import Repository


@pytest.mark.asyncio
async def test_json_cache_roundtrip_and_ttl(tmp_path):
    repo = Repository(str(tmp_path / "db.sqlite3"))
    await repo.init()
    assert await repo.cache_get_json("video:youtube:a", ttl=100, now=1000.0) is None
    await repo.cache_put_json("video:youtube:a", {"x": 1}, now=1000.0)
    assert await repo.cache_get_json("video:youtube:a", ttl=100, now=1050.0) == {"x": 1}
    # просрочка
    assert await repo.cache_get_json("video:youtube:a", ttl=100, now=2000.0) is None
