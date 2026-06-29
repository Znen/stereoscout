import os
import tempfile

import httpx


async def download_media(url: str, timeout: int = 60) -> str:
    fd, path = tempfile.mkstemp(suffix=".mp4")
    os.close(fd)
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            async with client.stream("GET", url) as resp:
                resp.raise_for_status()
                with open(path, "wb") as out:
                    async for chunk in resp.aiter_bytes():
                        out.write(chunk)
    except BaseException:
        try:
            os.remove(path)
        except OSError:
            pass
        raise
    return path
