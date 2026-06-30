import json
import os

from core.models import VideoAnalysis, VideoItem
from tools.video import frames as frames_mod
from tools.video import media as media_mod
from tools.video import vision as vision_mod

_PROC_SYSTEM = (
    "Ты — агент-обработчик видео. По транскрипту и визуальным заметкам выдели "
    "'хуки' (цепляющие приёмы и фразы) и основные смыслы. Верни строго JSON "
    '{"hooks": ["..."], "meanings": "..."} без пояснений.'
)


async def _synthesize(transcript: str, visual_notes: str, llm) -> tuple[list[str], str]:
    user = f"Транскрипт:\n{transcript}\n\nВизуал:\n{visual_notes}"
    msg = await llm.complete("processor", [
        {"role": "system", "content": _PROC_SYSTEM},
        {"role": "user", "content": user},
    ])
    raw = msg.get("content") or "{}"
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        data = {}
    hooks = data.get("hooks")
    meanings = data.get("meanings")
    return (
        hooks if isinstance(hooks, list) else [],
        meanings if isinstance(meanings, str) else raw,
    )


async def process_video(item: VideoItem, settings, llm, repo, transcriber) -> VideoAnalysis:
    key = f"video:{item.platform}:{item.video_id}"
    cached = await repo.cache_get_json(key, settings.cache_ttl)
    if cached is not None:
        return VideoAnalysis.model_validate(cached)

    media_path = None
    try:
        # транскрипт
        if item.captions_text:
            transcript = item.captions_text
        elif item.download_url:
            media_path = await media_mod.download_media(item.download_url, max_bytes=settings.max_media_bytes)
            transcript = await transcriber.transcribe(media_path)
        else:
            transcript = ""
        # визуал (если есть медиа)
        if media_path is None and item.download_url:
            media_path = await media_mod.download_media(item.download_url, max_bytes=settings.max_media_bytes)
        visual_notes = ""
        if media_path:
            frs = await frames_mod.extract_keyframes(media_path, settings.vision_frames)
            visual_notes = await vision_mod.analyze_frames(frs, llm)
        # синтез
        hooks, meanings = await _synthesize(transcript, visual_notes, llm)
        analysis = VideoAnalysis(
            platform=item.platform, video_id=item.video_id, url=item.url,
            views=item.views, transcript=transcript, visual_notes=visual_notes,
            hooks=hooks, meanings=meanings,
        )
    finally:
        if media_path:
            try:
                os.remove(media_path)
            except OSError:
                pass

    await repo.cache_put_json(key, analysis.model_dump())
    return analysis
