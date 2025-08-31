# server/app/cache.py
import asyncio
import json
import random
from typing import Callable, Any, Optional
import redis.asyncio as redis

REDIS_URL = "redis://localhost:6379/0"
redis_client = redis.from_url(REDIS_URL, decode_responses=True)

async def cache_once(
    key: str,
    func: Callable[[], Any],
    ttl: int = 300,
    idempotency_key: Optional[str] = None,
) -> Any:
    cached = await redis_client.get(key)
    if cached:
        try:
            return json.loads(cached)
        except Exception:
            await redis_client.delete(key)

    marker_key = f"idem:{idempotency_key or key}"
    # Try to set marker if none exists
    locked = await redis_client.setnx(marker_key, "1")
    if locked:
        await redis_client.expire(marker_key, 30)
        try:
            result = await func()
            try:
                await redis_client.set(key, json.dumps(result), ex=ttl)
            except Exception:
                pass
            return result
        finally:
            await redis_client.delete(marker_key)
    else:
        # wait for other worker to finish
        for _ in range(60):
            await asyncio.sleep(0.1 + random.uniform(0, 0.05))
            cached = await redis_client.get(key)
            if cached:
                return json.loads(cached)
        # fallback: compute
        result = await func()
        try:
            await redis_client.set(key, json.dumps(result), ex=ttl)
        except Exception:
            pass
        return result
