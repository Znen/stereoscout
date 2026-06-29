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
    )
