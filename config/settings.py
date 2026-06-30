import os
from dataclasses import dataclass
from pathlib import Path

import yaml
from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    openrouter_api_key: str
    openrouter_base_url: str
    perplexity_api_key: str
    firecrawl_api_key: str
    telegram_bot_token: str
    model_orchestrator: str
    model_assembler: str
    max_tools_per_request: int
    cache_ttl: int
    rate_limit_per_min: int
    max_concurrency: int
    request_timeout: int
    tool_timeout: int
    tool_retries: int
    long_query_chars: int
    multi_question_marks: int
    apify_token: str = ""
    youtube_actor_id: str = "streamers/youtube-scraper"
    tiktok_actor_id: str = "clockworks/tiktok-scraper"
    model_vision: str = ""
    model_processor: str = ""
    whisper_model: str = "base"
    whisper_concurrency: int = 1
    vision_frames: int = 4
    max_videos_per_request: int = 3
    min_views: int = 0
    video_request_timeout: int = 600
    apify_timeout: int = 290
    model_ideation: str = ""
    idea_count: int = 5
    recon_request_timeout: int = 900
    llm_timeout: int = 45
    llm_max_retries: int = 1
    max_media_bytes: int = 52428800
    apify_poll_interval: int = 5
    apify_use_async: bool = True
    db_path: str = "scout.sqlite3"


def load_settings(config_path: str = "config/config.yaml", env_path: str = ".env") -> Settings:
    load_dotenv(env_path)
    cfg = yaml.safe_load(Path(config_path).read_text(encoding="utf-8"))
    return Settings(
        openrouter_api_key=os.environ["OPENROUTER_API_KEY"],
        openrouter_base_url=os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
        perplexity_api_key=os.environ["PERPLEXITY_API_KEY"],
        firecrawl_api_key=os.environ["FIRECRAWL_API_KEY"],
        telegram_bot_token=os.environ["TELEGRAM_BOT_TOKEN"],
        model_orchestrator=cfg["model_orchestrator"],
        model_assembler=cfg["model_assembler"],
        max_tools_per_request=int(cfg["max_tools_per_request"]),
        cache_ttl=int(cfg["cache_ttl"]),
        rate_limit_per_min=int(cfg["rate_limit_per_min"]),
        max_concurrency=int(cfg["max_concurrency"]),
        request_timeout=int(cfg["request_timeout"]),
        tool_timeout=int(cfg["tool_timeout"]),
        tool_retries=int(cfg["tool_retries"]),
        long_query_chars=int(cfg["thresholds"]["long_query_chars"]),
        multi_question_marks=int(cfg["thresholds"]["multi_question_marks"]),
        apify_token=os.getenv("APIFY_TOKEN", ""),
        youtube_actor_id=cfg.get("video", {}).get("youtube_actor_id", "streamers/youtube-scraper"),
        tiktok_actor_id=cfg.get("video", {}).get("tiktok_actor_id", "clockworks/tiktok-scraper"),
        model_vision=cfg.get("model_vision", ""),
        model_processor=cfg.get("model_processor", ""),
        whisper_model=cfg.get("video", {}).get("whisper_model", "base"),
        whisper_concurrency=int(cfg.get("video", {}).get("whisper_concurrency", 1)),
        vision_frames=int(cfg.get("video", {}).get("vision_frames", 4)),
        max_videos_per_request=int(cfg.get("video", {}).get("max_videos_per_request", 3)),
        min_views=int(cfg.get("video", {}).get("min_views", 0)),
        video_request_timeout=int(cfg.get("video", {}).get("video_request_timeout", 600)),
        apify_timeout=int(cfg.get("video", {}).get("apify_timeout", 290)),
        model_ideation=(cfg.get("model_ideation") or cfg.get("model_assembler", "")),
        idea_count=int(cfg.get("recon", {}).get("idea_count", 5)),
        recon_request_timeout=int(cfg.get("recon", {}).get("request_timeout", 900)),
        llm_timeout=int(cfg.get("llm_timeout", 45)),
        llm_max_retries=int(cfg.get("llm_max_retries", 1)),
        max_media_bytes=int(cfg.get("max_media_bytes", cfg.get("video", {}).get("max_media_bytes", 52428800))),
        apify_poll_interval=int(cfg.get("video", {}).get("apify_poll_interval", 5)),
        apify_use_async=bool(cfg.get("video", {}).get("apify_use_async", True)),
        db_path=os.getenv("DB_PATH", "scout.sqlite3"),
    )
