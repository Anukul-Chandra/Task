import logging
import os
import re
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Dict, List, Optional

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.documents import router as documents_router
from app.api.search import router as search_router
from app.core.config import settings
from app.core.database import (
    close_mongo_connection,
    connect_to_mongo,
    get_database,
)
from app.core.redis import (
    close_redis_connection,
    connect_to_redis,
    get_redis,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Manage startup and shutdown hooks for MongoDB and Redis."""
    logger.info("Starting application in '%s' environment.", settings.ENVIRONMENT)
    try:
        await connect_to_mongo(app)
    except Exception as exc:
        logger.error("Initial MongoDB connection failed: %s", exc)

    try:
        await connect_to_redis(app)
    except Exception as exc:
        logger.error("Initial Redis connection failed: %s", exc)

    try:
        yield
    finally:
        await close_mongo_connection(app)
        await close_redis_connection(app)


app = FastAPI(
    title="Document Intelligence API",
    version="0.1.0",
    lifespan=lifespan,
)

_default_origins = ["http://localhost:3000", "http://127.0.0.1:3000"]
_raw_cors = os.getenv("CORS_ORIGINS", "")
_exact_origins: List[str] = list(_default_origins)
_wildcard_patterns: List[str] = []

for origin in (item.strip() for item in _raw_cors.split(",") if item.strip()):
    if "*" in origin:
        escaped = re.escape(origin).replace(r"\*", ".*")
        _wildcard_patterns.append(f"^{escaped}$")
    elif origin not in _exact_origins:
        _exact_origins.append(origin)

_origin_regex: Optional[str] = "|".join(_wildcard_patterns) if _wildcard_patterns else None

app.add_middleware(
    CORSMiddleware,
    allow_origins=_exact_origins,
    allow_origin_regex=_origin_regex,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(documents_router, prefix="/api/documents")
app.include_router(search_router, prefix="/api/search")


@app.get("/health", tags=["Health"])
async def health_check() -> JSONResponse:
    """Verify active connectivity to MongoDB and Redis."""
    mongo_ok = False
    redis_ok = False
    errors: Dict[str, str] = {}

    try:
        db = get_database()
        await db.command("ping")
        mongo_ok = True
    except Exception as exc:
        logger.warning("MongoDB health check failed: %s", exc)
        errors["mongodb"] = str(exc)

    try:
        redis_client = get_redis()
        pong = await redis_client.ping()
        redis_ok = bool(pong)
        if not redis_ok:
            errors["redis"] = "Redis ping returned falsy response."
    except Exception as exc:
        logger.warning("Redis health check failed: %s", exc)
        errors["redis"] = str(exc)

    payload: Dict[str, Any] = {
        "status": "healthy" if (mongo_ok and redis_ok) else "unhealthy",
        "mongodb": mongo_ok,
        "redis": redis_ok,
    }

    if not (mongo_ok and redis_ok):
        payload["details"] = errors
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload,
        )

    return JSONResponse(status_code=status.HTTP_200_OK, content=payload)
