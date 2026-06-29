from config.settings import Settings
from llm.client import LLMClient


def _s():
    return Settings("k", "u", "p", "f", "t", "mo", "ma", 4, 100, 5, 4, 120, 30, 2, 180, 2,
                    model_vision="mv", model_processor="mp")


def test_model_for_video_roles():
    c = LLMClient(_s())
    assert c._model_for("vision") == "mv"
    assert c._model_for("processor") == "mp"
    assert c._model_for("orchestrator") == "mo"
