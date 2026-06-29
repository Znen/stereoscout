from aiogram import F, Router
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import CommandStart
from aiogram.types import BufferedInputFile, Message

from bot.delivery import build_delivery
from bot.formatting import md_to_plain, md_to_telegram_html
from bot.pipeline import Deps, handle_query
from core.models import ResearchRequest
from orchestrator.classifier import classify, looks_like_video_intent

router = Router()


async def _send_formatted(message: Message, text: str) -> None:
    """Отправляет markdown как Telegram-HTML; при отказе парсера — plain-text."""
    try:
        await message.answer(md_to_telegram_html(text), parse_mode=ParseMode.HTML)
    except TelegramBadRequest:
        await message.answer(md_to_plain(text))


@router.message(CommandStart())
async def on_start(message: Message) -> None:
    await message.answer(
        "Привет! Я Агент-разведчик. Пришли запрос — соберу проверенный ответ с источниками."
    )


@router.message(F.text)
async def on_query(message: Message, deps: Deps) -> None:
    await message.bot.send_chat_action(message.chat.id, "typing")
    if looks_like_video_intent(message.text):
        await message.answer("Собираю и разбираю видео — это займёт пару минут…")
    level = classify(message.text, deps.settings)
    req = ResearchRequest(
        user_id=message.from_user.id,
        chat_id=message.chat.id,
        query=message.text,
        level=level,
    )
    try:
        report = await handle_query(req, deps)
    except Exception:  # noqa: BLE001
        await message.answer("Не удалось обработать запрос. Попробуйте позже.")
        raise
    text, file_bytes = build_delivery(report)
    await _send_formatted(message, text)
    if file_bytes is not None:
        await message.answer_document(
            BufferedInputFile(file_bytes, filename="report.md")
        )
