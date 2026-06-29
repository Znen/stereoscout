import asyncio
from typing import Protocol


class Transcriber(Protocol):
    async def transcribe(self, media_path: str) -> str: ...


class FasterWhisperTranscriber:
    def __init__(self, model_size: str = "base", concurrency: int = 1, model_loader=None) -> None:
        self._model_size = model_size
        self._sem = asyncio.Semaphore(concurrency)
        self._loader = model_loader or self._default_loader
        self._model = None

    def _default_loader(self):
        from faster_whisper import WhisperModel
        return WhisperModel(self._model_size)

    def _get_model(self):
        if self._model is None:
            self._model = self._loader()
        return self._model

    def _transcribe_sync(self, media_path: str) -> str:
        model = self._get_model()
        segments, _info = model.transcribe(media_path)
        return " ".join(seg.text.strip() for seg in segments).strip()

    async def transcribe(self, media_path: str) -> str:
        async with self._sem:
            return await asyncio.to_thread(self._transcribe_sync, media_path)
