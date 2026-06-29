class AdapterRegistry:
    def __init__(self, adapters: list) -> None:
        self._by_name = {a.name: a for a in adapters}

    def resolve(self, platform: str | None) -> list:
        if platform is None:
            return list(self._by_name.values())
        adapter = self._by_name.get(platform)
        return [adapter] if adapter is not None else []

    def names(self) -> list[str]:
        return list(self._by_name)
