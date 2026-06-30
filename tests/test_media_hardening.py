import os
import httpx
import pytest
import respx
from tools.video import media


@pytest.mark.asyncio
async def test_rejects_non_http_scheme():
    with pytest.raises(ValueError):
        await media.download_media("ftp://example.com/v.mp4")


@pytest.mark.asyncio
async def test_rejects_localhost():
    with pytest.raises(ValueError):
        await media.download_media("http://localhost/v.mp4")


@pytest.mark.asyncio
async def test_rejects_private_ip():
    with pytest.raises(ValueError):
        await media.download_media("http://127.0.0.1/v.mp4")
    with pytest.raises(ValueError):
        await media.download_media("http://10.0.0.5/v.mp4")


@pytest.mark.asyncio
@respx.mock
async def test_oversize_aborts_and_cleans(monkeypatch):
    import tempfile as _tf
    captured = {}
    real = _tf.mkstemp
    def fake_mkstemp(*a, **k):
        fd, path = real(*a, **k)
        captured["path"] = path
        return fd, path
    monkeypatch.setattr(_tf, "mkstemp", fake_mkstemp)
    respx.get("http://example.com/big.mp4").mock(
        return_value=httpx.Response(200, content=b"X" * 1000)
    )
    with pytest.raises(ValueError):
        await media.download_media("http://example.com/big.mp4", max_bytes=100)
    assert not os.path.exists(captured["path"])


@pytest.mark.asyncio
@respx.mock
async def test_redirect_to_private_ip_is_blocked():
    respx.get("http://example.com/r.mp4").mock(
        return_value=httpx.Response(302, headers={"Location": "http://169.254.169.254/x"})
    )
    with pytest.raises(ValueError):
        await media.download_media("http://example.com/r.mp4", max_bytes=1000)


@pytest.mark.asyncio
@respx.mock
async def test_public_url_within_cap_succeeds():
    respx.get("http://example.com/ok.mp4").mock(
        return_value=httpx.Response(200, content=b"DATA")
    )
    path = await media.download_media("http://example.com/ok.mp4", max_bytes=1000)
    try:
        with open(path, "rb") as f:
            assert f.read() == b"DATA"
    finally:
        os.remove(path)
