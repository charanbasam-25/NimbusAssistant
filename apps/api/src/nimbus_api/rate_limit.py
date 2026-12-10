"""Shared, expiring budgets for the JSON and streaming answer endpoints."""

import os
from functools import lru_cache
from hashlib import sha256

from redis import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry

# The expiry is anchored to the first allowed request. Rejected requests cannot extend it.
TAKE_SLOT = """
local current = redis.call('GET', KEYS[1])
if not current then
    redis.call('SET', KEYS[1], 1, 'PX', ARGV[2])
    return 0
end
if tonumber(current) < tonumber(ARGV[1]) then
    redis.call('INCR', KEYS[1])
    return 0
end
return math.max(1, math.ceil(redis.call('PTTL', KEYS[1]) / 1000))
"""


@lru_cache(maxsize=1)
def get_rate_store() -> Redis:
    url = os.getenv("REDIS_URL") or f"redis://127.0.0.1:{os.getenv('REDIS_PORT', '6379')}/0"
    # A timed-out request may already have consumed a slot.
    return Redis.from_url(
        url, socket_connect_timeout=2, socket_timeout=2, retry=Retry(NoBackoff(), 0)
    )


def rate_budget(signed_in: bool) -> tuple[int, int]:
    variable, default = ("ANSWER_USER_LIMIT", "60") if signed_in else ("ANSWER_GUEST_LIMIT", "30")
    limit = int(os.getenv(variable, default))
    window = int(os.getenv("ANSWER_RATE_WINDOW_SECONDS", "60"))
    if limit < 1 or window < 1:
        raise ValueError("Answer rate budgets must be positive")
    return limit, window


def answer_retry_after(store: Redis, group: str, identity: str) -> int:
    limit, window = rate_budget(group == "signed_in")
    digest = sha256(identity.encode()).hexdigest()
    key = f"nimbus:answer-limit:v1:{group}:{digest}"
    return int(store.eval(TAKE_SLOT, 1, key, limit, window * 1000))
