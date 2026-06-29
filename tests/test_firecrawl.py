import httpx, pytest, respx
from config.settings import Settings
from tools.firecrawl import FirecrawlTool

def _s():
    return Settings("k","http://x/v1","px","fc","tg","mo","ma",4,100,5,4,120,30,2,180,2)

@pytest.mark.asyncio
@respx.mock
async def test_firecrawl_returns_markdown():
    respx.post("https://api.firecrawl.dev/v1/scrape").mock(
        return_value=httpx.Response(200, json={"data": {"markdown": "# Page", "metadata": {"sourceURL": "http://p"}}})
    )
    tool = FirecrawlTool(_s())
    res = await tool.run(url="http://p")
    assert res.source == "firecrawl"
    assert res.content == "# Page"
    assert res.meta["url"] == "http://p"
