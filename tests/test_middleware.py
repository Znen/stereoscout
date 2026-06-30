import pytest
from bot.middleware import RateLimiter, ThrottleMiddleware

def test_rate_limiter_blocks_after_limit():
    rl = RateLimiter(per_min=2)
    assert rl.allow(1, now=0.0) is True
    assert rl.allow(1, now=1.0) is True
    assert rl.allow(1, now=2.0) is False          # 3-й за минуту
    assert rl.allow(1, now=61.0) is True          # окно сдвинулось

def test_rate_limiter_is_per_user():
    rl = RateLimiter(per_min=1)
    assert rl.allow(1, now=0.0) is True
    assert rl.allow(2, now=0.0) is True


def test_rate_limiter_evicts_empty_window():
    rl = RateLimiter(per_min=2)
    assert rl.allow(1, now=1000.0) is True
    # окно истекло — повторный запрос; старое событие вычищено, словарь не копит мусор
    assert rl.allow(1, now=1100.0) is True
    assert set(rl._events.keys()) == {1}
    assert len(rl._events[1]) == 1  # только текущее событие


def test_rate_limiter_blocks_over_limit_and_keeps_window():
    rl = RateLimiter(per_min=2)
    assert rl.allow(1, now=1000.0) is True
    assert rl.allow(1, now=1000.0) is True
    assert rl.allow(1, now=1000.0) is False  # 3-й в окне → блок
    assert 1 in rl._events  # окно сохранено


def test_rate_limiter_no_phantom_keys_for_blocked_then_expired():
    rl = RateLimiter(per_min=1)
    assert rl.allow(5, now=1000.0) is True
    assert rl.allow(5, now=1000.0) is False
    # окно истекло, юзер вернулся → допущен, лишних ключей нет
    assert rl.allow(5, now=1100.0) is True
    assert set(rl._events.keys()) == {5}


@pytest.mark.asyncio
async def test_throttle_skips_when_no_from_user():
    mw = ThrottleMiddleware(per_min=1, max_concurrency=1)
    called = {}

    async def handler(event, data):
        called["ok"] = True
        return "done"

    class Evt:
        from_user = None

    result = await mw(handler, Evt(), {})
    assert result == "done"
    assert called.get("ok") is True
