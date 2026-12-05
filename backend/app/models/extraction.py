from typing import List, Optional

from pydantic import BaseModel, Field


class LineItem(BaseModel):
    """Structured line item extracted from an invoice."""

    description: str = Field(
        ...,
        description=(
            "Item or service description. Set to null if not explicitly present in "
            "the document. Never guess or hallucinate."
        ),
    )
    quantity: Optional[float] = Field(
        default=None,
        description=(
            "Quantity of the item. Set to null if not explicitly present in the "
            "document. Never guess or hallucinate."
        ),
    )
    unit_price: Optional[float] = Field(
        default=None,
        description=(
            "Unit price of the item. Set to null if not explicitly present in the "
            "document. Never guess or hallucinate."
        ),
    )
    amount: float = Field(
        ...,
        description=(
            "Line item total amount. Set to null if not explicitly present in the "
            "document. Never guess or hallucinate."
        ),
    )


class InvoiceExtraction(BaseModel):
    """Structured invoice payload extracted by the LLM with zero-hallucination constraints."""

    invoice_number: Optional[str] = Field(
        default=None,
        description=(
            "Invoice identifier string. Set to null if not explicitly present in the "
            "document. Never guess or hallucinate."
        ),
    )
    invoice_date: Optional[str] = Field(
        default=None,
        description=(
            "Invoice issue date in ISO 8601 format (YYYY-MM-DD). Set to null if not "
            "explicitly present in the document. Never guess or hallucinate."
        ),
    )
    supplier_name: Optional[str] = Field(
        default=None,
        description=(
            "Name of the supplier or vendor issuing the invoice. Set to null if not "
            "explicitly present in the document. Never guess or hallucinate."
        ),
    )
    customer_name: Optional[str] = Field(
        default=None,
        description=(
            "Name of the billed customer or recipient. Set to null if not explicitly "
            "present in the document. Never guess or hallucinate."
        ),
    )
    subtotal: Optional[float] = Field(
        default=None,
        description=(
            "Pre-tax subtotal amount. Set to null if not explicitly present in the "
            "document. Never guess or hallucinate."
        ),
    )
    tax: Optional[float] = Field(
        default=None,
        description=(
            "Tax amount. Set to null if not explicitly present in the document. "
            "Never guess or hallucinate."
        ),
    )
    total: float = Field(
        ...,
        description=(
            "Final total invoice amount. Set to null if not explicitly present in the "
            "document. Never guess or hallucinate."
        ),
    )
    currency: str = Field(
        default="USD",
        description=(
            "Three-letter ISO currency code (defaults to USD if unspecified). "
            "Set to null if not explicitly present in the document. Never guess or hallucinate."
        ),
    )
    line_items: List[LineItem] = Field(
        default_factory=list,
        description=(
            "List of invoice line items. Set to empty list if none are explicitly "
            "present in the document. Never guess or hallucinate."
        ),
    )


class InvoiceCorrectionRequest(BaseModel):
    """Partial or full manual correction payload for an extracted invoice."""

    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    supplier_name: Optional[str] = None
    customer_name: Optional[str] = None
    subtotal: Optional[float] = None
    tax: Optional[float] = None
    total: Optional[float] = None
    currency: Optional[str] = None
    line_items: Optional[List[LineItem]] = None
