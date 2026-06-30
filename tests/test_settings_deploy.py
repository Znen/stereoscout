from config.settings import load_settings


def test_deploy_settings_loaded(tmp_path, monkeypatch):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        "model_orchestrator: mo\nmodel_assembler: ma\n"
        "max_tools_per_request: 4\ncache_ttl: 100\nrate_limit_per_min: 5\n"
        "max_concurrency: 4\nrequest_timeout: 120\ntool_timeout: 30\ntool_retries: 2\n"
        "thresholds:\n  long_query_chars: 180\n  multi_question_marks: 2\n"
        "max_media_bytes: 1234\n"
        "video:\n  apify_poll_interval: 9\n  apify_use_async: false\n",
        encoding="utf-8",
    )
    env = tmp_path / ".env"
    env.write_text(
        "OPENROUTER_API_KEY=k\nPERPLEXITY_API_KEY=p\nFIRECRAWL_API_KEY=f\n"
        "TELEGRAM_BOT_TOKEN=t\nDB_PATH=data/scout.sqlite3\n",
        encoding="utf-8",
    )
    s = load_settings(str(cfg), str(env))
    assert s.max_media_bytes == 1234
    assert s.apify_poll_interval == 9
    assert s.apify_use_async is False
    assert s.db_path == "data/scout.sqlite3"


def test_deploy_settings_defaults(tmp_path, monkeypatch):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        "model_orchestrator: mo\nmodel_assembler: ma\n"
        "max_tools_per_request: 4\ncache_ttl: 100\nrate_limit_per_min: 5\n"
        "max_concurrency: 4\nrequest_timeout: 120\ntool_timeout: 30\ntool_retries: 2\n"
        "thresholds:\n  long_query_chars: 180\n  multi_question_marks: 2\n",
        encoding="utf-8",
    )
    env = tmp_path / ".env"
    env.write_text(
        "OPENROUTER_API_KEY=k\nPERPLEXITY_API_KEY=p\nFIRECRAWL_API_KEY=f\n"
        "TELEGRAM_BOT_TOKEN=t\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("DB_PATH", raising=False)
    s = load_settings(str(cfg), str(env))
    assert s.max_media_bytes == 52428800
    assert s.apify_use_async is True
    assert s.db_path == "scout.sqlite3"
