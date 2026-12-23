from __future__ import annotations

import base64
import datetime as dt
import io
import re
from typing import Any

from openpyxl import load_workbook

from dbnote_types import DriverKind, ExcelColumnSuggestion, ExcelPreviewResponse

_DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d-%b-%Y",
    "%d %b %Y",
    "%b %d, %Y",
    "%d-%B-%Y",
    "%m/%d/%Y",
    "%d/%m/%Y",
    "%m-%d-%Y",
    "%d-%m-%Y",
)

_DATETIME_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M:%S.%f",
    "%Y-%m-%d %H:%M:%S.%f",
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d %H:%M",
    "%m/%d/%Y %H:%M:%S",
    "%m/%d/%Y %H:%M",
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
    "%m/%d/%Y %I:%M:%S %p",
    "%m/%d/%Y %I:%M %p",
    "%d/%m/%Y %I:%M:%S %p",
    "%d/%m/%Y %I:%M %p",
)


def _decode_workbook(content_base64: str):
    payload = content_base64.split(",", 1)[-1]
    raw = base64.b64decode(payload)
    return load_workbook(io.BytesIO(raw), read_only=True, data_only=True)


def sanitize_sql_identifier(name: str, fallback: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]+", "_", name.strip()).strip("_").lower()
    if not cleaned:
        return fallback
    if cleaned[0].isdigit():
        cleaned = f"col_{cleaned}"
    return cleaned[:64]


def _parse_temporal_string(text: str, day_first: bool = False) -> tuple[str, str] | None:
    """
    Tries to parse a date or datetime string.
    Returns ('date', 'YYYY-MM-DD') or ('datetime', 'YYYY-MM-DD HH:MM:SS'), or None.
    """
    s = text.strip()
    if not s or len(s) < 6 or len(s) > 40:
        return None
    # Strip trailing 'Z' on ISO timestamps
    normalized = s[:-1] if s.endswith("Z") and "T" in s else s

    dt_formats = list(_DATETIME_FORMATS)
    d_formats = list(_DATE_FORMATS)
    if day_first:
        # Put day-first formats ahead of month-first formats
        dt_formats = sorted(dt_formats, key=lambda f: 0 if f.startswith("%d/") else 1)
        d_formats = sorted(d_formats, key=lambda f: 0 if f.startswith(("%d/", "%d-")) else 1)

    for fmt in dt_formats:
        try:
            parsed = dt.datetime.strptime(normalized, fmt)
            if parsed.hour == 0 and parsed.minute == 0 and parsed.second == 0 and parsed.microsecond == 0:
                return "date", parsed.strftime("%Y-%m-%d")
            return "datetime", parsed.strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue

    for fmt in d_formats:
        try:
            parsed = dt.datetime.strptime(normalized, fmt)
            return "date", parsed.strftime("%Y-%m-%d")
        except ValueError:
            continue

    return None


def _detect_day_first(values: list[Any]) -> bool:
    """Returns True if any slash/dash numeric date in values has first part > 12."""
    for v in values:
        if not isinstance(v, str):
            continue
        m = re.match(r"^\s*(\d{1,2})[/-](\d{1,2})[/-]\d{4}", v)
        if m:
            first, second = int(m.group(1)), int(m.group(2))
            if first > 12 and second <= 12:
                return True
    return False


def _serialize_cell(value: Any, day_first: bool = False) -> Any:
    if value is None:
        return None
    if isinstance(value, dt.datetime):
        if value.hour == 0 and value.minute == 0 and value.second == 0 and value.microsecond == 0:
            return value.strftime("%Y-%m-%d")
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, dt.date):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, dt.time):
        return value.strftime("%H:%M:%S")
    if isinstance(value, str):
        stripped = value.strip()
        if stripped == "":
            return None
        parsed = _parse_temporal_string(stripped, day_first=day_first)
        if parsed:
            return parsed[1]
        return stripped
    return value


def _is_iso_date(text: str) -> bool:
    return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", text))


def _is_iso_datetime(text: str) -> bool:
    return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?", text))


def infer_column_type(values: list[Any], driver: DriverKind, day_first: bool = False) -> tuple[str, bool]:
    non_null = [v for v in values if v is not None and v != ""]
    nullable = len(non_null) < len(values) or len(values) == 0

    if not non_null:
        if driver == "sqlite":
            return "TEXT", True
        if driver == "clickhouse":
            return "String", True
        return "VARCHAR(255)", True

    has_bool = False
    has_int = False
    has_float = False
    has_date = False
    has_datetime = False
    has_text = False
    max_int_abs = 0
    max_len = 0
    has_multiline = False

    for v in non_null:
        if isinstance(v, bool):
            has_bool = True
        elif isinstance(v, int):
            has_int = True
            max_int_abs = max(max_int_abs, abs(v))
        elif isinstance(v, float):
            if v.is_integer():
                has_int = True
                max_int_abs = max(max_int_abs, abs(int(v)))
            else:
                has_float = True
        elif isinstance(v, dt.datetime):
            if v.hour == 0 and v.minute == 0 and v.second == 0 and v.microsecond == 0:
                has_date = True
            else:
                has_datetime = True
        elif isinstance(v, dt.date):
            has_date = True
        else:
            s = str(v).strip()
            max_len = max(max_len, len(s))
            if "\n" in s:
                has_multiline = True
            if _is_iso_datetime(s):
                has_datetime = True
            elif _is_iso_date(s):
                has_date = True
            else:
                parsed = _parse_temporal_string(s, day_first=day_first)
                if parsed:
                    if parsed[0] == "datetime":
                        has_datetime = True
                    else:
                        has_date = True
                else:
                    has_text = True

    # Determine unified semantic kind
    if (
        has_text
        or (has_bool and (has_int or has_float or has_date or has_datetime))
        or ((has_date or has_datetime) and (has_int or has_float))
    ):
        if driver == "sqlite":
            return "TEXT", nullable
        if driver == "clickhouse":
            return "String", nullable
        if has_multiline or max_len > 500:
            return "TEXT", nullable
        if max_len <= 64:
            return "VARCHAR(100)", nullable
        if max_len <= 255:
            return "VARCHAR(255)", nullable
        return "VARCHAR(500)", nullable

    if has_datetime or (has_date and has_datetime):
        if driver == "sqlite":
            return "TEXT", nullable
        if driver == "clickhouse":
            return "DateTime", nullable
        return "DATETIME", nullable

    if has_date:
        if driver == "sqlite":
            return "TEXT", nullable
        if driver == "clickhouse":
            return "Date", nullable
        return "DATE", nullable

    if has_bool and not has_int and not has_float:
        if driver == "sqlite":
            return "INTEGER", nullable
        if driver == "clickhouse":
            return "Bool", nullable
        return "BOOLEAN", nullable

    if has_float:
        if driver == "sqlite":
            return "REAL", nullable
        if driver == "clickhouse":
            return "Float64", nullable
        return "DOUBLE", nullable

    if has_int:
        if driver == "sqlite":
            return "INTEGER", nullable
        if driver == "clickhouse":
            return "Int64", nullable
        if max_int_abs > 2_147_483_647:
            return "BIGINT", nullable
        return "INT", nullable

    return ("TEXT" if driver == "sqlite" else "String" if driver == "clickhouse" else "VARCHAR(255)"), nullable


