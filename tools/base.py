from typing import Protocol, runtime_checkable

from core.models import ToolResult


@runtime_checkable
class Tool(Protocol):
    name: str
    description: str
    parameters: dict

    async def run(self, **kwargs) -> ToolResult: ...
