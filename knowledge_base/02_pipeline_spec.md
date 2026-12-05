# Document Processing, Extraction & Validation Specifications

## Task 1: Ingestion & Routing
- Handled Formats: PDF, JPG, PNG, TIFF, XLSX, XLS, CSV.
- PDF Classification: Inspect page text density. If average text < 30 characters per page, trigger OCR pipeline.
- OCR Pipeline: `pdf2image` -> grayscale/deskew -> `pytesseract`.
- Spreadsheets: Read all sheets, convert tabular rows to structured JSON/markdown chunks.
- Error Handling: Corrupted files or password-protected docs must immediately flag status as `FAILED` with descriptive error payload.

## Task 2: AI Extraction Schema
Extracted JSON fields:
- `invoice_number`: string or null
- `invoice_date`: ISO 8601 string or null
- `supplier_name`: string or null
- `customer_name`: string or null
- `subtotal`: float or null
- `tax`: float or null
- `total`: float (mandatory)
- `currency`: string (default USD)
- `line_items`: Array of objects (`description`, `quantity`, `unit_price`, `amount`)
Rule: Never hallucinate or infer missing numbers. If absent, set null.

## Task 3: Validation Rules Engine
Code-level checks (Post-Extraction):
1. Math Check: `abs(sum(line_item.amount) - subtotal) <= 0.05`
2. Tax Check: `abs((subtotal + tax) - total) <= 0.05`
3. Mandatory Fields: If `invoice_number`, `invoice_date`, or `total` is missing -> flag as `REQUIRES_REVIEW`.
4. Deduplication: Check if `(supplier_name, invoice_number)` already exists in DB.