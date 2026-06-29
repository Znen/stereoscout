import base64

_VISION_SYSTEM = (
    "Опиши, что происходит на кадрах видео: объекты, люди, текст-оверлеи, "
    "действия, общий визуальный стиль. Кратко, по делу."
)


def _data_url(jpeg: bytes) -> str:
    b64 = base64.b64encode(jpeg).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


async def analyze_frames(frames: list[bytes], llm) -> str:
    if not frames:
        return ""
    content = [{"type": "text", "text": "Опиши визуал этих кадров видео."}]
    for fr in frames:
        content.append({"type": "image_url", "image_url": {"url": _data_url(fr)}})
    messages = [
        {"role": "system", "content": _VISION_SYSTEM},
        {"role": "user", "content": content},
    ]
    msg = await llm.complete("vision", messages)
    return msg.get("content") or ""
