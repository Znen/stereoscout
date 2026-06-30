import asyncio
import logging

from aiogram import Bot, Dispatcher

from bot.handlers import router
from bot.preflight import check_environment
from bot.middleware import ThrottleMiddleware
from bot.pipeline import Deps
from config.settings import load_settings
from llm.client import LLMClient
from storage.repository import Repository
from tools.firecrawl import FirecrawlTool
from tools.perplexity import PerplexityTool
from tools.registry import ToolRegistry
from tools.video.apify_client import ApifyClient
from tools.video.adapters.youtube import YouTubeAdapter
from tools.video.adapters.tiktok import TikTokAdapter
from tools.video.adapters.registry import AdapterRegistry
from tools.video.transcribe import FasterWhisperTranscriber
from tools.video.tool import AnalyzeVideosTool


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    settings = load_settings()
    for _warn in check_environment(settings):
        logging.warning("preflight: %s", _warn)

    repo = Repository(settings.db_path)
    await repo.init()
    apify = ApifyClient(
        settings.apify_token,
        timeout=settings.apify_timeout,
        poll_interval=settings.apify_poll_interval,
        use_async=settings.apify_use_async,
        async_budget=settings.video_request_timeout,
    )
    adapters = AdapterRegistry([
        YouTubeAdapter(apify, settings.youtube_actor_id),
        TikTokAdapter(apify, settings.tiktok_actor_id),
    ])
    transcriber = FasterWhisperTranscriber(
        model_size=settings.whisper_model,
        concurrency=settings.whisper_concurrency,
    )
    llm = LLMClient(settings)
    video_tool = AnalyzeVideosTool(settings, llm, repo, adapters, transcriber)
    registry = ToolRegistry([
        PerplexityTool(settings),
        FirecrawlTool(settings),
        video_tool,
    ])
    deps = Deps(
        settings=settings,
        llm=llm,
        registry=registry,
        repo=repo,
        transcriber=transcriber,
    )

    bot = Bot(settings.telegram_bot_token)
    dp = Dispatcher()
    dp.message.middleware(ThrottleMiddleware(settings.rate_limit_per_min, settings.max_concurrency))
    dp["deps"] = deps
    dp.include_router(router)

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
