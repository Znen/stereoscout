import pytest
from storage.repository import Repository


@pytest.mark.asyncio
async def test_init_creates_parent_dir(tmp_path):
    db = tmp_path / "sub" / "nested" / "scout.sqlite3"
    repo = Repository(str(db))
    await repo.init()
    assert db.exists()
