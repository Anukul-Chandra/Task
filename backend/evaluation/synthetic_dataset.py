import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List

from PIL import Image, ImageDraw


@dataclass
class SyntheticInvoiceSample:
    """Synthetic invoice file paired with its ground-truth metadata."""

    sample_id: str
    file_path: Path
    file_format: str
    ground_truth: Dict[str, Any]
    expected_requires_review: bool


def generate_synthetic_dataset(output_dir: Path) -> List[SyntheticInvoiceSample]:
    """Generate 16 synthetic multi-format invoice files (CSV & PNG) with ground truth."""
    output_dir.mkdir(parents=True, exist_ok=True)
    samples: List[SyntheticInvoiceSample] = []

    suppliers = [
        "Acme Cloud Corp",
        "Northwind Logistics",
        "Vertex Data Systems",
        "Summit Office Supply",
        "Beacon Security Inc",
        "Horizon Analytics",
        "Atlas Freight LLC",
        "Pinnacle Consulting",
    ]

    for idx in range(1, 17):
        supplier = suppliers[(idx - 1) % len(suppliers)]
        is_review_case = idx in {14, 15, 16}
        invoice_number = None if idx == 14 else f"INV-2026-{idx:03d}"
        invoice_date = f"2026-05-{(idx % 28) + 1:02d}"
        subtotal = round(100.0 * idx + 25.0, 2)
        tax = round(subtotal * 0.10, 2)
        # Intentional math mismatch on sample 15 & 16 to test validation
        total = round(subtotal + tax + (25.0 if idx in {15, 16} else 0.0), 2)

        gt: Dict[str, Any] = {
            "supplier_name": supplier,
            "invoice_number": invoice_number,
            "invoice_date": invoice_date,
            "subtotal": subtotal,
            "tax": tax,
            "total": total,
        }

        if idx <= 8:
            file_path = output_dir / f"synthetic_invoice_{idx:02d}.csv"
            with file_path.open("w", newline="", encoding="utf-8") as fh:
                writer = csv.writer(fh)
                writer.writerow(
                    [
                        "supplier_name",
                        "invoice_number",
                        "invoice_date",
                        "description",
                        "quantity",
                        "unit_price",
                        "amount",
                        "subtotal",
                        "tax",
                        "total",
                    ]
                )
                writer.writerow(
                    [
                        supplier,
                        invoice_number or "",
                        invoice_date,
                        f"Enterprise Service Tier {idx}",
                        1,
                        subtotal,
                        subtotal,
                        subtotal,
                        tax,
                        total,
                    ]
                )
            samples.append(
                SyntheticInvoiceSample(
                    sample_id=f"SAMPLE-{idx:02d}",
                    file_path=file_path,
                    file_format="CSV",
                    ground_truth=gt,
                    expected_requires_review=is_review_case,
                )
            )
        else:
            file_path = output_dir / f"synthetic_invoice_{idx:02d}.png"
            img = Image.new("RGB", (720, 360), color="white")
            draw = ImageDraw.Draw(img)
            lines = [
                f"SUPPLIER: {supplier}",
                f"INVOICE NUMBER: {invoice_number or 'N/A'}",
                f"INVOICE DATE: {invoice_date}",
                f"SUBTOTAL: {subtotal:.2f}",
                f"TAX: {tax:.2f}",
                f"TOTAL: {total:.2f}",
            ]
            y = 30
            for line in lines:
                draw.text((30, y), line, fill="black")
                y += 40
            img.save(file_path)
            samples.append(
                SyntheticInvoiceSample(
                    sample_id=f"SAMPLE-{idx:02d}",
                    file_path=file_path,
                    file_format="PNG",
                    ground_truth=gt,
                    expected_requires_review=is_review_case,
                )
            )

    return samples


if __name__ == "__main__":
    default_out = Path(__file__).resolve().parent / "generated_dataset"
    created = generate_synthetic_dataset(default_out)
    print(f"Generated {len(created)} synthetic invoice samples in {default_out}")
