import httpx

_BASE = "https://api.apify.com/v2"


class ApifyClient:
    def __init__(self, token: str, timeout: int = 290) -> None:
        self._token = token
        self._timeout = timeout

    async def run_actor(self, actor_id: str, run_input: dict) -> list[dict]:
        url = f"{_BASE}/acts/{actor_id}/run-sync-get-dataset-items"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(url, params={"token": self._token}, json=run_input)
            resp.raise_for_status()
            data = resp.json()
        return data if isinstance(data, list) else []
