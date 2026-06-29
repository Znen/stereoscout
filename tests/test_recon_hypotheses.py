import json
import pytest
from core.models import ReconData
from orchestrator import recon


class IdeateLLM:
    def __init__(self, payload):
        self._payload = payload
    async def complete(self, role, messages, tools=None):
        assert role == "ideate"
        return {"content": self._payload, "tool_calls": None}


@pytest.mark.asyncio
async def test_generate_hypotheses_parses_json():
    payload = json.dumps({"hypotheses": ["челлендж", "до/после"], "claims": ["X выросло на 30%"]})
    data = ReconData(query="q", meanings="смыслы")
    hyps, claims = await recon._generate_hypotheses(data, IdeateLLM(payload))
    assert hyps == ["челлендж", "до/после"]
    assert claims == ["X выросло на 30%"]


@pytest.mark.asyncio
async def test_generate_hypotheses_bad_json_degrades():
    data = ReconData(query="q")
    hyps, claims = await recon._generate_hypotheses(data, IdeateLLM("не json"))
    assert hyps == []
    assert claims == []
