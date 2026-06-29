import pytest
from tools.video import vision


class FakeLLM:
    def __init__(self):
        self.calls = []
    async def complete(self, role, messages, tools=None):
        self.calls.append((role, messages))
        return {"content": "видно человека и текст", "tool_calls": None}


@pytest.mark.asyncio
async def test_analyze_frames_empty_returns_blank_no_call():
    llm = FakeLLM()
    assert await vision.analyze_frames([], llm) == ""
    assert llm.calls == []


@pytest.mark.asyncio
async def test_analyze_frames_builds_image_message():
    llm = FakeLLM()
    out = await vision.analyze_frames([b"\x01\x02", b"\x03"], llm)
    assert out == "видно человека и текст"
    role, messages = llm.calls[0]
    assert role == "vision"
    user_content = messages[-1]["content"]
    image_blocks = [c for c in user_content if c.get("type") == "image_url"]
    assert len(image_blocks) == 2
    assert image_blocks[0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
