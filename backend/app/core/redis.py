from functools import lru_cache

import redis

from app.core.config import get_settings


@lru_cache
def get_redis() -> redis.Redis:
    return redis.Redis.from_url(get_settings().redis_url, decode_responses=True)


def hit_rate_limit(r: redis.Redis, key: str, limit: int, window_seconds: int) -> bool:
    """Fixed-window counter. Returns True if this hit is over the limit."""
    full_key = f"rl:{key}"
    pipe = r.pipeline()
    pipe.incr(full_key)
    pipe.expire(full_key, window_seconds, nx=True)
    count, _ = pipe.execute()
    return int(count) > limit
