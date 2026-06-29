from config.settings import Settings
from orchestrator.classifier import classify, looks_like_idea_intent


def _s():
    return Settings("k", "u", "p", "f", "t", "mo", "ma", 4, 100, 5, 4, 120, 30, 2, 180, 2)


def test_idea_intent_detection():
    assert looks_like_idea_intent("придумай идеи для роликов") is True
    assert looks_like_idea_intent("сделай контент-план") is True
    assert looks_like_idea_intent("сколько стоит айфон") is False


def test_l3_requires_video_and_idea_intent():
    # видео + идеи → L3
    assert classify("разбери тренды в тиктоке и придумай идеи для роликов", _s()) == "L3"


def test_video_without_idea_is_not_l3():
    # видео без идей → не L3 (длинный запрос → L2 по длине, или L1)
    assert classify("что в тренде на тикток", _s()) in ("L1", "L2")


def test_idea_without_video_is_not_l3():
    assert classify("придумай мне идеи для бизнеса", _s()) in ("L1", "L2")


def test_plain_fact_is_l1():
    assert classify("столица Франции", _s()) == "L1"
