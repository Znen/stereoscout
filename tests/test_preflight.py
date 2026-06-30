from config.settings import Settings
from bot.preflight import check_environment


def _s(apify_token=""):
    return Settings("k", "u", "p", "f", "t", "mo", "ma", 4, 100, 5, 4, 120, 30, 2, 180, 2,
                    apify_token=apify_token)


def test_warns_when_ffmpeg_missing():
    warns = check_environment(_s(apify_token="x"), which=lambda name: None)
    assert any("ffmpeg" in w.lower() for w in warns)


def test_warns_when_apify_token_empty():
    warns = check_environment(_s(apify_token=""), which=lambda name: "/usr/bin/ffmpeg")
    assert any("apify" in w.lower() for w in warns)


def test_no_warnings_when_all_present():
    warns = check_environment(_s(apify_token="x"), which=lambda name: "/usr/bin/ffmpeg")
    assert warns == []
