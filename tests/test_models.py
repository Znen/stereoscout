from core.models import ToolResult, ResearchRequest, FinalReport

def test_toolresult_defaults():
    r = ToolResult(source="perplexity", content="text")
    assert r.citations == [] and r.meta == {}

def test_research_request_level_validation():
    req = ResearchRequest(user_id=1, chat_id=2, query="q", level="L1")
    assert req.level == "L1"

def test_finalreport_roundtrip():
    rep = FinalReport(summary="s", body_md="# b", sources=["http://x"])
    assert FinalReport.model_validate_json(rep.model_dump_json()) == rep
