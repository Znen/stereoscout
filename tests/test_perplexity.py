import httpx, pytest, respx
from config.settings import Settings
from tools.perplexity import PerplexityTool

def _s():
    return Settings("k","http://x/v1","px","fc","tg","mo","ma",4,100,5,4,120,30,2,180,2)

@pytest.mark.asyncio
@respx.mock
async def test_perplexity_returns_content_and_citations():
    respx.post("https://api.perplexity.ai/chat/completions").mock(
        return_value=httpx.Response(200, json={
            "choices": [{"message": {"content": "Answer text"}}],
            "citations": ["http://a", "http://b"],
        })
    )
    tool = PerplexityTool(_s())
    res = await tool.run(query="what is x")
    assert res.source == "perplexity"
    assert res.content == "Answer text"
    assert res.citations == ["http://a", "http://b"]
