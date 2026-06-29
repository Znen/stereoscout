import asyncio
import time
from collections import defaultdict, deque
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import Message


class RateLimiter:
    def __init__(self, per_min: int) -> None:
        self._per_min = per_min
        self._events: dict[int, deque[float]] = defaultdict(deque)

    def allow(self, user_id: int, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        q = self._events[user_id]
        while q and now - q[0] >= 60:
            q.popleft()
        if len(q) >= self._per_min:
            return False
        q.append(now)
        return True


class ThrottleMiddleware(BaseMiddleware):
    def __init__(self, per_min: int, max_concurrency: int) -> None:
        self._rl = RateLimiter(per_min)
        self._sem = asyncio.Semaphore(max_concurrency)

    async def __call__(
        self,
        handler: Callable[[Message, dict[str, Any]], Awaitable[Any]],
        event: Message,
        data: dict[str, Any],
    ) -> Any:
        user_id = event.from_user.id
        if not self._rl.allow(user_id):
            await event.answer("Слишком много запросов. Подождите минуту 🙏")
            return None
        async with self._sem:
            return await handler(event, data)
