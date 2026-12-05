# Pipeline Evaluation Report

- **Dataset Size:** 16 synthetic invoices (CSV & PNG)
- **Extraction Mode:** Deterministic Parser + Offline Benchmark
- **Average Processing Latency:** 0.0033 s/document

## Document Outcome Distribution
| Outcome | Count | Rate (%) |
| --- | ---: | ---: |
| `COMPLETED` | 13 | 81.2% |
| `REQUIRES_REVIEW` | 3 | 18.8% |
| `FAILED` | 0 | 0.0% |

## Field-Level Extraction Accuracy
| Field | Exact Matches | Accuracy (%) |
| --- | ---: | ---: |
| `supplier_name` | 16/16 | 100.0% |
| `invoice_number` | 16/16 | 100.0% |
| `invoice_date` | 16/16 | 100.0% |
| `subtotal` | 16/16 | 100.0% |
| `tax` | 16/16 | 100.0% |
| `total` | 16/16 | 100.0% |
