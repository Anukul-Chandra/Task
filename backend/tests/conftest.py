import sys
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import MagicMock

import pytest
import pytest_asyncio
from bson import ObjectId
from httpx import ASGITransport, AsyncClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def _matches_filter(doc: Dict[str, Any], query: Dict[str, Any]) -> bool:
    """Minimal MongoDB filter matcher supporting nested keys, $ne, $in, $or, $exists, $type."""
    for key, condition in query.items():
        if key == "$or":
            if not any(_matches_filter(doc, branch) for branch in condition):
                return False
            continue

        val = doc
        for part in key.split("."):
            if isinstance(val, dict) and part in val:
                val = val[part]
            else:
                val = None
                break

        if isinstance(condition, dict):
            for op, expected in condition.items():
                if op == "$ne" and val == expected:
                    return False
                if op == "$in" and val not in expected:
                    return False
                if op == "$exists":
                    exists = val is not None
                    if bool(expected) != exists:
                        return False
                if op == "$type" and expected == "array" and not isinstance(val, list):
                    return False
                if op == "$gte" and (val is None or val < expected):
                    return False
                if op == "$lte" and (val is None or val > expected):
                    return False
                if op == "$regex":
                    import re

                    flags = re.IGNORECASE if "i" in condition.get("$options", "") else 0
                    if not isinstance(val, str) or not re.search(expected, val, flags):
                        return False
        else:
            if val != condition:
                return False
    return True


class FakeCursor:
    def __init__(self, docs: List[Dict[str, Any]]) -> None:
        self._docs = list(docs)

    def sort(self, field: str, direction: int = 1) -> "FakeCursor":
        self._docs.sort(
            key=lambda d: d.get(field, 0),
            reverse=(direction == -1),
        )
        return self

    async def to_list(self, length: Optional[int] = None) -> List[Dict[str, Any]]:
        if length is None:
            return list(self._docs)
        return list(self._docs[:length])


class FakeCollection:
    def __init__(self, docs: Optional[List[Dict[str, Any]]] = None) -> None:
        self.docs: List[Dict[str, Any]] = docs if docs is not None else []

    async def insert_one(self, doc: Dict[str, Any]) -> MagicMock:
        stored = dict(doc)
        if "_id" not in stored:
            stored["_id"] = ObjectId()
        self.docs.append(stored)
        res = MagicMock()
        res.inserted_id = stored["_id"]
        return res

    async def find_one(
        self,
        query: Dict[str, Any],
        projection: Optional[Dict[str, int]] = None,
    ) -> Optional[Dict[str, Any]]:
        for doc in self.docs:
            if _matches_filter(doc, query):
                return dict(doc)
        return None

    def find(
        self,
        query: Optional[Dict[str, Any]] = None,
        projection: Optional[Dict[str, int]] = None,
    ) -> FakeCursor:
        q = query or {}
        matched = [dict(d) for d in self.docs if _matches_filter(d, q)]
        return FakeCursor(matched)

    async def update_one(
        self,
        query: Dict[str, Any],
        update: Dict[str, Any],
        upsert: bool = False,
    ) -> MagicMock:
        target = None
        for doc in self.docs:
            if _matches_filter(doc, query):
                target = doc
                break

        if target is None and upsert:
            target = dict(query)
            if "_id" not in target:
                target["_id"] = ObjectId()
            self.docs.append(target)

        if target is not None:
            if "$set" in update:
                target.update(update["$set"])
            if "$unset" in update:
                for k in update["$unset"]:
                    target.pop(k, None)

        res = MagicMock()
        res.modified_count = 1 if target is not None else 0
        return res

    async def delete_many(self, query: Dict[str, Any]) -> MagicMock:
        before = len(self.docs)
        self.docs = [d for d in self.docs if not _matches_filter(d, query)]
        res = MagicMock()
        res.deleted_count = before - len(self.docs)
        return res

    async def distinct(self, field: str, query: Dict[str, Any]) -> List[Any]:
        if "$text" in query:
            search_term = query["$text"]["$search"].lower()
            return [
                d[field]
                for d in self.docs
                if search_term in str(d.get("text", "")).lower()
            ]
        return [d[field] for d in self.docs if _matches_filter(d, query) and field in d]

    async def create_index(self, *args: Any, **kwargs: Any) -> str:
        return "mock_index"

    def aggregate(self, pipeline: List[Dict[str, Any]]) -> FakeCursor:
        # Simplified aggregation for /api/search/filter
        rows = [dict(d) for d in self.docs]
        skip = 0
        limit = 20

        for stage in pipeline:
            if "$match" in stage:
                rows = [r for r in rows if _matches_filter(r, stage["$match"])]
            elif "$facet" in stage:
                for op in stage["$facet"].get("data", []):
                    if "$skip" in op:
                        skip = op["$skip"]
                    if "$limit" in op:
                        limit = op["$limit"]

        total = len(rows)
        sliced = rows[skip : skip + limit]
        return FakeCursor([{"metadata": [{"total": total}] if total else [], "data": sliced}])


