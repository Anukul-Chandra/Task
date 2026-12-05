import asyncio
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, File, HTTPException, UploadFile, status

from app.core.database import get_database
from app.models.document import (
    DocumentStatus,
    DocumentType,
    DocumentUploadResponse,
)
from app.services.file_router import CorruptFileException, detect_file_type
from app.services.tasks import process_document_task

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Documents"])

UPLOAD_DIR = Path(__file__).resolve().parents[3] / "storage" / "uploads"


def _write_bytes_sync(path: Path, data: bytes) -> None:
    """Write uploaded bytes to disk synchronously inside a worker thread."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


@router.post(
    "/upload",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(file: UploadFile = File(...)) -> DocumentUploadResponse:
    """Ingest an uploaded document, classify its format, and persist metadata in MongoDB."""
    if not file.filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file must have a valid filename.",
        )

    safe_filename = Path(file.filename).name
    unique_name = f"{uuid.uuid4()}_{safe_filename}"
    dest_path = UPLOAD_DIR / unique_name

    try:
        contents = await file.read()
        await asyncio.to_thread(_write_bytes_sync, dest_path, contents)
    except Exception as exc:
        logger.error("Failed to save uploaded file '%s': %s", safe_filename, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to persist uploaded file: {exc}",
        ) from exc
    finally:
        await file.close()

    db = get_database()
    created_at = datetime.now(timezone.utc)

    try:
        file_type = await asyncio.to_thread(
            detect_file_type,
            str(dest_path),
            safe_filename,
        )
    except CorruptFileException as exc:
        logger.warning("Corrupted or encrypted file '%s': %s", safe_filename, exc)
        failed_record = {
            "filename": safe_filename,
            "file_type": DocumentType.UNKNOWN.value,
            "file_path": str(dest_path),
            "status": DocumentStatus.FAILED.value,
            "error_message": str(exc),
            "created_at": created_at,
        }
        result = await db["documents"].insert_one(failed_record)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "document_id": str(result.inserted_id),
                "filename": safe_filename,
                "status": DocumentStatus.FAILED.value,
                "error": str(exc),
            },
        ) from exc

    if file_type == DocumentType.UNKNOWN:
        await asyncio.to_thread(dest_path.unlink, missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file format for '{safe_filename}'. Supported: PDF, JPG, PNG, TIFF, XLSX, XLS, CSV.",
        )

    doc_record = {
        "filename": safe_filename,
        "file_type": file_type.value,
        "file_path": str(dest_path),
        "status": DocumentStatus.PENDING.value,
        "created_at": created_at,
    }
    result = await db["documents"].insert_one(doc_record)
    doc_id = str(result.inserted_id)

    process_document_task.delay(doc_id)

    logger.info(
        "Registered document '%s' (id=%s, type=%s, status=%s) and dispatched task.",
        safe_filename,
        doc_id,
        file_type.value,
        DocumentStatus.PENDING.value,
    )

    return DocumentUploadResponse(
        id=doc_id,
        filename=safe_filename,
        file_type=file_type,
        status=DocumentStatus.PENDING,
        created_at=created_at,
    )


def _parse_object_id(document_id: str) -> ObjectId:
    """Validate and convert a string ID into a BSON ObjectId."""
    try:
        return ObjectId(document_id)
    except (InvalidId, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid document ID format: '{document_id}'.",
        ) from exc


@router.get("/{id}/status")
async def get_document_status(id: str) -> Dict[str, Any]:
    """Return current processing status, file type, and any error log for a document."""
    doc_oid = _parse_object_id(id)
    db = get_database()

    document = await db["documents"].find_one({"_id": doc_oid})
    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{id}' not found.",
        )

    return {
        "id": str(document["_id"]),
        "filename": document["filename"],
        "file_type": document["file_type"],
        "status": document["status"],
        "error_message": document.get("error_message"),
        "total_chunks": document.get("total_chunks"),
        "created_at": document.get("created_at"),
        "updated_at": document.get("updated_at"),
    }


@router.get("/{id}/chunks")
async def get_document_chunks(id: str) -> Dict[str, Any]:
    """Return extracted text chunks ordered by chunk_index for a document."""
    doc_oid = _parse_object_id(id)
    db = get_database()

    document = await db["documents"].find_one({"_id": doc_oid}, {"_id": 1})
    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{id}' not found.",
        )

    cursor = db["document_chunks"].find({"document_id": doc_oid}).sort("chunk_index", 1)
    raw_chunks = await cursor.to_list(length=None)

    chunks: List[Dict[str, Any]] = [
        {
            "id": str(chunk["_id"]),
            "document_id": str(chunk["document_id"]),
            "chunk_index": chunk["chunk_index"],
            "text": chunk["text"],
        }
        for chunk in raw_chunks
    ]

    return {
        "document_id": id,
        "total_chunks": len(chunks),
        "chunks": chunks,
    }


@router.get("/{id}/extraction")
async def get_document_extraction(id: str) -> Dict[str, Any]:
    """Return the structured invoice extraction JSON for a document."""
    doc_oid = _parse_object_id(id)
    db = get_database()

    document = await db["documents"].find_one({"_id": doc_oid}, {"_id": 1})
    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{id}' not found.",
        )

    extraction = await db["extractions"].find_one({"document_id": doc_oid})
    if extraction is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Extraction for document '{id}' not found.",
        )

    return {
        "id": str(extraction["_id"]),
        "document_id": str(extraction["document_id"]),
        "invoice_data": extraction["invoice_data"],
        "is_manually_corrected": extraction.get("is_manually_corrected", False),
        "extracted_at": extraction.get("extracted_at"),
    }


@router.get("/{id}/validation")
async def get_document_validation(id: str) -> Dict[str, Any]:
    """Return the deterministic validation report for a document."""
    doc_oid = _parse_object_id(id)
    db = get_database()

    document = await db["documents"].find_one({"_id": doc_oid}, {"_id": 1})
    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{id}' not found.",
        )

    validation = await db["validation_logs"].find_one({"document_id": doc_oid})
    if validation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Validation report for document '{id}' not found.",
        )

    return {
        "id": str(validation["_id"]),
        "document_id": str(validation["document_id"]),
        "is_valid": validation["is_valid"],
        "requires_review": validation["requires_review"],
        "passed": validation.get("passed", validation["is_valid"]),
        "errors": validation.get("errors", []),
        "warnings": validation.get("warnings", []),
        "checks_performed": validation.get("checks_performed", {}),
        "validated_at": validation.get("validated_at"),
    }


@router.get("/{id}/result")
async def get_document_result(id: str) -> Dict[str, Any]:
    """Return unified document metadata, extraction details, and validation report."""
    doc_oid = _parse_object_id(id)
    db = get_database()

    document = await db["documents"].find_one({"_id": doc_oid})
    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{id}' not found.",
        )

    extraction = await db["extractions"].find_one({"document_id": doc_oid})
    validation = await db["validation_logs"].find_one({"document_id": doc_oid})

    return {
        "document": {
            "id": str(document["_id"]),
            "filename": document["filename"],
            "file_type": document["file_type"],
            "status": document["status"],
            "error_message": document.get("error_message"),
            "total_chunks": document.get("total_chunks"),
            "created_at": document.get("created_at"),
            "updated_at": document.get("updated_at"),
        },
        "extraction": (
            {
                "id": str(extraction["_id"]),
                "document_id": str(extraction["document_id"]),
                "invoice_data": extraction["invoice_data"],
                "is_manually_corrected": extraction.get("is_manually_corrected", False),
                "extracted_at": extraction.get("extracted_at"),
            }
            if extraction is not None
            else None
        ),
        "validation": (
            {
                "id": str(validation["_id"]),
                "document_id": str(validation["document_id"]),
                "is_valid": validation["is_valid"],
                "requires_review": validation["requires_review"],
                "passed": validation.get("passed", validation["is_valid"]),
                "errors": validation.get("errors", []),
                "warnings": validation.get("warnings", []),
                "checks_performed": validation.get("checks_performed", {}),
                "validated_at": validation.get("validated_at"),
            }
            if validation is not None
            else None
        ),
    }
