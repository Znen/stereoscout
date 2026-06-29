from core.models import Idea, ReconData, ResearchRequest


def test_idea_defaults():
    i = Idea(title="Сделать челлендж")
    assert i.rationale == ""
    assert i.sources == []


def test_recon_data_defaults():
    d = ReconData(query="тренды для рилс")
    assert d.video_md == ""
    assert d.hypotheses == []
    assert d.claims == []
    assert d.ideas == []


def test_research_request_accepts_l3():
    r = ResearchRequest(user_id=1, chat_id=1, query="q", level="L3")
    assert r.level == "L3"
