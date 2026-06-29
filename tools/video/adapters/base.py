from typing import Protocol, runtime_checkable

from core.models import VideoItem


@runtime_checkable
class PlatformAdapter(Protocol):
    name: str
    provides_captions: bool

    async def search(self, query: str, filters: dict) -> list[VideoItem]: ...


def to_float(v) -> float | None:
    """Безопасное приведение значения поля актора к float (общее для адаптеров)."""
    try:
        return float(v)
    except (TypeError, ValueError):
        return None
