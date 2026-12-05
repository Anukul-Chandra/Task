from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest
from bson import ObjectId
from httpx import AsyncClient

from app.services.validator import validate_invoice
from tests.conftest import FakeAsyncDatabase, FakeRedisClient, FakeSyncDatabase


@pytest.mark.asyncio
async def test_health_endpoint_healthy_and_degraded(
    client: AsyncClient,
    fake_redis: FakeRedisClient,
) -> None:
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "healthy", "mongodb": True, "redis": True}

    fake_redis.ping_ok = False
    degraded = await client.get("/health")
    assert degraded.status_code == 503
    body = degraded.json()
    assert body["status"] == "unhealthy"
    assert body["mongodb"] is True
    assert body["redis"] is False


@pytest.mark.asyncio
async def test_upload_rejects_invalid_and_corrupted_files(
    client: AsyncClient,
    mock_celery_delay: MagicMock,
) -> None:
    bad_ext = await client.post(
        "/api/documents/upload",
        files={"file": ("notes.txt", b"hello world", "text/plain")},
    )
    assert bad_ext.status_code == 400
    mock_celery_delay.assert_not_called()

    corrupt_pdf = await client.post(
        "/api/documents/upload",
        files={"file": ("broken.pdf", b"not-a-pdf", "application/pdf")},
    )
    assert corrupt_pdf.status_code == 422
    assert corrupt_pdf.json()["detail"]["status"] == "FAILED"
    mock_celery_delay.assert_not_called()


@pytest.mark.asyncio
async def test_upload_valid_csv_dispatches_celery_task(
    client: AsyncClient,
    mock_celery_delay: MagicMock,
) -> None:
    csv_bytes = b"description,quantity,unit_price,amount\nHosting,1,100.0,100.0\n"
    resp = await client.post(
        "/api/documents/upload",
        files={"file": ("invoice.csv", csv_bytes, "text/csv")},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["filename"] == "invoice.csv"
    assert data["file_type"] == "SPREADSHEET"
    assert data["status"] == "PENDING"
    mock_celery_delay.assert_called_once_with(data["id"])


@pytest.mark.asyncio
async def test_correct_document_revalidates_and_completes(
    client: AsyncClient,
    fake_db: FakeAsyncDatabase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    doc_oid = ObjectId()
    ext_oid = ObjectId()
    now = datetime.now(timezone.utc)

    fake_db["documents"].docs.append(
        {
            "_id": doc_oid,
            "filename": "invoice.pdf",
            "file_type": "PDF_DIGITAL",
            "file_path": "/tmp/invoice.pdf",
            "status": "REQUIRES_REVIEW",
            "created_at": now,
        }
    )
    fake_db["extractions"].docs.append(
        {
            "_id": ext_oid,
            "document_id": doc_oid,
            "invoice_data": {
                "invoice_number": None,
                "invoice_date": "2026-05-01",
                "supplier_name": "Acme Corp",
                "customer_name": "Beta LLC",
                "subtotal": 100.0,
                "tax": 10.0,
                "total": 110.0,
                "currency": "USD",
                "line_items": [
                    {"description": "Service", "quantity": 1, "unit_price": 100.0, "amount": 100.0}
                ],
            },
            "is_manually_corrected": False,
            "extracted_at": now,
        }
    )

    monkeypatch.setattr(
        "app.api.documents._run_sync_validation",
        lambda extracted, document_id: validate_invoice(
            extracted, FakeSyncDatabase(fake_db), document_id  # type: ignore[arg-type]
        ),
    )

    resp = await client.put(
        f"/api/documents/{doc_oid}/correct",
        json={"invoice_number": "INV-555"},
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["status"] == "COMPLETED"
    assert payload["extraction"]["invoice_data"]["invoice_number"] == "INV-555"
    assert payload["extraction"]["is_manually_corrected"] is True
    assert payload["validation"]["is_valid"] is True

    missing_resp = await client.put(
        f"/api/documents/{ObjectId()}/correct",
        json={"invoice_number": "INV-999"},
    )
    assert missing_resp.status_code == 404


@pytest.mark.asyncio
async def test_filter_and_semantic_search_endpoints(
    client: AsyncClient,
    fake_db: FakeAsyncDatabase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    empty_sem = await client.post(
        "/api/search/semantic",
        json={"query": "cloud hosting", "top_k": 5, "min_score": 0.2},
    )
    assert empty_sem.status_code == 200
    assert empty_sem.json()["total"] == 0
    assert empty_sem.json()["results"] == []

    doc_oid = ObjectId()
    fake_db["documents"].docs.append(
        {
            "_id": doc_oid,
            "filename": "aws_bill.pdf",
            "file_type": "PDF_DIGITAL",
            "file_path": "/tmp/aws_bill.pdf",
            "status": "COMPLETED",
            "created_at": datetime.now(timezone.utc),
        }
    )
    fake_db["document_chunks"].docs.append(
        {
            "_id": ObjectId(),
            "document_id": doc_oid,
            "chunk_index": 0,
            "text": "AWS Cloud Hosting Services - $250.00",
            "embedding": [1.0, 0.0, 0.0],
        }
    )

    filter_resp = await client.get("/api/search/filter", params={"status": "COMPLETED"})
    assert filter_resp.status_code == 200
    assert filter_resp.json()["total"] == 1
    assert filter_resp.json()["results"][0]["filename"] == "aws_bill.pdf"

    monkeypatch.setattr(
        "app.api.search.generate_embedding",
        lambda q: [1.0, 0.0, 0.0],
    )
    sem_resp = await client.post(
        "/api/search/semantic",
        json={"query": "AWS hosting", "top_k": 5, "min_score": 0.2},
    )
    assert sem_resp.status_code == 200
    sem_data = sem_resp.json()
    assert sem_data["total"] == 1
    assert sem_data["results"][0]["document_id"] == str(doc_oid)
    assert sem_data["results"][0]["max_score"] == 1.0
