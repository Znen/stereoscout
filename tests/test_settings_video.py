from config.settings import load_settings


def test_video_settings_loaded(tmp_path, monkeypatch):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        "model_orchestrator: mo\nmodel_assembler: ma\n"
        "model_vision: mv\nmodel_processor: mp\n"
        "max_tools_per_request: 4\ncache_ttl: 100\nrate_limit_per_min: 5\n"
        "max_concurrency: 4\nrequest_timeout: 120\ntool_timeout: 30\ntool_retries: 2\n"
        "thresholds:\n  long_query_chars: 180\n  multi_question_marks: 2\n"
        "video:\n  whisper_model: small\n  whisper_concurrency: 1\n  vision_frames: 4\n"
        "  max_videos_per_request: 3\n  min_views: 1000\n  video_request_timeout: 600\n"
        "  apify_timeout: 290\n  youtube_actor_id: yt/act\n  tiktok_actor_id: tt/act\n",
        encoding="utf-8",
    )
    env = tmp_path / ".env"
    env.write_text(
        "OPENROUTER_API_KEY=k\nPERPLEXITY_API_KEY=p\nFIRECRAWL_API_KEY=f\n"
        "TELEGRAM_BOT_TOKEN=t\nAPIFY_TOKEN=apk\n",
        encoding="utf-8",
    )
    s = load_settings(str(cfg), str(env))
    assert s.apify_token == "apk"
    assert s.model_vision == "mv"
    assert s.model_processor == "mp"
    assert s.whisper_model == "small"
    assert s.vision_frames == 4
    assert s.max_videos_per_request == 3
    assert s.min_views == 1000
    assert s.video_request_timeout == 600
    assert s.youtube_actor_id == "yt/act"
    assert s.tiktok_actor_id == "tt/act"
