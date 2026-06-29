import asyncio
import logging

from aiogram import Bot, Dispatcher

from bot.handlers import router
from bot.middleware import ThrottleMiddleware
from bot.pipeline import Deps
from config.settings import load_settings
from llm.client import LLMClient
from storage.repository import Repository
from tools.firecrawl import FirecrawlTool
from tools.perplexity import PerplexityTool
from tools.registry import ToolRegistry


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    settings = load_settings()

    repo = Repository("scout.sqlite3")
    await repo.init()
    registry = ToolRegistry([PerplexityTool(settings), FirecrawlTool(settings)])
    deps = Deps(settings=settings, llm=LLMClient(settings), registry=registry, repo=repo)

    bot = Bot(settings.telegram_bot_token)
    dp = Dispatcher()
    dp.message.middleware(ThrottleMiddleware(settings.rate_limit_per_min, settings.max_concurrency))
    dp["deps"] = deps
    dp.include_router(router)

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
