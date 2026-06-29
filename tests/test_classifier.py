from config.settings import Settings
from orchestrator.classifier import classify

def _s():
    return Settings("k","u","p","f","t","mo","ma",4,100,5,4,120,30,2,180,2)

def test_short_factual_is_l1():
    assert classify("Кто президент Франции?", _s()) == "L1"

def test_long_query_is_l2():
    assert classify("x" * 200, _s()) == "L2"

def test_multiple_questions_is_l2():
    assert classify("Что такое A? А что насчёт B? И C?", _s()) == "L2"
