import os
import tempfile

from aiogram.types import Message

from tools.video.transcribe import Transcriber


async def transcribe_voice(message: Message, transcriber: Transcriber) -> str:
    """Скачивает голосовое сообщение Telegram и возвращает распознанный текст.

    Telegram присылает голос в OGG/OPUS; faster-whisper декодирует его через ffmpeg.
    Временный файл всегда удаляется.
    """
    file = await message.bot.get_file(message.voice.file_id)
    fd, path = tempfile.mkstemp(suffix=".oga")
    os.close(fd)
    try:
        await message.bot.download_file(file.file_path, destination=path)
        return await transcriber.transcribe(path)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