class FakeAsyncDatabase:
    def __init__(self) -> None:
        self.collections: Dict[str, FakeCollection] = {
            "documents": FakeCollection(),
            "extractions": FakeCollection(),
            "validation_logs": FakeCollection(),
            "document_chunks": FakeCollection(),
        }
        self.ping_ok = True

    def __getitem__(self, name: str) -> FakeCollection:
        if name not in self.collections:
            self.collections[name] = FakeCollection()
        return self.collections[name]

    async def command(self, cmd: str) -> Dict[str, Any]:
        if not self.ping_ok:
            raise ConnectionError("MongoDB unavailable")
        return {"ok": 1.0}


class FakeSyncCollection:
    def __init__(self, async_col: FakeCollection) -> None:
        self._col = async_col

    def find_one(self, query: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        for doc in self._col.docs:
            if _matches_filter(doc, query):
                return dict(doc)
        return None


class FakeSyncDatabase:
    def __init__(self, async_db: FakeAsyncDatabase) -> None:
        self._async_db = async_db

    def __getitem__(self, name: str) -> FakeSyncCollection:
        return FakeSyncCollection(self._async_db[name])


class FakeRedisClient:
    def __init__(self) -> None:
        self.ping_ok = True

    async def ping(self) -> bool:
        if not self.ping_ok:
            raise ConnectionError("Redis unavailable")
        return True


@pytest.fixture()
def fake_db() -> FakeAsyncDatabase:
    return FakeAsyncDatabase()


@pytest.fixture()
def fake_redis() -> FakeRedisClient:
    return FakeRedisClient()


@pytest.fixture()
def mock_celery_delay(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    mock_delay = MagicMock()
    monkeypatch.setattr("app.api.documents.process_document_task.delay", mock_delay)
    return mock_delay


@pytest.fixture()
def mock_groq(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    mock_client = MagicMock()
    monkeypatch.setattr("app.services.ai_extractor.Groq", MagicMock(return_value=mock_client))
    return mock_client


@pytest_asyncio.fixture()
async def client(
    monkeypatch: pytest.MonkeyPatch,
    fake_db: FakeAsyncDatabase,
    fake_redis: FakeRedisClient,
    mock_celery_delay: MagicMock,
):
    async def _noop(*args: Any, **kwargs: Any) -> None:
        return None

    monkeypatch.setattr("app.main.connect_to_mongo", _noop)
    monkeypatch.setattr("app.main.close_mongo_connection", _noop)
    monkeypatch.setattr("app.main.connect_to_redis", _noop)
    monkeypatch.setattr("app.main.close_redis_connection", _noop)

    monkeypatch.setattr("app.main.get_database", lambda: fake_db)
    monkeypatch.setattr("app.api.documents.get_database", lambda: fake_db)
    monkeypatch.setattr("app.api.search.get_database", lambda: fake_db)
    monkeypatch.setattr("app.main.get_redis", lambda: fake_redis)

    from app.main import app

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as async_client:
        yield async_client
