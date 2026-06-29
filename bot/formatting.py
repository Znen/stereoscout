"""Конвертация markdown LLM-отчёта в Telegram-совместимый HTML.

Telegram не понимает GitHub-markdown (`#`-заголовки, `**`, списки) — без parse_mode
маркеры рендерятся буквально. Конвертируем в поддерживаемое подмножество HTML
(<b>, <i>, <a>, <code>); при сбое HTML-парсинга на стороне Telegram хендлер
откатывается на md_to_plain.
"""
import re


def _inline(text: str) -> str:
    # Экранируем спецсимволы HTML ДО вставки собственных тегов.
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", r'<a href="\2">\1</a>', text)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<i>\1</i>", text)
    return text


def md_to_telegram_html(md: str) -> str:
    out: list[str] = []
    for line in md.split("\n"):
        h = re.match(r"\s*#{1,6}\s+(.*)$", line)
        if h:
            out.append("<b>" + _inline(h.group(1).strip()) + "</b>")
            continue
        b = re.match(r"^(\s*)[-+*]\s+(.*)$", line)
        if b:
            out.append(b.group(1) + "• " + _inline(b.group(2)))
            continue
        out.append(_inline(line))
    return "\n".join(out)


def md_to_plain(md: str) -> str:
    """Безопасный текстовый откат: убирает markdown-маркеры, не оставляя тегов."""
    text = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", r"\1 (\2)", md)
    out: list[str] = []
    for line in text.split("\n"):
        line = re.sub(r"^\s*#{1,6}\s*", "", line)
        line = re.sub(r"^(\s*)[-+*]\s+", r"\1• ", line)
        line = line.replace("**", "").replace("`", "")
        line = re.sub(r"(?<!\*)\*(?!\*)", "", line)
        out.append(line)
    return "\n".join(out)
