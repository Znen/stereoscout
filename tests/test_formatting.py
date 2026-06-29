from bot.formatting import md_to_telegram_html, md_to_plain


def test_headers_become_bold():
    assert md_to_telegram_html("## Заголовок") == "<b>Заголовок</b>"


def test_bold_and_italic():
    assert md_to_telegram_html("**жирный** и *курсив*") == "<b>жирный</b> и <i>курсив</i>"


def test_links():
    assert md_to_telegram_html("[текст](http://a)") == '<a href="http://a">текст</a>'


def test_list_bullets():
    assert md_to_telegram_html("- один\n- два") == "• один\n• два"


def test_escapes_html_special_chars():
    assert md_to_telegram_html("a < b & c > d") == "a &lt; b &amp; c &gt; d"


def test_inline_code():
    assert md_to_telegram_html("`x = 1`") == "<code>x = 1</code>"


def test_plain_fallback_strips_markers():
    assert md_to_plain("## H\n**b**") == "H\nb"
