# tests/test_apify_async.py
import httpx
import pytest
import respx
from tools.video.apify_client import ApifyClient


async def _no_sleep(_):
    return None


@pytest.mark.asyncio
@respx.mock
async def test_run_async_polls_until_success():
    respx.post("https://api.apify.com/v2/acts/o~a/runs").mock(
        return_value=httpx.Response(201, json={"data": {"id": "RUN1", "defaultDatasetId": "DS1"}})
    )
    status_route = respx.get("https://api.apify.com/v2/actor-runs/RUN1")
    status_route.side_effect = [
        httpx.Response(200, json={"data": {"status": "RUNNING"}}),
        httpx.Response(200, json={"data": {"status": "SUCCEEDED"}}),
    ]
    respx.get("https://api.apify.com/v2/datasets/DS1/items").mock(
        return_value=httpx.Response(200, json=[{"id": "1"}, {"id": "2"}])
    )
    client = ApifyClient("tok", timeout=100, poll_interval=1)
    items = await client._run_async("o~a", {"q": "x"}, sleep=_no_sleep)
    assert items == [{"id": "1"}, {"id": "2"}]


@pytest.mark.asyncio
@respx.mock
async def test_run_async_failed_status_returns_empty():
    respx.post("https://api.apify.com/v2/acts/o~a/runs").mock(
        return_value=httpx.Response(201, json={"data": {"id": "R", "defaultDatasetId": "D"}})
    )
    respx.get("https://api.apify.com/v2/actor-runs/R").mock(
        return_value=httpx.Response(200, json={"data": {"status": "FAILED"}})
    )
    client = ApifyClient("tok", timeout=100, poll_interval=1)
    assert await client._run_async("o~a", {}, sleep=_no_sleep) == []


@pytest.mark.asyncio
@respx.mock
async def test_run_async_timeout_returns_empty():
    respx.post("https://api.apify.com/v2/acts/o~a/runs").mock(
        return_value=httpx.Response(201, json={"data": {"id": "R", "defaultDatasetId": "D"}})
    )
    respx.get("https://api.apify.com/v2/actor-runs/R").mock(
        return_value=httpx.Response(200, json={"data": {"status": "RUNNING"}})
    )
    # async_budget=2, poll_interval=1 → не более 2 опросов, затем []
    client = ApifyClient("tok", timeout=2, poll_interval=1, async_budget=2)
    assert await client._run_async("o~a", {}, sleep=_no_sleep) == []


@pytest.mark.asyncio
@respx.mock
async def test_async_budget_independent_of_httpx_timeout():
    # httpx timeout small (per-request), but async_budget large → many polls allowed
    respx.post("https://api.apify.com/v2/acts/o~a/runs").mock(
        return_value=httpx.Response(201, json={"data": {"id": "R", "defaultDatasetId": "D"}})
    )
    status_route = respx.get("https://api.apify.com/v2/actor-runs/R")
    status_route.side_effect = [
        httpx.Response(200, json={"data": {"status": "RUNNING"}}),
        httpx.Response(200, json={"data": {"status": "RUNNING"}}),
        httpx.Response(200, json={"data": {"status": "RUNNING"}}),
        httpx.Response(200, json={"data": {"status": "RUNNING"}}),
        httpx.Response(200, json={"data": {"status": "SUCCEEDED"}}),
    ]
    respx.get("https://api.apify.com/v2/datasets/D/items").mock(
        return_value=httpx.Response(200, json=[{"ok": 1}])
    )
    client = ApifyClient("tok", timeout=2, poll_interval=1, async_budget=600)
    items = await client._run_async("o~a", {}, sleep=_no_sleep)
    assert items == [{"ok": 1}]


@pytest.mark.asyncio
@respx.mock
async def test_run_actor_dispatches_to_async_when_flag_set():
    respx.post("https://api.apify.com/v2/acts/o~a/runs").mock(
        return_value=httpx.Response(201, json={"data": {"id": "R", "defaultDatasetId": "D"}})
    )
    respx.get("https://api.apify.com/v2/actor-runs/R").mock(
        return_value=httpx.Response(200, json={"data": {"status": "SUCCEEDED"}})
    )
    respx.get("https://api.apify.com/v2/datasets/D/items").mock(
        return_value=httpx.Response(200, json=[{"ok": 1}])
    )
    client = ApifyClient("tok", timeout=100, poll_interval=1, use_async=True)
    # run_actor должен уйти в async-ветку; sleep тут реальный, но статус сразу SUCCEEDED → без ожидания
    items = await client.run_actor("o~a", {})
    assert items == [{"ok": 1}]
