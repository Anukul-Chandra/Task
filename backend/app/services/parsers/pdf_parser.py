import logging
from typing import Any, Dict, List

import pdfplumber

from app.services.file_router import CorruptFileException

logger = logging.getLogger(__name__)


def parse_digital_pdf(file_path: str) -> Dict[str, Any]:
    """Extract raw text and page-by-page metadata from a digital PDF using pdfplumber."""
    pages_data: List[Dict[str, Any]] = []
    full_text_parts: List[str] = []

    try:
        with pdfplumber.open(file_path) as pdf:
            total_pages = len(pdf.pages)
            logger.info("Parsing digital PDF '%s' (%d pages).", file_path, total_pages)

            for idx, page in enumerate(pdf.pages, start=1):
                raw_text = page.extract_text() or ""
                cleaned_text = raw_text.strip()
                full_text_parts.append(cleaned_text)

                pages_data.append(
                    {
                        "page_number": idx,
                        "text": cleaned_text,
                        "char_count": len(cleaned_text),
                        "width": float(page.width),
                        "height": float(page.height),
                    }
                )
    except Exception as exc:
        logger.error("Failed to parse digital PDF '%s': %s", file_path, exc)
        raise CorruptFileException(f"Failed to parse digital PDF: {exc}") from exc

    return {
        "total_pages": len(pages_data),
        "full_text": "\n\n".join(part for part in full_text_parts if part),
        "pages": pages_data,
    }
