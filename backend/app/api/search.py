import asyncio
import logging
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional

from bson import ObjectId
from fastapi import APIRouter, HTTPException, Query, status

from app.core.database import get_database
from app.models.search import (
    FilteredDocumentItem,
    FilterSearchResponse,
    MatchedChunk,
    SemanticDocumentResult,
    SemanticSearchRequest,
    SemanticSearchResponse,
)
from app.services.embedding_service import cosine_similarity, generate_embedding

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Search"])


@router.get("/filter", response_model=FilterSearchResponse)
async def filter_documents(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    supplier_name: Optional[str] = Query(default=None),
    invoice_number: Optional[str] = Query(default=None),
    min_total: Optional[float] = Query(default=None),
    max_total: Optional[float] = Query(default=None),
    start_date: Optional[str] = Query(default=None),
    end_date: Optional[str] = Query(default=None),
    query: Optional[str] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    skip: int = Query(default=0, ge=0),
) -> FilterSearchResponse:
    """Filter documents by metadata, invoice fields, and optional full-text chunk search."""
    if min_total is not None and max_total is not None and min_total > max_total:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="min_total cannot be greater than max_total.",
        )

    db = get_database()
    doc_match: Dict[str, Any] = {}

    if status_filter:
        doc_match["status"] = status_filter

    if query and query.strip():
        matched_doc_ids = await db["document_chunks"].distinct(
            "document_id",
            {"$text": {"$search": query.strip()}},
        )
        if not matched_doc_ids:
            return FilterSearchResponse(total=0, limit=limit, skip=skip, results=[])
        doc_match["_id"] = {"$in": matched_doc_ids}

    ext_match: Dict[str, Any] = {}
    if supplier_name and supplier_name.strip():
        ext_match["extraction_doc.invoice_data.supplier_name"] = {
            "$regex": re.escape(supplier_name.strip()),
            "$options": "i",
        }
    if invoice_number and invoice_number.strip():
        ext_match["extraction_doc.invoice_data.invoice_number"] = {
            "$regex": f"^{re.escape(invoice_number.strip())}$",
            "$options": "i",
        }

    if min_total is not None or max_total is not None:
        total_range: Dict[str, float] = {}
        if min_total is not None:
            total_range["$gte"] = min_total
        if max_total is not None:
            total_range["$lte"] = max_total
        ext_match["extraction_doc.invoice_data.total"] = total_range

    if start_date or end_date:
        date_range: Dict[str, str] = {}
        if start_date:
            date_range["$gte"] = start_date
        if end_date:
            date_range["$lte"] = end_date
        ext_match["extraction_doc.invoice_data.invoice_date"] = date_range

    has_extraction_filters = bool(ext_match)

    pipeline: List[Dict[str, Any]] = []
    if doc_match:
        pipeline.append({"$match": doc_match})

    pipeline.extend(
        [
            {
                "$lookup": {
                    "from": "extractions",
                    "localField": "_id",
                    "foreignField": "document_id",
                    "as": "extraction_doc",
                }
            },
            {
                "$unwind": {
                    "path": "$extraction_doc",
                    "preserveNullAndEmptyArrays": not has_extraction_filters,
                }
            },
        ]
    )

    if ext_match:
        pipeline.append({"$match": ext_match})

    pipeline.append(
        {
            "$facet": {
                "metadata": [{"$count": "total"}],
                "data": [
                    {"$sort": {"created_at": -1}},
                    {"$skip": skip},
                    {"$limit": limit},
                ],
            }
        }
    )

    agg_result = await db["documents"].aggregate(pipeline).to_list(length=1)
    facet_doc = agg_result[0] if agg_result else {"metadata": [], "data": []}
    total = facet_doc["metadata"][0]["total"] if facet_doc["metadata"] else 0

    items: List[FilteredDocumentItem] = []
    for doc in facet_doc["data"]:
        extraction_doc = doc.get("extraction_doc")
        items.append(
            FilteredDocumentItem(
                document_id=str(doc["_id"]),
                filename=doc["filename"],
                file_type=doc["file_type"],
                status=doc["status"],
                created_at=doc.get("created_at"),
                invoice_data=(
                    extraction_doc.get("invoice_data") if extraction_doc else None
                ),
            )
        )

    return FilterSearchResponse(
        total=total,
        limit=limit,
        skip=skip,
        results=items,
    )


@router.post("/semantic", response_model=SemanticSearchResponse)
async def semantic_search(req: SemanticSearchRequest) -> SemanticSearchResponse:
    """Perform cosine-similarity semantic search over stored document chunk embeddings."""
    db = get_database()
    cursor = db["document_chunks"].find(
        {"embedding": {"$exists": True, "$ne": None, "$type": "array"}},
        {"document_id": 1, "chunk_index": 1, "text": 1, "embedding": 1},
    )
    chunks = await cursor.to_list(length=None)

    if not chunks:
        return SemanticSearchResponse(
            query=req.query,
            top_k=req.top_k,
            min_score=req.min_score,
            total=0,
            results=[],
        )

    try:
        query_embedding = await asyncio.to_thread(generate_embedding, req.query)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    query_dim = len(query_embedding)
    grouped_matches: Dict[str, List[MatchedChunk]] = defaultdict(list)
    for chunk in chunks:
        chunk_embedding = chunk.get("embedding")
        if not isinstance(chunk_embedding, list) or len(chunk_embedding) != query_dim:
            continue
        score = cosine_similarity(query_embedding, chunk_embedding)
        if score >= req.min_score:
            grouped_matches[str(chunk["document_id"])].append(
                MatchedChunk(
                    chunk_index=chunk["chunk_index"],
                    text=chunk["text"],
                    score=round(score, 4),
                )
            )

    if not grouped_matches:
        return SemanticSearchResponse(
            query=req.query,
            top_k=req.top_k,
            min_score=req.min_score,
            total=0,
            results=[],
        )

    ranked_doc_ids = sorted(
        grouped_matches.keys(),
        key=lambda doc_id: max(c.score for c in grouped_matches[doc_id]),
        reverse=True,
    )[: req.top_k]

    doc_oids = [ObjectId(doc_id) for doc_id in ranked_doc_ids]

    docs_list = await db["documents"].find({"_id": {"$in": doc_oids}}).to_list(length=None)
    docs_by_id = {str(doc["_id"]): doc for doc in docs_list}

    extractions_list = (
        await db["extractions"].find({"document_id": {"$in": doc_oids}}).to_list(length=None)
    )
    extractions_by_doc_id = {
        str(ext["document_id"]): ext.get("invoice_data") for ext in extractions_list
    }

    results: List[SemanticDocumentResult] = []
    for doc_id in ranked_doc_ids:
        doc = docs_by_id.get(doc_id)
        if doc is None:
            continue
        sorted_chunks = sorted(
            grouped_matches[doc_id],
            key=lambda item: item.score,
            reverse=True,
        )
        results.append(
            SemanticDocumentResult(
                document_id=doc_id,
                filename=doc["filename"],
                file_type=doc["file_type"],
                status=doc["status"],
                max_score=sorted_chunks[0].score,
                matched_chunks=sorted_chunks,
                invoice_data=extractions_by_doc_id.get(doc_id),
            )
        )

    return SemanticSearchResponse(
        query=req.query,
        top_k=req.top_k,
        min_score=req.min_score,
        total=len(results),
        results=results,
    )
