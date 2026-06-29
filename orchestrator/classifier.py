from typing import Literal

from config.settings import Settings


def classify(query: str, settings: Settings) -> Literal["L1", "L2"]:
    q = query.strip()
    if len(q) >= settings.long_query_chars:
        return "L2"
    if q.count("?") >= settings.multi_question_marks:
        return "L2"
    return "L1"
