import logging
from typing import Any, Dict, List

from bson import ObjectId
from pymongo.database import Database

from app.models.extraction import InvoiceExtraction

logger = logging.getLogger(__name__)

MATH_TOLERANCE = 0.05


def validate_invoice(
    extracted: InvoiceExtraction,
    db_sync: Database,
    current_doc_id: str,
) -> Dict[str, Any]:
    """Run deterministic math, completeness, and deduplication checks on an invoice."""
    errors: List[str] = []
    warnings: List[str] = []
    checks_performed: Dict[str, Any] = {}

    # a. Line-items sum check
    if extracted.subtotal is not None and extracted.line_items:
        items_sum = sum(item.amount for item in extracted.line_items)
        diff = abs(items_sum - extracted.subtotal)
        if diff > MATH_TOLERANCE:
            errors.append(
                f"Line items sum ({items_sum:.2f}) does not match subtotal "
                f"({extracted.subtotal:.2f}); difference is {diff:.2f}."
            )
            checks_performed["line_items_sum_check"] = False
        else:
            checks_performed["line_items_sum_check"] = True
    else:
        checks_performed["line_items_sum_check"] = "skipped"
        if extracted.line_items and extracted.subtotal is None:
            warnings.append("Line items are present but subtotal is missing; sum check skipped.")

    # b. Tax addition check
    if extracted.subtotal is not None and extracted.total is not None:
        expected_total = (extracted.subtotal or 0.0) + (extracted.tax or 0.0)
        diff = abs(expected_total - extracted.total)
        if diff > MATH_TOLERANCE:
            errors.append(
                f"Subtotal + tax ({expected_total:.2f}) does not match total "
                f"({extracted.total:.2f}); difference is {diff:.2f}."
            )
            checks_performed["tax_addition_check"] = False
        else:
            checks_performed["tax_addition_check"] = True
    else:
        checks_performed["tax_addition_check"] = "skipped"
        if extracted.subtotal is None:
            warnings.append("Subtotal is missing; tax addition check skipped.")

    # c. Completeness check
    completeness_errors: List[str] = []
    if not extracted.invoice_number or not extracted.invoice_number.strip():
        completeness_errors.append("Missing mandatory field: invoice_number.")
    if not extracted.invoice_date or not extracted.invoice_date.strip():
        completeness_errors.append("Missing mandatory field: invoice_date.")
    if extracted.total is None or extracted.total <= 0.0:
        completeness_errors.append("Invalid or missing mandatory field: total must be > 0.0.")

    if completeness_errors:
        errors.extend(completeness_errors)
        checks_performed["completeness_check"] = False
    else:
        checks_performed["completeness_check"] = True

    # d. Duplicate check
    if (
        extracted.supplier_name
        and extracted.supplier_name.strip()
        and extracted.invoice_number
        and extracted.invoice_number.strip()
    ):
        existing = db_sync["extractions"].find_one(
            {
                "document_id": {"$ne": ObjectId(current_doc_id)},
                "$or": [
                    {
                        "invoice_data.supplier_name": extracted.supplier_name,
                        "invoice_data.invoice_number": extracted.invoice_number,
                    },
                    {
                        "supplier_name": extracted.supplier_name,
                        "invoice_number": extracted.invoice_number,
                    },
                ],
            }
        )
        if existing is not None:
            errors.append(
                f"Duplicate invoice detected for supplier '{extracted.supplier_name}' "
                f"and invoice_number '{extracted.invoice_number}' "
                f"(existing document_id={existing['document_id']})."
            )
            checks_performed["duplicate_check"] = False
        else:
            checks_performed["duplicate_check"] = True
    else:
        checks_performed["duplicate_check"] = "skipped"
        if not extracted.supplier_name or not extracted.supplier_name.strip():
            warnings.append("Supplier name is missing; duplicate invoice check skipped.")

    is_valid = len(errors) == 0
    requires_review = not is_valid

    logger.info(
        "Validation for document '%s': is_valid=%s, requires_review=%s, errors=%d, warnings=%d.",
        current_doc_id,
        is_valid,
        requires_review,
        len(errors),
        len(warnings),
    )

    return {
        "is_valid": is_valid,
        "requires_review": requires_review,
        "errors": errors,
        "warnings": warnings,
        "checks_performed": checks_performed,
    }
