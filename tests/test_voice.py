import os

import pytest
from unittest.mock import AsyncMock, MagicMock

from bot.voice import transcribe_voice


class FakeTranscriber:
    def __init__(self, text: str) -> None:
        self.text = text
        self.seen_path: str | None = None

    async def transcribe(self, media_path: str) -> str:
        # Файл должен существовать в момент транскрибации.
        assert os.path.exists(media_path)
        self.seen_path = media_path
        return self.text


def _fake_message() -> MagicMock:
    msg = MagicMock()
    msg.voice.file_id = "fid"
    tg_file = MagicMock()
    tg_file.file_path = "voice/file.oga"
    msg.bot.get_file = AsyncMock(return_value=tg_file)

    async def fake_download(file_path, destination):
        with open(destination, "wb") as f:
            f.write(b"audio-bytes")

    msg.bot.download_file = AsyncMock(side_effect=fake_download)
    return msg


@pytest.mark.asyncio
async def test_transcribe_voice_returns_text_and_cleans_temp():
    tr = FakeTranscriber("привет мир")
    msg = _fake_message()

    text = await transcribe_voice(msg, tr)

    assert text == "привет мир"
    msg.bot.get_file.assert_awaited_once_with("fid")
    # Временный файл удалён после транскрибации.
    assert tr.seen_path is not None
    assert not os.path.exists(tr.seen_path)


@pytest.mark.asyncio
async def test_transcribe_voice_cleans_temp_on_error():
    msg = _fake_message()

    class BoomTranscriber:
        async def transcribe(self, media_path: str) -> str:
            self.path = media_path
            raise RuntimeError("boom")

    boom = BoomTranscriber()
    with pytest.raises(RuntimeError):
        await transcribe_voice(msg, boom)
    assert not os.path.exists(boom.path)
