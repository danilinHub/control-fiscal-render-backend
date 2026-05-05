from __future__ import annotations

from datetime import date, datetime
from io import BytesIO
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils.datetime import from_excel
from openpyxl.worksheet.worksheet import Worksheet


def load_first_sheet(file_content: bytes) -> Worksheet:
    workbook = load_workbook(filename=BytesIO(file_content), data_only=True)
    return workbook[workbook.sheetnames[0]]


def normalize_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    return " ".join(text.split())


def is_blankish(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    return False


def parse_excel_date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)):
        try:
            converted = from_excel(value)
        except (TypeError, ValueError):
            return None
        if isinstance(converted, datetime):
            return converted.date()
        if isinstance(converted, date):
            return converted
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return None
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
            try:
                return datetime.strptime(cleaned, fmt).date()
            except ValueError:
                continue
    return None


def truthy_flag(value: Any) -> bool:
    if value in (None, "", 0, 0.0):
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, (date, datetime)):
        return True
    if isinstance(value, (int, float)):
        return value != 0

    normalized = (normalize_text(value) or "").lower()
    if normalized in {"no", "false", "0", "n"}:
        return False
    return bool(normalized)
