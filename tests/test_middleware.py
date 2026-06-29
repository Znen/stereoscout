from bot.middleware import RateLimiter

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
