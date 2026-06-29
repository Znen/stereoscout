from core.models import ReconData, Idea, FinalReport
from orchestrator import recon


def test_assemble_recon_builds_report():
    data = ReconData(
        query="тренды",
        video_md="VIDEO ANALYTICS",
        video_sources=["http://y/a", "http://y/b"],
        meanings="смыслы темы",
        factcheck_md="проверено",
        factcheck_sources=["http://y/a", "http://src"],  # http://y/a дублируется
        ideas=[
            Idea(title="Челлендж", rationale="заходит молодёжи", sources=["http://src"]),
            Idea(title="До/после", rationale="наглядно"),
        ],
    )
    report = recon.assemble_recon(data)
    assert isinstance(report, FinalReport)
    # все блоки присутствуют
    assert "VIDEO ANALYTICS" in report.body_md
    assert "смыслы темы" in report.body_md
    assert "проверено" in report.body_md
    assert "Челлендж" in report.body_md and "До/после" in report.body_md
    # источники объединены и дедуплицированы с сохранением порядка
    assert report.sources == ["http://y/a", "http://y/b", "http://src"]
    assert report.summary


def test_assemble_recon_handles_empty_blocks():
    data = ReconData(query="q")
    report = recon.assemble_recon(data)
    assert isinstance(report, FinalReport)
    assert report.body_md  # не пустой, помечает пробелы
