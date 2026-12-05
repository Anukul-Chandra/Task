import logging
import os
import platform
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

import cv2
import numpy as np
import pdfplumber
import pytesseract
from dotenv import load_dotenv

from app.services.file_router import CorruptFileException

load_dotenv()

logger = logging.getLogger(__name__)

_TESSERACT_MISSING_MSG = (
    "Tesseract executable not found in system PATH or standard install paths "
    "(including AppData/Local and Program Files). Please set TESSERACT_PATH in "
    "your environment or install Tesseract OCR."
)


def get_tesseract_binary_path() -> Optional[str]:
    """Discover the Tesseract OCR executable across PATH and standard Windows locations."""
    configured_cmd = pytesseract.pytesseract.tesseract_cmd
    if configured_cmd:
        resolved_configured = shutil.which(configured_cmd)
        if resolved_configured:
            return resolved_configured
        configured_path = Path(configured_cmd)
        if configured_path.exists() and configured_path.is_file():
            return str(configured_path)

    which_path = shutil.which("tesseract")
    if which_path:
        return which_path

    if platform.system() == "Windows":
        candidates: List[Path] = []
        env_path = os.getenv("TESSERACT_PATH")
        if env_path:
            candidates.append(Path(env_path))

        candidates.extend(
            [
                Path.home()
                / "AppData"
                / "Local"
                / "Tesseract-OCR"
                / "tesseract.exe",
                Path.home()
                / "AppData"
                / "Local"
                / "Programs"
                / "Tesseract-OCR"
                / "tesseract.exe",
                Path(os.environ.get("ProgramFiles", "C:\\Program Files"))
                / "Tesseract-OCR"
                / "tesseract.exe",
                Path(os.environ.get("ProgramFiles(x86)", "C:\\Program Files (x86)"))
                / "Tesseract-OCR"
                / "tesseract.exe",
            ]
        )

        for candidate in candidates:
            if candidate.exists() and candidate.is_file():
                matched_path = str(candidate)
                pytesseract.pytesseract.tesseract_cmd = matched_path
                logger.info(f"Tesseract OCR executable configured at: {matched_path}")
                return matched_path

    return None


def _ensure_tesseract_configured() -> str:
    """Resolve and configure pytesseract's tesseract_cmd, raising RuntimeError if absent."""
    matched_path = get_tesseract_binary_path()
    if not matched_path:
        logger.error(_TESSERACT_MISSING_MSG)
        raise RuntimeError(_TESSERACT_MISSING_MSG)

    pytesseract.pytesseract.tesseract_cmd = str(matched_path)
    logger.info(f"Tesseract OCR executable configured at: {matched_path}")
    return matched_path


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
    _ensure_tesseract_configured()

    image = cv2.imread(file_path)
    if image is None:
        raise CorruptFileException(f"Unable to read image for OCR: {file_path}")

    processed = preprocess_image_for_ocr(image)
    try:
        text = pytesseract.image_to_string(processed).strip()
    except pytesseract.TesseractNotFoundError as exc:
        logger.error("Tesseract binary not found during image OCR: %s", exc)
        raise RuntimeError(_TESSERACT_MISSING_MSG) from exc

    return {
        "total_pages": 1,
        "full_text": text,
        "pages": [{"page_number": 1, "text": text}],
    }


def ocr_scanned_pdf(file_path: str, dpi: int = 300) -> Dict[str, Any]:
    """Render scanned PDF pages to images, preprocess with OpenCV, and run pytesseract OCR."""
    _ensure_tesseract_configured()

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
    except pytesseract.TesseractNotFoundError as exc:
        logger.error("Tesseract binary not found during PDF OCR: %s", exc)
        raise RuntimeError(_TESSERACT_MISSING_MSG) from exc
    except Exception as exc:
        logger.error("OCR failed for scanned PDF '%s': %s", file_path, exc)
        raise CorruptFileException(f"Failed to OCR scanned PDF: {exc}") from exc

    return {
        "total_pages": len(pages_data),
        "full_text": "\n\n".join(part for part in full_text_parts if part),
        "pages": pages_data,
    }
