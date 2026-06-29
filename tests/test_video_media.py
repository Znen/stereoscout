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
