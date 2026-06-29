import re
from typing import Literal

from config.settings import Settings


def classify(query: str, settings: Settings) -> Literal["L1", "L2", "L3"]:
    q = query.strip()
    if looks_like_video_intent(q) and looks_like_idea_intent(q):
        return "L3"
    if len(q) >= settings.long_query_chars:
        return "L2"
    if q.count("?") >= settings.multi_question_marks:
        return "L2"
    return "L1"


_VIDEO_HINTS = (
    "видео", "ролик", "ролики", "tiktok", "тикток", "youtube", "ютуб",
    "shorts", "reels", "рилс", "рилз", "тренд", "соцсет", "клип",
)


def looks_like_video_intent(query: str) -> bool:
    q = query.lower()
    return any(hint in q for hint in _VIDEO_HINTS)


_IDEA_HINTS = (
    "иде", "придумай", "придумать", "сгенерируй", "сгенерир", "стратег",
    "контент-план", "контент план", "что снять", "хук", "виральн", "вирусн",
    "концепт", "сценари",
)


def looks_like_idea_intent(query: str) -> bool:
    q = query.lower()
    return any(re.search(r"\b" + re.escape(h), q) for h in _IDEA_HINTS)
