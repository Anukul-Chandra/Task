import logging
from typing import Any, Dict, List

import cv2
import numpy as np
import pdfplumber
import pytesseract

from app.services.file_router import CorruptFileException

logger = logging.getLogger(__name__)


def preprocess_image_for_ocr(image: np.ndarray) -> np.ndarray:
    """Convert image to grayscale and apply adaptive thresholding for OCR."""
    if len(image.shape) == 3:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    else:
        gray = image

    blurred = cv2.GaussianBlur(gray, (3, 3), 0)
    thresholded = cv2.adaptiveThreshold(
        blurred,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        11,
        2,
    )
    return thresholded


def ocr_image(file_path: str) -> Dict[str, Any]:
    """Run OpenCV preprocessing and pytesseract OCR on a single image file."""
    image = cv2.imread(file_path)
    if image is None:
        raise CorruptFileException(f"Unable to read image for OCR: {file_path}")

    processed = preprocess_image_for_ocr(image)
    text = pytesseract.image_to_string(processed).strip()

    return {
        "total_pages": 1,
        "full_text": text,
        "pages": [{"page_number": 1, "text": text}],
    }


def ocr_scanned_pdf(file_path: str, dpi: int = 300) -> Dict[str, Any]:
    """Render scanned PDF pages to images, preprocess with OpenCV, and run pytesseract OCR."""
    pages_data: List[Dict[str, Any]] = []
    full_text_parts: List[str] = []

    try:
        with pdfplumber.open(file_path) as pdf:
            for idx, page in enumerate(pdf.pages, start=1):
                pil_image = page.to_image(resolution=dpi).original
                rgb_array = np.array(pil_image)
                bgr_array = cv2.cvtColor(rgb_array, cv2.COLOR_RGB2BGR)
                processed = preprocess_image_for_ocr(bgr_array)
                text = pytesseract.image_to_string(processed).strip()

                full_text_parts.append(text)
                pages_data.append({"page_number": idx, "text": text})
    except Exception as exc:
        logger.error("OCR failed for scanned PDF '%s': %s", file_path, exc)
        raise CorruptFileException(f"Failed to OCR scanned PDF: {exc}") from exc

    return {
        "total_pages": len(pages_data),
        "full_text": "\n\n".join(part for part in full_text_parts if part),
        "pages": pages_data,
    }
