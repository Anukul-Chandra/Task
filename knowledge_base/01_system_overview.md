# System Overview & Architecture

## Scenario & Core Mission
An enterprise-grade document intelligence system that handles multi-format business documents (digital/scanned PDFs up to ~1000 pages, images, Excel sheets, CSVs). Automates text extraction, structured invoice data extraction, mathematical/business validation, cross-verification, and semantic/keyword search.

## High-Level Pipeline
1. Ingestion: Accepts uploads, inspects MIME/format, registers document in MongoDB.
2. Background Queue: Dispatches tasks to Redis/Celery worker to avoid request timeouts.
3. Extraction Worker:
  - Digital PDF: `pdfplumber` text extraction.
  - Scanned PDF / Image: OCR fallback (`pytesseract` / OpenCV preprocessing).
  - Spreadsheet: `pandas` / `openpyxl` table parsing.
4. AI Information Extraction: Pydantic v2 structured schemas via LLM (strict zero-hallucination policy; missing fields returned as null).
5. Deterministic Validation: Code-level rule engine to check line-item math, duplicate invoice numbers, and missing mandatory values.
6. Vector & Chunking: Embed raw text into chunks for semantic search.
7. Frontend: Next.js dashboard for upload, queue progress, side-by-side verification, and search.