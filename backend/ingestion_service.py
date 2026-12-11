"""Administrator weekly division-level CSV validation & ingestion service (Task 3)."""

import csv
import hashlib
import io
import re
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Tuple

from werkzeug.utils import secure_filename

from backend.config import DIVISION_BY_NAME, UPLOADS_RAW_DIR
from backend.db import find_existing_weekly_keys, insert_weekly_upload
from backend.storage_adapter import get_storage_adapter

MAX_CSV_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_CSV_ROWS = 10_000
REQUIRED_COLUMNS = {"division", "year", "week_num", "week_end_date", "dengue_cases"}
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _has_formula_prefix(value: str) -> bool:
    return bool(value) and value.lstrip().startswith(FORMULA_PREFIXES)


def _check_sequential_week_gaps(
    rows: List[Dict[str, Any]]
) -> List[str]:
    """Detect missing intermediate ISO weeks within each division's uploaded span."""
    by_div: Dict[str, List[Tuple[int, int]]] = {}
    for r in rows:
        by_div.setdefault(r["division"], []).append((r["iso_year"], r["iso_week"]))

    gaps: List[str] = []
    for div, pairs in by_div.items():
        if len(pairs) < 2:
            continue
        pairs_sorted = sorted(set(pairs))
        # Convert (year, week) to Monday date for exact calendar 7-day spacing check
        mondays = [
            date.fromisocalendar(y, w, 1) for y, w in pairs_sorted
        ]
        for idx in range(len(mondays) - 1):
            delta_days = (mondays[idx + 1] - mondays[idx]).days
            if delta_days > 7:
                missing_cnt = (delta_days // 7) - 1
                gaps.append(
                    f"{div}: {missing_cnt} missing week(s) between "
                    f"{pairs_sorted[idx][0]}-W{pairs_sorted[idx][1]:02d} and "
                    f"{pairs_sorted[idx+1][0]}-W{pairs_sorted[idx+1][1]:02d}"
                )
    return gaps


def validate_and_ingest_weekly_csv(
    raw_bytes: bytes,
    filename: str,
    source_name: str,
    uploader: str,
) -> Tuple[Dict[str, Any], int]:
    """Validate uploaded CSV strictly, preserve raw file unchanged, and insert into SQLite.

    Returns (response_dict, http_status_code).
    """
    safe_name = secure_filename(filename or "")
    if not safe_name.lower().endswith(".csv"):
        return {"error": "Invalid file type. Only .csv files are accepted."}, 400

    if not raw_bytes or len(raw_bytes) == 0:
        return {"error": "Uploaded CSV file is empty."}, 400

    if len(raw_bytes) > MAX_CSV_BYTES:
        return {"error": f"CSV exceeds maximum size of {MAX_CSV_BYTES // (1024 * 1024)} MB."}, 400

    clean_source = (source_name or "").strip()
    if len(clean_source) < 3 or len(clean_source) > 160 or _has_formula_prefix(clean_source):
        return {"error": "Valid source description (3–160 chars, no formula prefix) is required."}, 400

    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        return {"error": "CSV must be UTF-8 encoded text."}, 400

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return {"error": "Malformed CSV: missing header row."}, 400

    normalized_headers = {h.strip().lower(): h for h in reader.fieldnames if h}
    missing_cols = sorted(REQUIRED_COLUMNS - set(normalized_headers.keys()))
    if missing_cols:
        return {
            "error": f"Missing required CSV columns: {', '.join(missing_cols)}.",
            "required_columns": sorted(REQUIRED_COLUMNS),
        }, 400

    today = datetime.now(timezone.utc).date()
    parsed_rows: List[Dict[str, Any]] = []
    seen_keys = set()

    for line_num, raw_row in enumerate(reader, start=2):
        if len(parsed_rows) >= MAX_CSV_ROWS:
            return {"error": f"CSV exceeds maximum allowed {MAX_CSV_ROWS} rows."}, 400

        # Guard against malformed rows with None keys (extra unmapped columns)
        if None in raw_row:
            return {"error": f"Malformed CSV at line {line_num}: unexpected extra columns."}, 400

        div_raw = str(raw_row.get(normalized_headers["division"]) or "").strip()
        yr_raw = str(raw_row.get(normalized_headers["year"]) or "").strip()
        wk_raw = str(raw_row.get(normalized_headers["week_num"]) or "").strip()
        dt_raw = str(raw_row.get(normalized_headers["week_end_date"]) or "").strip()
        cases_raw = str(raw_row.get(normalized_headers["dengue_cases"]) or "").strip()

        if any(_has_formula_prefix(val) for val in (div_raw, dt_raw)):
            return {"error": f"Suspicious formula-prefixed value rejected at line {line_num}."}, 400

        div_obj = DIVISION_BY_NAME.get(div_raw)
        if not div_obj:
            return {
                "error": f"Invalid division '{div_raw}' at line {line_num}. Must be one of: {', '.join(DIVISION_BY_NAME.keys())}."
            }, 400

        try:
            iso_year = int(yr_raw)
            iso_week = int(wk_raw)
            if not (2018 <= iso_year <= 2030) or not (1 <= iso_week <= 53):
                raise ValueError("Out of range")
            # Validate ISO year/week exists in calendar
            date.fromisocalendar(iso_year, iso_week, 1)
        except ValueError:
            return {"error": f"Invalid year/week_num ('{yr_raw}', '{wk_raw}') at line {line_num}."}, 400

        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", dt_raw):
            return {"error": f"Invalid week_end_date '{dt_raw}' at line {line_num}; expected YYYY-MM-DD."}, 400
        try:
            parsed_end = datetime.strptime(dt_raw, "%Y-%m-%d").date()
        except ValueError:
            return {"error": f"Unparseable week_end_date '{dt_raw}' at line {line_num}."}, 400

        if parsed_end > today:
            return {"error": f"Future week_end_date '{dt_raw}' rejected at line {line_num}."}, 400

        try:
            cases_val = int(cases_raw)
            if cases_val < 0 or cases_val > 200_000:
                raise ValueError("Out of bounds")
        except ValueError:
            return {"error": f"Invalid dengue_cases '{cases_raw}' at line {line_num} (must be integer 0–200,000)."}, 400

        key = (div_obj["id"], iso_year, iso_week)
        if key in seen_keys:
            return {
                "error": f"Duplicate record inside CSV for {div_obj['name']} {iso_year}-W{iso_week:02d} at line {line_num}."
            }, 400
        seen_keys.add(key)

        parsed_rows.append(
            {
                "division": div_obj["name"],
                "division_id": div_obj["id"],
                "iso_year": iso_year,
                "iso_week": iso_week,
                "week_end_date": dt_raw,
                "dengue_cases": cases_val,
            }
        )

    if not parsed_rows:
        return {"error": "CSV contains headers but zero data rows."}, 400

    # Reject internal missing weeks within uploaded span
    gaps = _check_sequential_week_gaps(parsed_rows)
    if gaps:
        return {
            "error": "Missing intermediate weeks detected inside uploaded CSV; upload contiguous weekly spans.",
            "missing_weeks": gaps,
        }, 400

    # Do NOT silently overwrite existing records in SQLite
    existing_dups = find_existing_weekly_keys(list(seen_keys))
    if existing_dups:
        sample = [f"{d} {y}-W{w:02d}" for d, y, w in existing_dups[:5]]
        return {
            "error": "Upload rejected: records already exist in database (silent replacement disabled).",
            "conflicting_keys": sample,
        }, 409

    # Preserve original raw uploaded bytes unchanged via persistent adapter (Blob/S3 in prod, local folder in dev)
    sha256_hex = hashlib.sha256(raw_bytes).hexdigest()
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    object_key = f"{ts}_{sha256_hex[:8]}_{safe_name}"
    try:
        adapter = get_storage_adapter(uploads_dir=UPLOADS_RAW_DIR)
        stored_location = adapter.save_raw_csv(object_key=object_key, raw_bytes=raw_bytes)
    except Exception as exc:
        return {"error": f"Failed to persist raw CSV to storage backend: {exc}"}, 500

    dates = [r["week_end_date"] for r in parsed_rows]
    date_range = f"{min(dates)} to {max(dates)}"

    audit_row = insert_weekly_upload(
        original_filename=safe_name,
        stored_raw_path=stored_location,
        sha256=sha256_hex,
        source_name=clean_source,
        uploader=uploader,
        row_count=len(parsed_rows),
        date_range=date_range,
        missing_weeks_note="0 internal missing weeks detected",
        observations=parsed_rows,
    )

    return {
        "message": f"Validated and ingested {len(parsed_rows)} division-week observation(s).",
        "upload": audit_row,
    }, 201
