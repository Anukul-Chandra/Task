import asyncio
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile, status

from app.core.database import get_database
from app.models.document import (
    DocumentStatus,
    DocumentType,
    DocumentUploadResponse,
)
from app.services.file_router import CorruptFileException, detect_file_type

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

    logger.info(
        "Registered document '%s' (id=%s, type=%s, status=%s).",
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
