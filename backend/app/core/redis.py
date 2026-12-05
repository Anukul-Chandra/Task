import logging
from typing import Optional

from fastapi import FastAPI
from redis.asyncio import ConnectionPool, Redis

from app.core.config import settings

logger = logging.getLogger(__name__)

_redis_pool: Optional[ConnectionPool] = None
_redis_client: Optional[Redis] = None


async def connect_to_redis(app: Optional[FastAPI] = None) -> Redis:
    """Create the async Redis connection pool, store client on app state, and ping."""
    global _redis_pool, _redis_client
    pool: ConnectionPool = ConnectionPool.from_url(
        settings.REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=3,
        socket_timeout=3,
    )
    client: Redis = Redis(connection_pool=pool)
    _redis_pool = pool
    _redis_client = client
    if app is not None:
        app.state.redis_client = client

    await client.ping()
    logger.info("Connected to Redis.")
    return client


async def close_redis_connection(app: Optional[FastAPI] = None) -> None:
    """Safely close the Redis client and disconnect its connection pool."""
    global _redis_pool, _redis_client
    if _redis_client is not None:
        await _redis_client.aclose()
        _redis_client = None
    if _redis_pool is not None:
        await _redis_pool.disconnect()
        _redis_pool = None
        logger.info("Closed Redis connection.")
    if app is not None and hasattr(app.state, "redis_client"):
        app.state.redis_client = None


def get_redis() -> Redis:
    """Return the active async Redis client."""
    if _redis_client is None:
        raise RuntimeError("Redis client is not initialized.")
    return _redis_client
