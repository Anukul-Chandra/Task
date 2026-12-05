import logging
from typing import Optional

from fastapi import FastAPI
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from app.core.config import settings

logger = logging.getLogger(__name__)

_mongo_client: Optional[AsyncIOMotorClient] = None


async def connect_to_mongo(app: Optional[FastAPI] = None) -> AsyncIOMotorClient:
    """Create the async MongoDB client, store it on app state, and ping admin."""
    global _mongo_client
    client: AsyncIOMotorClient = AsyncIOMotorClient(
        settings.MONGODB_URL,
        serverSelectionTimeoutMS=3000,
    )
    _mongo_client = client
    if app is not None:
        app.state.mongo_client = client

    await client.admin.command("ping")
    logger.info("Connected to MongoDB database '%s'.", settings.DATABASE_NAME)
    return client


async def close_mongo_connection(app: Optional[FastAPI] = None) -> None:
    """Safely close the MongoDB client connection."""
    global _mongo_client
    if _mongo_client is not None:
        _mongo_client.close()
        _mongo_client = None
        logger.info("Closed MongoDB connection.")
    if app is not None and hasattr(app.state, "mongo_client"):
        app.state.mongo_client = None


def get_database() -> AsyncIOMotorDatabase:
    """Return the configured MongoDB database instance."""
    if _mongo_client is None:
        raise RuntimeError("MongoDB client is not initialized.")
    return _mongo_client[settings.DATABASE_NAME]
