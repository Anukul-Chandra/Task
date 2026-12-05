import json
import logging

from groq import Groq
from pydantic import ValidationError

from app.core.config import settings
from app.models.extraction import InvoiceExtraction

logger = logging.getLogger(__name__)


def _build_system_prompt() -> str:
    """Build the system prompt embedding the Pydantic JSON schema and zero-hallucination rules."""
    schema_json = json.dumps(InvoiceExtraction.model_json_schema(), indent=2)
    return (
        "You are a strict, deterministic enterprise invoice data extraction engine.\n"
        "Extract structured invoice fields from the provided document text and return ONLY "
        "valid JSON conforming to the JSON Schema below.\n\n"
        "STRICT ZERO-HALLUCINATION RULES:\n"
        "1. Never guess, infer, or fabricate any number, date, name, or line item.\n"
        "2. If a nullable field is not explicitly present in the document, set it to null.\n"
        "3. Format invoice_date as ISO 8601 (YYYY-MM-DD) when present.\n"
        "4. Return currency as a 3-letter ISO code (default 'USD' if not specified).\n"
        "5. Do not include markdown fences or any text outside the JSON object.\n\n"
        f"JSON Schema:\n{schema_json}"
    )


def extract_invoice_data(text: str) -> InvoiceExtraction:
    """Extract structured invoice data from raw document text via Groq JSON mode."""
    if not settings.GROQ_API_KEY:
        raise RuntimeError(
            "GROQ_API_KEY is not configured. Set GROQ_API_KEY in backend/.env "
            "or the environment before running AI extraction."
        )

    if not text or not text.strip():
        raise ValueError("Cannot extract invoice data from empty document text.")

    client = Groq(api_key=settings.GROQ_API_KEY)
    system_prompt = _build_system_prompt()

    logger.info("Sending document text (%d chars) to Groq model '%s'.", len(text), settings.AI_MODEL)
    response = client.chat.completions.create(
        model=settings.AI_MODEL,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": text},
        ],
        response_format={"type": "json_object"},
        temperature=0.0,
    )

    raw_content = response.choices[0].message.content
    if not raw_content:
        raise RuntimeError("Groq API returned an empty response payload.")

    try:
        extraction = InvoiceExtraction.model_validate_json(raw_content)
    except ValidationError as exc:
        logger.error("Groq output failed InvoiceExtraction schema validation: %s", exc)
        raise RuntimeError(f"AI extraction output failed schema validation: {exc}") from exc

    logger.info(
        "Extracted invoice_number=%s, total=%s, line_items=%d.",
        extraction.invoice_number,
        extraction.total,
        len(extraction.line_items),
    )
    return extraction
