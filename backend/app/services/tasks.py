import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List

import redis
from bson import ObjectId
from pymongo import MongoClient

from app.core.celery_app import celery_app
from app.core.config import settings
from app.models.document import DocumentStatus, DocumentType
from app.services.ai_extractor import extract_invoice_data
from app.services.parsers.ocr_parser import ocr_image, ocr_scanned_pdf
from app.services.parsers.pdf_parser import parse_digital_pdf
from app.services.parsers.spreadsheet_parser import parse_spreadsheet

logger = logging.getLogger(__name__)


def _publish_status(document_id: str, status_value: str, detail: str = "") -> None:
    """Update transient real-time job progress in Redis (best-effort)."""
    try:
        client = redis.Redis.from_url(settings.REDIS_URL, decode_responses=True)
        payload = json.dumps(
            {
                "document_id": document_id,
                "status": status_value,
                "detail": detail,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        client.set(f"doc:status:{document_id}", payload, ex=3600)
        client.close()
    except Exception as exc:
        logger.warning("Failed to publish Redis progress for '%s': %s", document_id, exc)


def _extract_chunks(file_path: str, file_type: str) -> List[str]:
    """Route file to the appropriate parser and return ordered text chunks."""
    if file_type == DocumentType.PDF_DIGITAL.value:
        parsed = parse_digital_pdf(file_path)
        return [
            page["text"]
            for page in parsed.get("pages", [])
            if page.get("text", "").strip()
        ]

    if file_type == DocumentType.PDF_SCANNED.value:
        parsed = ocr_scanned_pdf(file_path)
        return [
            page["text"]
            for page in parsed.get("pages", [])
            if page.get("text", "").strip()
        ]

    if file_type == DocumentType.IMAGE.value:
        parsed = ocr_image(file_path)
        return [
            page["text"]
            for page in parsed.get("pages", [])
            if page.get("text", "").strip()
        ]

    if file_type == DocumentType.SPREADSHEET.value:
        parsed = parse_spreadsheet(file_path)
        return [
            sheet["text"]
            for sheet in parsed.get("sheets", [])
            if sheet.get("text", "").strip()
        ]

    raise ValueError(f"Unsupported document file_type for extraction: '{file_type}'")


@celery_app.task(name="process_document_task")
def process_document_task(document_id: str) -> Dict[str, Any]:
    """Extract text chunks from an ingested document and persist results to MongoDB."""
    client: MongoClient = MongoClient(settings.MONGODB_URL)
    db = client[settings.DATABASE_NAME]

    try:
        doc_oid = ObjectId(document_id)
    except Exception as exc:
        logger.error("Invalid document_id '%s': %s", document_id, exc)
        client.close()
        return {
            "document_id": document_id,
            "status": DocumentStatus.FAILED.value,
            "error": f"Invalid document_id: {exc}",
        }

    try:
        document = db["documents"].find_one({"_id": doc_oid})
        if document is None:
            logger.error("Document '%s' not found in MongoDB.", document_id)
            return {
                "document_id": document_id,
                "status": DocumentStatus.FAILED.value,
                "error": "Document record not found.",
            }

        db["documents"].update_one(
            {"_id": doc_oid},
            {
                "$set": {
                    "status": DocumentStatus.PROCESSING.value,
                    "updated_at": datetime.now(timezone.utc),
                }
            },
        )
        _publish_status(document_id, DocumentStatus.PROCESSING.value, "Extraction started")

        file_path: str = document["file_path"]
        file_type: str = document["file_type"]
        logger.info("Processing document '%s' (%s) at '%s'.", document_id, file_type, file_path)

        chunks_text = _extract_chunks(file_path, file_type)

        db["document_chunks"].delete_many({"document_id": doc_oid})
        if chunks_text:
            chunk_docs = [
                {
                    "document_id": doc_oid,
                    "chunk_index": idx,
                    "text": text,
                }
                for idx, text in enumerate(chunks_text)
            ]
            db["document_chunks"].insert_many(chunk_docs)

        full_text = "\n\n".join(chunks_text)
        extraction = extract_invoice_data(full_text)

        now = datetime.now(timezone.utc)
        db["extractions"].delete_many({"document_id": doc_oid})
        db["extractions"].insert_one(
            {
                "document_id": doc_oid,
                "invoice_data": extraction.model_dump(),
                "is_manually_corrected": False,
                "extracted_at": now,
            }
        )

        db["documents"].update_one(
            {"_id": doc_oid},
            {
                "$set": {
                    "status": DocumentStatus.COMPLETED.value,
                    "total_chunks": len(chunks_text),
                    "updated_at": now,
                }
            },
        )
        _publish_status(
            document_id,
            DocumentStatus.COMPLETED.value,
            f"Extracted {len(chunks_text)} chunks",
        )
        logger.info(
            "Completed document '%s' with %d chunks.",
            document_id,
            len(chunks_text),
        )

        return {
            "document_id": document_id,
            "status": DocumentStatus.COMPLETED.value,
            "total_chunks": len(chunks_text),
        }

    except Exception as exc:
        logger.exception("Unhandled error processing document '%s': %s", document_id, exc)
        db["documents"].update_one(
            {"_id": doc_oid},
            {
                "$set": {
                    "status": DocumentStatus.FAILED.value,
                    "error_message": str(exc),
                    "updated_at": datetime.now(timezone.utc),
                }
            },
        )
        _publish_status(document_id, DocumentStatus.FAILED.value, str(exc))
        return {
            "document_id": document_id,
            "status": DocumentStatus.FAILED.value,
            "error": str(exc),
        }
    finally:
        client.close()
