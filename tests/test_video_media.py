import os
import httpx
import pytest
import respx
from tools.video import media


@pytest.mark.asyncio
@respx.mock
async def test_download_media_writes_file():
    respx.get("http://cdn/v.mp4").mock(
        return_value=httpx.Response(200, content=b"BINARYDATA")
    )
    path = await media.download_media("http://cdn/v.mp4", timeout=5)
    try:
        assert os.path.exists(path)
        with open(path, "rb") as f:
            assert f.read() == b"BINARYDATA"
    finally:
        os.remove(path)


@pytest.mark.asyncio
@respx.mock
async def test_download_media_cleans_temp_on_error(monkeypatch):
    import tempfile as _tempfile
    captured = {}
    real_mkstemp = _tempfile.mkstemp
    def fake_mkstemp(*a, **k):
        fd, path = real_mkstemp(*a, **k)
        captured["path"] = path
        return fd, path
    monkeypatch.setattr(_tempfile, "mkstemp", fake_mkstemp)
    respx.get("http://cdn/bad.mp4").mock(return_value=httpx.Response(500))
    with pytest.raises(httpx.HTTPStatusError):
        await media.download_media("http://cdn/bad.mp4", timeout=5)
    assert not os.path.exists(captured["path"])
