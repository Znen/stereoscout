import httpx
import pytest
import respx
from tools.video.apify_client import ApifyClient


@pytest.mark.asyncio
@respx.mock
async def test_run_actor_returns_items():
    route = respx.post(
        "https://api.apify.com/v2/acts/yt~act/run-sync-get-dataset-items"
    ).mock(return_value=httpx.Response(200, json=[{"id": "1"}, {"id": "2"}]))
    client = ApifyClient("tok", timeout=10)
    items = await client.run_actor("yt~act", {"q": "x"})
    assert items == [{"id": "1"}, {"id": "2"}]
    assert route.called


@pytest.mark.asyncio
@respx.mock
async def test_run_actor_non_list_becomes_empty():
    respx.post(
        "https://api.apify.com/v2/acts/a/run-sync-get-dataset-items"
    ).mock(return_value=httpx.Response(200, json={"error": "x"}))
    client = ApifyClient("tok")
    assert await client.run_actor("a", {}) == []
