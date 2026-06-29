# tests/test_llm_recon_roles.py
from config.settings import Settings
from llm.client import LLMClient


def _s():
    return Settings("k", "u", "p", "f", "t", "mo", "ma", 4, 100, 5, 4, 120, 30, 2, 180, 2,
                    model_ideation="mi")


def test_model_for_recon_roles():
    c = LLMClient(_s())
    assert c._model_for("meanings") == "mi"
    assert c._model_for("ideate") == "mi"
    assert c._model_for("final_ideas") == "mi"
    assert c._model_for("assembler") == "ma"  # прежние роли не сломаны
