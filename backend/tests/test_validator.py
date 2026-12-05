from bson import ObjectId

from app.models.extraction import InvoiceExtraction, LineItem
from app.services.validator import validate_invoice
from tests.conftest import FakeAsyncDatabase, FakeSyncDatabase


def _make_valid_invoice() -> InvoiceExtraction:
    return InvoiceExtraction(
        invoice_number="INV-2026-001",
        invoice_date="2026-05-01",
        supplier_name="Acme Supplies Ltd",
        customer_name="Global Corp",
        subtotal=150.00,
        tax=15.00,
        total=165.00,
        currency="USD",
        line_items=[
            LineItem(description="Item A", quantity=1, unit_price=100.0, amount=100.0),
            LineItem(description="Item B", quantity=2, unit_price=25.0, amount=50.0),
        ],
    )


def test_validator_passes_valid_invoice_within_tolerance() -> None:
    db_sync = FakeSyncDatabase(FakeAsyncDatabase())
    doc_id = str(ObjectId())
    invoice = _make_valid_invoice()
    # Within 0.05 tolerance
    invoice.total = 165.03

    report = validate_invoice(invoice, db_sync, doc_id)  # type: ignore[arg-type]
    assert report["is_valid"] is True
    assert report["requires_review"] is False
    assert report["errors"] == []
    assert report["checks_performed"]["line_items_sum_check"] is True
    assert report["checks_performed"]["tax_addition_check"] is True
    assert report["checks_performed"]["completeness_check"] is True
    assert report["checks_performed"]["duplicate_check"] is True


def test_validator_flags_line_items_sum_mismatch() -> None:
    db_sync = FakeSyncDatabase(FakeAsyncDatabase())
    doc_id = str(ObjectId())
    invoice = _make_valid_invoice()
    invoice.subtotal = 200.00  # line items sum is 150.00
    invoice.total = 215.00

    report = validate_invoice(invoice, db_sync, doc_id)  # type: ignore[arg-type]
    assert report["is_valid"] is False
    assert report["requires_review"] is True
    assert report["checks_performed"]["line_items_sum_check"] is False
    assert any("Line items sum" in err for err in report["errors"])


def test_validator_flags_tax_addition_mismatch() -> None:
    db_sync = FakeSyncDatabase(FakeAsyncDatabase())
    doc_id = str(ObjectId())
    invoice = _make_valid_invoice()
    invoice.total = 175.00  # subtotal 150 + tax 15 = 165 != 175

    report = validate_invoice(invoice, db_sync, doc_id)  # type: ignore[arg-type]
    assert report["is_valid"] is False
    assert report["requires_review"] is True
    assert report["checks_performed"]["tax_addition_check"] is False
    assert any("Subtotal + tax" in err for err in report["errors"])


def test_validator_flags_completeness_failures() -> None:
    db_sync = FakeSyncDatabase(FakeAsyncDatabase())
    doc_id = str(ObjectId())
    invoice = InvoiceExtraction(
        invoice_number=None,
        invoice_date="",
        supplier_name="Acme Supplies Ltd",
        subtotal=None,
        tax=None,
        total=0.0,
        line_items=[],
    )

    report = validate_invoice(invoice, db_sync, doc_id)  # type: ignore[arg-type]
    assert report["is_valid"] is False
    assert report["requires_review"] is True
    assert report["checks_performed"]["completeness_check"] is False
    assert len(report["errors"]) == 3


def test_validator_detects_duplicate_invoice() -> None:
    async_db = FakeAsyncDatabase()
    existing_doc_id = ObjectId()
    new_doc_id = str(ObjectId())

    async_db["extractions"].docs.append(
        {
            "_id": ObjectId(),
            "document_id": existing_doc_id,
            "invoice_data": {
                "supplier_name": "Acme Supplies Ltd",
                "invoice_number": "INV-2026-001",
            },
        }
    )

    db_sync = FakeSyncDatabase(async_db)
    invoice = _make_valid_invoice()

    report = validate_invoice(invoice, db_sync, new_doc_id)  # type: ignore[arg-type]
    assert report["is_valid"] is False
    assert report["requires_review"] is True
    assert report["checks_performed"]["duplicate_check"] is False
    assert any("Duplicate invoice detected" in err for err in report["errors"])

    # Same document_id should not flag itself as duplicate
    self_report = validate_invoice(invoice, db_sync, str(existing_doc_id))  # type: ignore[arg-type]
    assert self_report["checks_performed"]["duplicate_check"] is True
