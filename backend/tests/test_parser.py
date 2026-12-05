from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest
from PIL import Image, ImageDraw

from app.models.document import DocumentType
from app.services.file_router import CorruptFileException, detect_file_type
from app.services.parsers.ocr_parser import ocr_image
from app.services.parsers.pdf_parser import parse_digital_pdf
from app.services.parsers.spreadsheet_parser import parse_spreadsheet


def _create_minimal_pdf(path: Path, text: str) -> None:
    """Create a valid single-page PDF containing the provided text."""
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1")

    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream)} >> stream\n".encode("latin-1")
        + stream
        + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]

    pdf_bytes = bytearray(b"%PDF-1.4\n")
    offsets = []
    for obj in objects:
        offsets.append(len(pdf_bytes))
        pdf_bytes.extend(obj)

    xref_pos = len(pdf_bytes)
    pdf_bytes.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for offset in offsets:
        pdf_bytes.extend(f"{offset:010d} 00000 n \n".encode("latin-1"))

    pdf_bytes.extend(
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "latin-1"
        )
    )
    path.write_bytes(bytes(pdf_bytes))


def test_digital_pdf_detection_and_parsing(tmp_path: Path) -> None:
    pdf_file = tmp_path / "digital_invoice.pdf"
    long_text = "INVOICE #INV-1001 Supplier: Acme Corp Subtotal: 100.00 Total: 110.00"
    _create_minimal_pdf(pdf_file, long_text)

    detected = detect_file_type(str(pdf_file), pdf_file.name)
    assert detected == DocumentType.PDF_DIGITAL

    parsed = parse_digital_pdf(str(pdf_file))
    assert parsed["total_pages"] == 1
    assert "INV-1001" in parsed["full_text"]
    assert parsed["pages"][0]["char_count"] >= 30


def test_scanned_pdf_ocr_fallback_classification(tmp_path: Path) -> None:
    pdf_file = tmp_path / "scanned_invoice.pdf"
    _create_minimal_pdf(pdf_file, "Hi")

    detected = detect_file_type(str(pdf_file), pdf_file.name)
    assert detected == DocumentType.PDF_SCANNED


def test_corrupted_pdf_raises_corrupt_file_exception(tmp_path: Path) -> None:
    corrupt_pdf = tmp_path / "corrupt.pdf"
    corrupt_pdf.write_bytes(b"not-a-valid-pdf-header-12345")

    with pytest.raises(CorruptFileException):
        detect_file_type(str(corrupt_pdf), corrupt_pdf.name)


def test_empty_file_raises_corrupt_file_exception(tmp_path: Path) -> None:
    empty_file = tmp_path / "empty.pdf"
    empty_file.write_bytes(b"")

    with pytest.raises(CorruptFileException):
        detect_file_type(str(empty_file), empty_file.name)


def test_image_detection_and_ocr_parsing(tmp_path: Path) -> None:
    img_path = tmp_path / "receipt.png"
    img = Image.new("RGB", (300, 100), color="white")
    draw = ImageDraw.Draw(img)
    draw.text((20, 40), "INVOICE 999", fill="black")
    img.save(img_path)

    detected = detect_file_type(str(img_path), img_path.name)
    assert detected == DocumentType.IMAGE

    with (
        patch("app.services.parsers.ocr_parser._ensure_tesseract_configured", return_value="tesseract"),
        patch("app.services.parsers.ocr_parser.pytesseract.image_to_string", return_value="INVOICE 999"),
    ):
        parsed = ocr_image(str(img_path))

    assert parsed["total_pages"] == 1
    assert parsed["full_text"] == "INVOICE 999"


def test_corrupted_image_raises_corrupt_file_exception(tmp_path: Path) -> None:
    bad_img = tmp_path / "bad.png"
    bad_img.write_bytes(b"corrupted-png-bytes")

    with pytest.raises(CorruptFileException):
        detect_file_type(str(bad_img), bad_img.name)


def test_csv_and_xlsx_parsing(tmp_path: Path) -> None:
    csv_path = tmp_path / "invoice.csv"
    df = pd.DataFrame(
        [
            {"description": "Widget A", "quantity": 2, "unit_price": 50.0, "amount": 100.0},
            {"description": "Widget B", "quantity": 1, "unit_price": 25.0, "amount": 25.0},
        ]
    )
    df.to_csv(csv_path, index=False)

    assert detect_file_type(str(csv_path), csv_path.name) == DocumentType.SPREADSHEET
    csv_parsed = parse_spreadsheet(str(csv_path))
    assert csv_parsed["total_sheets"] == 1
    assert "Widget A" in csv_parsed["full_text"]
    assert csv_parsed["sheets"][0]["row_count"] == 2

    xlsx_path = tmp_path / "invoice.xlsx"
    with pd.ExcelWriter(xlsx_path, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Items", index=False)

    assert detect_file_type(str(xlsx_path), xlsx_path.name) == DocumentType.SPREADSHEET
    xlsx_parsed = parse_spreadsheet(str(xlsx_path))
    assert xlsx_parsed["total_sheets"] == 1
    assert xlsx_parsed["sheets"][0]["sheet_name"] == "Items"
    assert "Widget B" in xlsx_parsed["full_text"]
