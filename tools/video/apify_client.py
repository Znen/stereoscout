import asyncio

import httpx

_BASE = "https://api.apify.com/v2"
_TERMINAL = {"SUCCEEDED", "FAILED", "ABORTED", "TIMED-OUT", "TIMING-OUT"}


class ApifyClient:
    def __init__(self, token: str, timeout: int = 290, poll_interval: int = 5, use_async: bool = False, async_budget: int = 600) -> None:
        self._token = token
        self._timeout = timeout
        self._poll_interval = poll_interval
        self._use_async = use_async
        self._async_budget = async_budget

    async def run_actor(self, actor_id: str, run_input: dict) -> list[dict]:
        if self._use_async:
            return await self._run_async(actor_id, run_input)
        return await self._run_sync(actor_id, run_input)

    async def _run_sync(self, actor_id: str, run_input: dict) -> list[dict]:
        url = f"{_BASE}/acts/{actor_id}/run-sync-get-dataset-items"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(url, params={"token": self._token}, json=run_input)
            resp.raise_for_status()
            data = resp.json()
        return data if isinstance(data, list) else []

    async def _run_async(self, actor_id: str, run_input: dict, sleep=None) -> list[dict]:
        sleep = sleep or asyncio.sleep
        params = {"token": self._token}
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            start = await client.post(f"{_BASE}/acts/{actor_id}/runs", params=params, json=run_input)
            start.raise_for_status()
            data = start.json().get("data", {})
            run_id = data.get("id")
            dataset_id = data.get("defaultDatasetId")
            if not run_id or not dataset_id:
                return []
            max_polls = max(1, self._async_budget // max(1, self._poll_interval))
            status = None
            for _ in range(max_polls):
                r = await client.get(f"{_BASE}/actor-runs/{run_id}", params=params)
                r.raise_for_status()
                status = (r.json().get("data") or {}).get("status")
                if status in _TERMINAL:
                    break
                await sleep(self._poll_interval)
            if status != "SUCCEEDED":
                return []
            items = await client.get(f"{_BASE}/datasets/{dataset_id}/items", params=params)
            items.raise_for_status()
            body = items.json()
        return body if isinstance(body, list) else []
