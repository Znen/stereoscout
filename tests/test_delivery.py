from core.models import FinalReport
from bot.delivery import build_delivery, TELEGRAM_LIMIT


def test_short_report_inline():
    rep = FinalReport(summary="s", body_md="# Короткий отчёт", sources=["http://a"])
    text, file_bytes = build_delivery(rep)
    assert file_bytes is None
    assert "Короткий отчёт" in text


def test_long_report_goes_to_file():
    rep = FinalReport(summary="Резюме", body_md="x" * (TELEGRAM_LIMIT + 10), sources=["http://a"])
    text, file_bytes = build_delivery(rep)
    assert file_bytes is not None
    assert "Резюме" in text
    assert "http://a" in text
    assert len(text) <= TELEGRAM_LIMIT
