import logging
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd

from app.services.file_router import CorruptFileException

logger = logging.getLogger(__name__)


def _dataframe_to_markdown(df: pd.DataFrame) -> str:
    """Convert a DataFrame to a clean pipe-delimited markdown table."""
    if df.empty and len(df.columns) == 0:
        return ""

    headers = [str(col) for col in df.columns]
    header_line = "| " + " | ".join(headers) + " |"
    separator_line = "| " + " | ".join("---" for _ in headers) + " |"

    row_lines: List[str] = []
    for row in df.itertuples(index=False, name=None):
        cells = [str(cell).replace("\n", " ").strip() for cell in row]
        row_lines.append("| " + " | ".join(cells) + " |")

    return "\n".join([header_line, separator_line, *row_lines])


def _format_sheet(sheet_name: str, df: pd.DataFrame) -> Dict[str, Any]:
    """Normalize a sheet DataFrame into JSON records and markdown text."""
    normalized_df = df.fillna("")
    records = normalized_df.to_dict(orient="records")
    markdown_text = _dataframe_to_markdown(normalized_df)

    return {
        "sheet_name": sheet_name,
        "row_count": len(records),
        "columns": [str(col) for col in normalized_df.columns],
        "rows": records,
        "text": f"### Sheet: {sheet_name}\n{markdown_text}" if markdown_text else "",
    }


def parse_spreadsheet(file_path: str) -> Dict[str, Any]:
    """Read all sheets from XLSX/XLS/CSV and convert them to text and JSON chunks."""
    ext = Path(file_path).suffix.lower()
    sheets_data: List[Dict[str, Any]] = []

    try:
        if ext == ".csv":
            df = pd.read_csv(file_path)
            sheets_data.append(_format_sheet("Sheet1", df))
        elif ext in {".xlsx", ".xls"}:
            engine = "openpyxl" if ext == ".xlsx" else None
            with pd.ExcelFile(file_path, engine=engine) as excel:
                for sheet_name in excel.sheet_names:
                    df = excel.parse(sheet_name)
                    sheets_data.append(_format_sheet(str(sheet_name), df))
        else:
            raise CorruptFileException(f"Unsupported spreadsheet extension: {ext}")
    except CorruptFileException:
        raise
    except Exception as exc:
        logger.error("Failed to parse spreadsheet '%s': %s", file_path, exc)
        raise CorruptFileException(f"Failed to parse spreadsheet: {exc}") from exc

    full_text = "\n\n".join(sheet["text"] for sheet in sheets_data if sheet["text"])
    return {
        "total_sheets": len(sheets_data),
        "sheets": sheets_data,
        "full_text": full_text,
    }
