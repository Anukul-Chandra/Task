import logging
import mimetypes
from pathlib import Path
from typing import Optional

import openpyxl
import pandas as pd
from PIL import Image, UnidentifiedImageError
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.models.document import DocumentType

logger = logging.getLogger(__name__)

try:
    import magic  # type: ignore[import-untyped]
except ImportError:
    magic = None  # type: ignore[assignment]

PDF_MIN_CHARS_PER_PAGE = 30

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".tiff", ".tif"}
SPREADSHEET_EXTENSIONS = {".xlsx", ".xls", ".csv"}
PDF_EXTENSIONS = {".pdf"}

IMAGE_MIMES = {"image/jpeg", "image/png", "image/tiff"}
SPREADSHEET_MIMES = {
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.ms-excel",
    "text/csv",
    "application/csv",
}
PDF_MIMES = {"application/pdf"}


class CorruptFileException(Exception):
    """Raised when an uploaded file is corrupted, unreadable, or password-protected."""


def _detect_mime_type(file_path: str, filename: str) -> Optional[str]:
    """Detect MIME type using python-magic with mimetypes fallback."""
    if magic is not None:
        try:
            detected = magic.from_file(file_path, mime=True)
            if isinstance(detected, str) and detected:
                return detected.lower()
        except Exception as exc:
            logger.warning("python-magic MIME detection failed for '%s': %s", filename, exc)

    guessed, _ = mimetypes.guess_type(filename)
    return guessed.lower() if guessed else None


def _inspect_pdf(file_path: str) -> DocumentType:
    """Validate PDF readability/encryption and classify via character density."""
    try:
        reader = PdfReader(file_path)
    except PdfReadError as exc:
        raise CorruptFileException(f"Corrupted or unreadable PDF file: {exc}") from exc
    except Exception as exc:
        raise CorruptFileException(f"Failed to open PDF file: {exc}") from exc

    if reader.is_encrypted:
        raise CorruptFileException("PDF file is password-protected or encrypted.")

    try:
        num_pages = len(reader.pages)
    except Exception as exc:
        raise CorruptFileException(f"Corrupted PDF page structure: {exc}") from exc

    if num_pages == 0:
        raise CorruptFileException("PDF file contains zero pages.")

    total_chars = 0
    for page_idx, page in enumerate(reader.pages):
        try:
            text = page.extract_text() or ""
            total_chars += len(text.strip())
        except Exception as exc:
            raise CorruptFileException(
                f"Failed to extract text from PDF page {page_idx + 1}: {exc}"
            ) from exc

    avg_chars_per_page = total_chars / num_pages
    logger.info(
        "PDF '%s': %d pages, %.2f avg chars/page.",
        file_path,
        num_pages,
        avg_chars_per_page,
    )

    if avg_chars_per_page < PDF_MIN_CHARS_PER_PAGE:
        return DocumentType.PDF_SCANNED
    return DocumentType.PDF_DIGITAL


def _validate_image(file_path: str) -> None:
    """Verify that an image file is intact and readable."""
    try:
        with Image.open(file_path) as img:
            img.verify()
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise CorruptFileException(f"Corrupted or unsupported image file: {exc}") from exc
    except Exception as exc:
        raise CorruptFileException(f"Failed to validate image file: {exc}") from exc


def _validate_spreadsheet(file_path: str, ext: str) -> None:
    """Verify that a spreadsheet (XLSX, XLS, CSV) is readable and not encrypted."""
    try:
        if ext == ".csv":
            pd.read_csv(file_path, nrows=5)
        elif ext == ".xlsx":
            wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
            wb.close()
        elif ext == ".xls":
            excel = pd.ExcelFile(file_path)
            excel.close()
    except Exception as exc:
        raise CorruptFileException(
            f"Corrupted or password-protected spreadsheet file: {exc}"
        ) from exc


def detect_file_type(file_path: str, filename: str) -> DocumentType:
    """Inspect file extension, MIME type, and content integrity to classify a document."""
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        raise CorruptFileException(f"File does not exist at path: {file_path}")

    if path.stat().st_size == 0:
        raise CorruptFileException("Uploaded file is empty (0 bytes).")

    ext = Path(filename).suffix.lower()
    mime_type = _detect_mime_type(file_path, filename)
    logger.info("Routing file '%s' (ext=%s, mime=%s).", filename, ext, mime_type)

    if ext in PDF_EXTENSIONS or mime_type in PDF_MIMES:
        return _inspect_pdf(file_path)

    if ext in IMAGE_EXTENSIONS or mime_type in IMAGE_MIMES:
        _validate_image(file_path)
        return DocumentType.IMAGE

    if ext in SPREADSHEET_EXTENSIONS or mime_type in SPREADSHEET_MIMES:
        resolved_ext = ext if ext in SPREADSHEET_EXTENSIONS else ".csv"
        _validate_spreadsheet(file_path, resolved_ext)
        return DocumentType.SPREADSHEET

    logger.warning("Unknown file type for '%s' (ext=%s, mime=%s).", filename, ext, mime_type)
    return DocumentType.UNKNOWN
