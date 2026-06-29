import pytest
from core.models import ToolResult
from tools.registry import ToolRegistry

class FakeTool:
    name = "echo"
    description = "Echo back"
    parameters = {"type": "object", "properties": {"q": {"type": "string"}}, "required": ["q"]}
    async def run(self, **kwargs):
        return ToolResult(source="echo", content=kwargs["q"])

def test_schemas_in_openai_format():
    reg = ToolRegistry([FakeTool()])
    schema = reg.schemas()[0]
    assert schema["type"] == "function"
    assert schema["function"]["name"] == "echo"
    assert schema["function"]["parameters"]["required"] == ["q"]

@pytest.mark.asyncio
async def test_get_and_run():
    reg = ToolRegistry([FakeTool()])
    res = await reg.get("echo").run(q="hello")
    assert res.content == "hello"
