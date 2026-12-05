import logging
import threading
from typing import List, Optional

import numpy as np
from fastapi import HTTPException, status
from sentence_transformers import SentenceTransformer

logger = logging.getLogger(__name__)

EMBEDDING_MODEL_NAME = "all-MiniLM-L6-v2"

_model_lock = threading.Lock()
_model: Optional[SentenceTransformer] = None


def _get_model() -> SentenceTransformer:
    """Lazy-load and cache the SentenceTransformer embedding model."""
    global _model
    if _model is None:
        with _model_lock:
            if _model is None:
                try:
                    logger.info("Loading embedding model '%s'...", EMBEDDING_MODEL_NAME)
                    _model = SentenceTransformer(EMBEDDING_MODEL_NAME)
                    logger.info("Loaded embedding model '%s'.", EMBEDDING_MODEL_NAME)
                except Exception as exc:
                    logger.error(
                        "Failed to load embedding model '%s': %s",
                        EMBEDDING_MODEL_NAME,
                        exc,
                    )
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail="Embedding model unavailable",
                    ) from exc
    return _model


def generate_embedding(text: str) -> List[float]:
    """Generate a normalized 384-dimensional embedding vector for the given text."""
    if not text or not text.strip():
        raise ValueError("Cannot generate embedding for empty text.")

    try:
        model = _get_model()
        vector = model.encode(text, normalize_embeddings=True)
        return [float(x) for x in vector.tolist()]
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Embedding generation failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Embedding model unavailable",
        ) from exc


def cosine_similarity(vec_a: List[float], vec_b: List[float]) -> float:
    """Compute cosine similarity between two equal-length float vectors."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0

    try:
        a = np.asarray(vec_a, dtype=np.float32)
        b = np.asarray(vec_b, dtype=np.float32)
        norm_a = float(np.linalg.norm(a))
        norm_b = float(np.linalg.norm(b))
        if norm_a == 0.0 or norm_b == 0.0:
            return 0.0
        return float(np.dot(a, b) / (norm_a * norm_b))
    except Exception as exc:
        logger.warning("Failed to compute cosine similarity: %s", exc)
        return 0.0
