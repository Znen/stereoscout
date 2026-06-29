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


def test_video_word_not_idea_intent():
    # "видео" содержит подстроку "иде", но это НЕ идея-интент
    assert looks_like_idea_intent("разбери видео про котов") is False


def test_video_query_without_idea_is_not_l3():
    # запрос со словом "видео" без идея-слов → не L3 (костыль подстроки устранён)
    assert classify("разбери видео про котов", _s()) in ("L1", "L2")


def test_l3_still_detected_with_real_idea_words():
    # позитив не сломан: видео-интент + реальные идея-слова → L3
    assert classify("разбери тренды в тиктоке и придумай идеи для роликов", _s()) == "L3"
