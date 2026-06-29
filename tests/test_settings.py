import os
from config.settings import load_settings

def test_load_settings_reads_env_and_yaml(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-key")
    monkeypatch.setenv("PERPLEXITY_API_KEY", "px-key")
    monkeypatch.setenv("FIRECRAWL_API_KEY", "fc-key")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "tg-token")
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        "model_orchestrator: m1\nmodel_assembler: m2\n"
        "max_tools_per_request: 4\ncache_ttl: 100\n"
        "rate_limit_per_min: 5\nmax_concurrency: 4\n"
        "request_timeout: 120\ntool_timeout: 30\ntool_retries: 2\n"
        "thresholds:\n  long_query_chars: 180\n  multi_question_marks: 2\n",
        encoding="utf-8",
    )
    s = load_settings(config_path=str(cfg), env_path=str(tmp_path / "missing.env"))
    assert s.openrouter_api_key == "or-key"
    assert s.model_assembler == "m2"
    assert s.cache_ttl == 100
    assert s.openrouter_base_url == "https://openrouter.ai/api/v1"  # дефолт
    assert s.long_query_chars == 180
