from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class DocumentStatus(str, Enum):
    """Lifecycle status of an ingested document."""

    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    REQUIRES_REVIEW = "REQUIRES_REVIEW"


class DocumentType(str, Enum):
    """Detected format classification of an ingested document."""

    PDF_DIGITAL = "PDF_DIGITAL"
    PDF_SCANNED = "PDF_SCANNED"
    IMAGE = "IMAGE"
    SPREADSHEET = "SPREADSHEET"
    UNKNOWN = "UNKNOWN"


class DocumentMetadata(BaseModel):
    """Domain model representing a document record stored in MongoDB."""

    model_config = ConfigDict(populate_by_name=True)

    id: Optional[str] = Field(default=None, alias="_id")
    filename: str
    file_type: DocumentType
    file_path: str
    status: DocumentStatus = DocumentStatus.PENDING
    error_message: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class DocumentUploadResponse(BaseModel):
    """Response payload returned after a document upload."""

    id: str
    filename: str
    file_type: DocumentType
    status: DocumentStatus
    created_at: datetime


class DocumentProcessingStatus(BaseModel):
    """Status payload representing current processing progress of a document."""

    id: str
    filename: str
    status: DocumentStatus
    error_message: Optional[str] = None
    progress: Optional[int] = Field(default=None, ge=0, le=100)
    updated_at: Optional[datetime] = None
