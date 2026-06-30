import ipaddress
import os
import tempfile
from urllib.parse import urlparse

import httpx


def _check_url_safe(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"небезопасная схема URL: {parsed.scheme!r}")
    host = parsed.hostname
    if not host:
        raise ValueError("URL без хоста")
    if host.lower() == "localhost":
        raise ValueError("отклонён localhost")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return  # хостнейм (не литеральный IP) — DNS-резолв вне охвата
    if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
        raise ValueError(f"отклонён приватный/служебный IP: {host}")


async def _validate_request(request: "httpx.Request") -> None:
    _check_url_safe(str(request.url))


async def download_media(url: str, timeout: int = 60, max_bytes: int | None = None) -> str:
    _check_url_safe(url)
    fd, path = tempfile.mkstemp(suffix=".mp4")
    os.close(fd)
    try:
        async with httpx.AsyncClient(
            timeout=timeout, follow_redirects=True, event_hooks={"request": [_validate_request]}
        ) as client:
            async with client.stream("GET", url) as resp:
                resp.raise_for_status()
                written = 0
                with open(path, "wb") as out:
                    async for chunk in resp.aiter_bytes():
                        written += len(chunk)
                        if max_bytes is not None and written > max_bytes:
                            raise ValueError(f"превышен лимит размера {max_bytes} байт")
                        out.write(chunk)
    except BaseException:
        try:
            os.remove(path)
        except OSError:
            pass
        raise
    return path
