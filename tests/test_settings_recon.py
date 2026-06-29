from config.settings import load_settings


def _write(tmp_path, with_ideation: bool):
    cfg = tmp_path / "config.yaml"
    ideation_line = "model_ideation: mi\n" if with_ideation else ""
    cfg.write_text(
        "model_orchestrator: mo\nmodel_assembler: ma\n"
        "model_vision: mv\nmodel_processor: mp\n" + ideation_line +
        "max_tools_per_request: 4\ncache_ttl: 100\nrate_limit_per_min: 5\n"
        "max_concurrency: 4\nrequest_timeout: 120\ntool_timeout: 30\ntool_retries: 2\n"
        "thresholds:\n  long_query_chars: 180\n  multi_question_marks: 2\n"
        "recon:\n  idea_count: 7\n  request_timeout: 850\n",
        encoding="utf-8",
    )
    env = tmp_path / ".env"
    env.write_text(
        "OPENROUTER_API_KEY=k\nPERPLEXITY_API_KEY=p\nFIRECRAWL_API_KEY=f\n"
        "TELEGRAM_BOT_TOKEN=t\n",
        encoding="utf-8",
    )
    return str(cfg), str(env)


def test_recon_settings_loaded(tmp_path):
    cfg, env = _write(tmp_path, with_ideation=True)
    s = load_settings(cfg, env)
    assert s.model_ideation == "mi"
    assert s.idea_count == 7
    assert s.recon_request_timeout == 850


def test_model_ideation_defaults_to_assembler(tmp_path):
    cfg, env = _write(tmp_path, with_ideation=False)
    s = load_settings(cfg, env)
    assert s.model_ideation == "ma"  # пусто в конфиге → берём model_assembler
