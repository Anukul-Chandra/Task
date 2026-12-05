from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class SemanticSearchRequest(BaseModel):
    """Request payload for semantic vector search across document chunks."""

    query: str = Field(..., min_length=1, description="Natural language search query.")
    top_k: int = Field(default=5, ge=1, le=50, description="Maximum documents to return.")
    min_score: float = Field(
        default=0.2,
        ge=-1.0,
        le=1.0,
        description="Minimum cosine similarity threshold.",
    )


class FilteredDocumentItem(BaseModel):
    """Document metadata paired with optional extracted invoice payload."""

    document_id: str
    filename: str
    file_type: str
    status: str
    created_at: Optional[datetime] = None
    invoice_data: Optional[Dict[str, Any]] = None


class FilterSearchResponse(BaseModel):
    """Paginated response for structured/keyword document filtering."""

    total: int
    limit: int
    skip: int
    results: List[FilteredDocumentItem]


class MatchedChunk(BaseModel):
    """Chunk match with its cosine similarity score."""

    chunk_index: int
    text: str
    score: float


class SemanticDocumentResult(BaseModel):
    """Aggregated semantic search result for a single document."""

    document_id: str
    filename: str
    file_type: str
    status: str
    max_score: float
    matched_chunks: List[MatchedChunk]
    invoice_data: Optional[Dict[str, Any]] = None


class SemanticSearchResponse(BaseModel):
    """Response payload for semantic vector search."""

    query: str
    top_k: int
    min_score: float
    total: int
    results: List[SemanticDocumentResult]
