import json
import pytest
from core.models import ReconData, Idea
from orchestrator import recon


class FinalLLM:
    def __init__(self, payload):
        self._payload = payload
    async def complete(self, role, messages, tools=None):
        assert role == "final_ideas"
        return {"content": self._payload, "tool_calls": None}


@pytest.mark.asyncio
async def test_final_ideas_parsed_and_capped():
    ideas = [{"title": f"идея{i}", "rationale": "r", "sources": ["http://a"]} for i in range(7)]
    payload = json.dumps({"ideas": ideas})
    data = ReconData(query="q", meanings="m", factcheck_md="fc")
    out = await recon._final_ideas(data, FinalLLM(payload), count=5)
    assert len(out) == 5  # срез до count
    assert isinstance(out[0], Idea)
    assert out[0].title == "идея0"
    assert out[0].sources == ["http://a"]


@pytest.mark.asyncio
async def test_final_ideas_bad_json_degrades():
    data = ReconData(query="q")
    assert await recon._final_ideas(data, FinalLLM("сломано"), count=5) == []


class BoomFinalLLM:
    async def complete(self, role, messages, tools=None):
        raise RuntimeError("llm down")


@pytest.mark.asyncio
async def test_final_ideas_degrades_on_llm_error():
    data = ReconData(query="q")
    assert await recon._final_ideas(data, BoomFinalLLM(), count=5) == []
