# Data Storage & Queue Specifications

## MongoDB Collections
1. `documents`:
  - `_id`: ObjectId
  - `filename`: string
  - `file_type`: string
  - `file_path`: string
  - `status`: "PENDING" | "PROCESSING" | "COMPLETED" | "FAILED" | "REQUIRES_REVIEW"
  - `created_at`: datetime
2. `extractions`:
  - `document_id`: ObjectId
  - `invoice_data`: Object matching extraction schema
  - `is_manually_corrected`: boolean (default false)
  - `extracted_at`: datetime
3. `validation_logs`:
  - `document_id`: ObjectId
  - `errors`: Array of strings
  - `warnings`: Array of strings
  - `passed`: boolean
4. `document_chunks`:
  - `document_id`: ObjectId
  - `chunk_index`: int
  - `text`: string
  - `embedding`: Array of floats (384-dim for all-MiniLM-L6-v2)

## Redis Roles
- Celery Task Queue Broker (`redis://localhost:6379/0`)
- Celery Result Backend (`redis://localhost:6379/1`)
- Transient Real-Time Job Progress (`doc:status:{doc_id}`)