def preview_excel(
    content_base64: str,
    sheet_name: str | None = None,
    has_header: bool = True,
    driver: DriverKind = "mariadb",
) -> ExcelPreviewResponse:
    wb = _decode_workbook(content_base64)
    try:
        sheets = list(wb.sheetnames)
        if not sheets:
            raise ValueError("Excel workbook has no sheets.")
        active_sheet = sheet_name if sheet_name and sheet_name in sheets else sheets[0]
        ws = wb[active_sheet]

        raw_rows: list[list[Any]] = []
        max_cols = 0
        for row in ws.iter_rows(values_only=True):
            vals = list(row)
            if all(v is None or (isinstance(v, str) and v.strip() == "") for v in vals):
                continue
            max_cols = max(max_cols, len(vals))
            raw_rows.append(vals)

        if not raw_rows or max_cols == 0:
            return ExcelPreviewResponse(
                sheets=sheets,
                active_sheet=active_sheet,
                total_rows=0,
                columns=[],
                preview_rows=[],
            )

        if has_header:
            header_raw = raw_rows[0]
            data_rows = raw_rows[1:]
        else:
            header_raw = [f"col_{idx + 1}" for idx in range(max_cols)]
            data_rows = raw_rows

        used_targets: set[str] = set()
        suggestions: list[ExcelColumnSuggestion] = []
        sample_slice = data_rows[:500]
        col_day_first: list[bool] = []

        for idx in range(max_cols):
            src_val = header_raw[idx] if idx < len(header_raw) else None
            src_name = str(src_val).strip() if src_val is not None and str(src_val).strip() else f"Column_{idx + 1}"
            base_target = sanitize_sql_identifier(src_name, f"col_{idx + 1}")
            target = base_target
            suffix = 2
            while target in used_targets:
                target = f"{base_target}_{suffix}"
                suffix += 1
            used_targets.add(target)

            raw_col_vals = [r[idx] if idx < len(r) else None for r in sample_slice]
            day_first = _detect_day_first(raw_col_vals)
            col_day_first.append(day_first)

            col_values = [_serialize_cell(v, day_first=day_first) for v in raw_col_vals]
            inferred_type, nullable = infer_column_type(col_values, driver, day_first=day_first)
            samples = [str(v) for v in col_values if v is not None][:3]

            suggestions.append(
                ExcelColumnSuggestion(
                    source_index=idx,
                    source_name=src_name,
                    target_name=target,
                    inferred_type=inferred_type,
                    nullable=nullable,
                    sample_values=samples,
                )
            )

        preview_rows = [
            [
                _serialize_cell(r[idx], day_first=col_day_first[idx]) if idx < len(r) else None
                for idx in range(max_cols)
            ]
            for r in data_rows[:20]
        ]

        return ExcelPreviewResponse(
            sheets=sheets,
            active_sheet=active_sheet,
            total_rows=len(data_rows),
            columns=suggestions,
            preview_rows=preview_rows,
        )
    finally:
        wb.close()


def read_excel_rows_for_import(
    content_base64: str,
    sheet_name: str,
    has_header: bool,
    source_indices: list[int],
) -> list[list[Any]]:
    wb = _decode_workbook(content_base64)
    try:
        if sheet_name not in wb.sheetnames:
            raise ValueError(f"Sheet '{sheet_name}' not found in workbook.")
        ws = wb[sheet_name]
        raw_data_rows: list[list[Any]] = []
        skipped_header = not has_header
        for row in ws.iter_rows(values_only=True):
            vals = list(row)
            if all(v is None or (isinstance(v, str) and v.strip() == "") for v in vals):
                continue
            if not skipped_header:
                skipped_header = True
                continue
            raw_data_rows.append(vals)

        # Detect DD/MM vs MM/DD per selected column across sample rows
        col_day_first = {
            idx: _detect_day_first([r[idx] if idx < len(r) else None for r in raw_data_rows[:500]])
            for idx in source_indices
        }

        return [
            [
                _serialize_cell(vals[idx], day_first=col_day_first[idx]) if idx < len(vals) else None
                for idx in source_indices
            ]
            for vals in raw_data_rows
        ]
    finally:
        wb.close()
