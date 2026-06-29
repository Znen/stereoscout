from tools.base import Tool


class ToolRegistry:
    def __init__(self, tools: list[Tool]) -> None:
        self._by_name = {t.name: t for t in tools}

    def get(self, name: str) -> Tool:
        return self._by_name[name]

    def names(self) -> list[str]:
        return list(self._by_name)

    def schemas(self) -> list[dict]:
        return [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.parameters,
                },
            }
            for t in self._by_name.values()
        ]
