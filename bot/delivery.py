from core.models import FinalReport

TELEGRAM_LIMIT = 3500


def build_delivery(report: FinalReport) -> tuple[str, bytes | None]:
    if len(report.body_md) <= TELEGRAM_LIMIT:
        return report.body_md, None
    sources = "\n".join(f"• {s}" for s in report.sources)
    text = (
        f"{report.summary}\n\n"
        f"Источники:\n{sources}\n\n"
        f"📄 Полный отчёт — во вложении."
    )[:TELEGRAM_LIMIT]
    return text, report.body_md.encode("utf-8")
