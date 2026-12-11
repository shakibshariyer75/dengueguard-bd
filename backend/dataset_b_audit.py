"""Dataset B Investigation & Validation Report (Task 1).

Inspects data/raw/dghs-cleanpulse/data/bronze/mendeley/B/v2/dataset.xlsx
using Python stdlib (zipfile + ElementTree) before any ingestion/merging.
Outputs data/processed/dataset_b_validation_report.json.
"""

import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.config import BANGLADESH_DIVISIONS, PROCESSED_DATA_DIR, RAW_DATA_DIR
from backend.db import utc_now_iso

DATASET_B_XLSX = (
    RAW_DATA_DIR / "dghs-cleanpulse" / "data" / "bronze" / "mendeley" / "B" / "v2" / "dataset.xlsx"
)
DATASET_B_SIDECAR = (
    RAW_DATA_DIR / "dghs-cleanpulse" / "data" / "bronze" / "mendeley" / "B" / "v2" / "dataset.xlsx.sidecar.json"
)

CANONICAL_DIV_MAP = {
    "dhaka": "Dhaka",
    "chattogram": "Chattogram",
    "chittagong": "Chattogram",
    "barishal": "Barishal",
    "barisal": "Barishal",
    "khulna": "Khulna",
    "rajshahi": "Rajshahi",
    "rangpur": "Rangpur",
    "sylhet": "Sylhet",
    "mymensingh": "Mymensingh",
}

MONTH_MAP = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}


def _col_letter_to_idx(col_ref: str) -> int:
    idx = 0
    for ch in col_ref:
        if ch.isalpha():
            idx = idx * 26 + (ord(ch.upper()) - ord("A") + 1)
    return idx - 1


def _read_xlsx_raw_rows(xlsx_path: Path) -> Dict[str, Any]:
    """Read all worksheets, headers, mergeCells, and row values cleanly via stdlib."""
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(xlsx_path) as zf:
        wb_xml = ET.fromstring(zf.read("xl/workbook.xml"))
        sheets = [
            s.attrib.get("name")
            for s in wb_xml.iter(f"{ns}sheet")
        ]
        shared_strings: List[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            shared_strings = ["".join(si.itertext()) for si in ss_root.findall(f"{ns}si")]

        ws_root = ET.fromstring(zf.read("xl/worksheets/sheet1.xml"))
        merge_refs = [
            m.attrib.get("ref") for m in ws_root.findall(f".//{ns}mergeCell")
        ]

        parsed_rows: List[List[Optional[str]]] = []
        for row_el in ws_root.findall(f".//{ns}row"):
            row_dict: Dict[int, Optional[str]] = {}
            max_idx = 0
            for c in row_el.findall(f"{ns}c"):
                ref = c.attrib.get("r", "")
                m = re.match(r"([A-Za-z]+)(\d+)", ref)
                col_idx = _col_letter_to_idx(m.group(1)) if m else len(row_dict)
                max_idx = max(max_idx, col_idx)
                t = c.attrib.get("t")
                v = c.find(f"{ns}v")
                if v is None or v.text is None:
                    val = None
                elif t == "s":
                    val = shared_strings[int(v.text)]
                else:
                    val = v.text
                row_dict[col_idx] = val
            row_list = [row_dict.get(i) for i in range(max_idx + 1)]
            parsed_rows.append(row_list)

    return {
        "worksheets": sheets,
        "merge_cell_count": len(merge_refs),
        "sample_merge_refs": merge_refs[:10],
        "raw_headers": parsed_rows[0] if parsed_rows else [],
        "raw_data_rows": parsed_rows[1:] if len(parsed_rows) > 1 else [],
    }


def run_dataset_b_investigation() -> Dict[str, Any]:
    """Produce a comprehensive pre-ingestion validation report for Dataset B."""
    if not DATASET_B_XLSX.exists():
        raise FileNotFoundError(f"Dataset B file not found: {DATASET_B_XLSX}")

    sidecar = (
        json.loads(DATASET_B_SIDECAR.read_text(encoding="utf-8"))
        if DATASET_B_SIDECAR.exists()
        else {}
    )
    actual_sha256 = hashlib.sha256(DATASET_B_XLSX.read_bytes()).hexdigest()

    raw_info = _read_xlsx_raw_rows(DATASET_B_XLSX)
    headers = raw_info["raw_headers"]
    rows = raw_info["raw_data_rows"]

    # Pad rows to header length
    ncols = len(headers)
    padded_rows = [r + [None] * (ncols - len(r)) for r in rows]
    df_raw = pd.DataFrame(padded_rows, columns=headers)

    raw_division_values = sorted(
        {str(x) for x in df_raw["Division"].dropna().unique()}
    )
    raw_null_divisions_before_ffill = int(df_raw["Division"].isna().sum())
    raw_null_years_before_ffill = int(df_raw["Year"].isna().sum())

    # Forward-fill merged Division and Year cells to inspect actual coverage
    df = df_raw.copy()
    df["Division_ffill"] = df["Division"].ffill().astype(str).str.strip()
    df["Division_canonical"] = df["Division_ffill"].str.lower().map(CANONICAL_DIV_MAP)
    df["Year_num"] = pd.to_numeric(df["Year"].ffill(), errors="coerce")
    df["Month_clean"] = df["Month"].astype(str).str.strip()
    df["Month_num"] = df["Month_clean"].str.lower().map(MONTH_MAP)
    df["Infected_num"] = pd.to_numeric(df["Infected"], errors="coerce")
    df["Death_num"] = pd.to_numeric(df["Death"], errors="coerce")

    missing_cells_after_ffill = {
        col: int(df[col].isna().sum())
        for col in ["Division_canonical", "Year_num", "Month_num", "Infected_num", "Death_num"]
    }

    valid_df = df.dropna(subset=["Division_canonical", "Year_num", "Month_num"]).copy()
    valid_df["Year_num"] = valid_df["Year_num"].astype(int)
    valid_df["Month_num"] = valid_df["Month_num"].astype(int)

    dup_keys = int(
        valid_df.duplicated(subset=["Division_canonical", "Year_num", "Month_num"]).sum()
    )

    # Check missing months per (Division, Year)
    years_present = sorted(valid_df["Year_num"].unique().tolist())
    divisions_present = sorted(valid_df["Division_canonical"].unique().tolist())
    expected_pairs = len(divisions_present) * len(years_present) * 12
    missing_period_rows = expected_pairs - len(valid_df)

    # Check per-year row counts and missing months specifically
    missing_periods_detail = []
    for div in divisions_present:
        for yr in years_present:
            sub = valid_df[(valid_df["Division_canonical"] == div) & (valid_df["Year_num"] == yr)]
            present_months = set(sub["Month_num"].tolist())
            missing_m = sorted(set(range(1, 13)) - present_months)
            if missing_m:
                missing_periods_detail.append({"division": div, "year": yr, "missing_months": missing_m})

    # Annual comparison vs DGHS HEOC snapshot
    dghs_annual = pd.read_csv(PROCESSED_DATA_DIR / "dghs_annual_national_clean.csv")
    dghs_annual_map = dict(zip(dghs_annual["year"], dghs_annual["dengue_cases"]))

    b_annual = (
        valid_df.groupby("Year_num", as_index=False)
        .agg(b_infected=("Infected_num", "sum"), b_deaths=("Death_num", "sum"), rows=("Month_num", "count"))
    )
    annual_comparison = []
    for _, row in b_annual.iterrows():
        yr = int(row["Year_num"])
        b_cases = int(row["b_infected"])
        dghs_cases = dghs_annual_map.get(yr)
        diff = b_cases - dghs_cases if dghs_cases is not None else None
        pct_diff = round((diff / dghs_cases) * 100, 2) if dghs_cases else None
        annual_comparison.append(
            {
                "year": yr,
                "dataset_b_rows": int(row["rows"]),
                "dataset_b_infected": b_cases,
                "dataset_b_deaths": int(row["b_deaths"]),
                "dghs_heoc_annual_cases": int(dghs_cases) if dghs_cases is not None else None,
                "abs_diff": int(diff) if diff is not None else None,
                "pct_diff": pct_diff,
            }
        )

    # Monthly division comparison vs Dataset A (2022-2024)
    a_daily = pd.read_csv(PROCESSED_DATA_DIR / "secondary_division_daily_2022_2024_clean.csv")
    a_dt = pd.to_datetime(a_daily["date"])
    a_daily["Year_num"] = a_dt.dt.year
    a_daily["Month_num"] = a_dt.dt.month
    a_monthly = a_daily.groupby(["division", "Year_num", "Month_num"], as_index=False)["dengue_cases"].sum()

    b_2022_2024 = valid_df[valid_df["Year_num"].isin([2022, 2023, 2024])][
        ["Division_canonical", "Year_num", "Month_num", "Infected_num"]
    ].rename(columns={"Division_canonical": "division"})

    comp_ab = b_2022_2024.merge(a_monthly, on=["division", "Year_num", "Month_num"], how="inner")
    comp_ab["abs_diff"] = (comp_ab["Infected_num"] - comp_ab["dengue_cases"]).abs()
    exact_matches = int((comp_ab["abs_diff"] == 0).sum())
    within_5pct = int(
        (comp_ab["abs_diff"] <= 0.05 * comp_ab[["Infected_num", "dengue_cases"]].max(axis=1).clip(lower=1)).sum()
    )

    # Monthly national comparison vs DGHS HEOC monthly (2023-2025)
    dghs_monthly = pd.read_csv(PROCESSED_DATA_DIR / "dghs_monthly_national_clean.csv")
    b_nat_monthly = valid_df.groupby(["Year_num", "Month_num"], as_index=False)["Infected_num"].sum()
    comp_b_dghs_m = b_nat_monthly.merge(
        dghs_monthly, left_on=["Year_num", "Month_num"], right_on=["year", "month_num"], how="inner"
    )
    comp_b_dghs_m["abs_diff"] = (comp_b_dghs_m["Infected_num"] - comp_b_dghs_m["dengue_cases"]).abs()
    top_monthly_diffs = (
        comp_b_dghs_m.sort_values("abs_diff", ascending=False)
        .head(5)[["Year_num", "Month_num", "Infected_num", "dengue_cases", "abs_diff"]]
        .rename(columns={"Year_num": "year", "Month_num": "month", "Infected_num": "dataset_b_cases", "dengue_cases": "dghs_heoc_cases"})
        .to_dict(orient="records")
    )

    report = {
        "generated_at": utc_now_iso(),
        "file_path": str(DATASET_B_XLSX),
        "provenance_and_licensing": {
            "doi": sidecar.get("doi", "10.17632/cgwjshkx5k.2"),
            "license": sidecar.get("licence", "CC BY 4.0"),
            "source_url": sidecar.get("url"),
            "sha256_expected": sidecar.get("sha256"),
            "sha256_verified_match": actual_sha256 == sidecar.get("sha256"),
            "fetched_at_utc": sidecar.get("fetched_at_utc"),
            "nature_of_source": "Secondary monthly division-level compilation (Hasan, Ifti & Ifty, Mendeley Data v2) — NOT an official DGHS raw feed.",
        },
        "workbook_structure": {
            "worksheets": raw_info["worksheets"],
            "raw_column_names": headers,
            "column_definitions_observed": {
                "Division": "Bangladesh administrative division (merged cells across 12-month blocks; includes trailing whitespace e.g. 'Dhaka ')",
                "Year": "Calendar year (merged cells across 12-month blocks, 2020–2025)",
                "Month": "Full English month name (January–December)",
                "Pollution": "Categorical label (Low/Medium/High)",
                "Density": "Categorical population density label (Low/Medium/High)",
                "Infected": "Monthly reported dengue cases (integer)",
                "Death": "Monthly reported dengue deaths (integer)",
                "temperature": "String with unit suffix e.g. '19\\xa0°C'",
                "Humidity": "Decimal fraction 0–1 e.g. 0.80",
                "Pressure ": "Trailing space in header; string with unit e.g. '1017 mbar'",
                "Class": "Pre-assigned categorical risk label (Low/Medium/High) inside raw workbook",
            },
            "merge_cell_count": raw_info["merge_cell_count"],
            "raw_data_rows": int(len(df_raw)),
            "raw_null_divisions_before_ffill": raw_null_divisions_before_ffill,
            "raw_null_years_before_ffill": raw_null_years_before_ffill,
        },
        "coverage_and_quality": {
            "granularity": "Monthly (NOT daily or weekly — cannot support weekly 2–4 week ahead forecasting without fabrication)",
            "years_covered": years_present,
            "divisions_covered": divisions_present,
            "raw_division_strings": raw_division_values,
            "inconsistent_names_or_formatting": [
                "Trailing whitespace on Division strings (e.g. 'Dhaka ')",
                "Trailing whitespace on column header 'Pressure '",
                "Merged cells leaving 528 Division and Year cells blank before forward-fill",
                "Non-breaking space + unit string in temperature ('19\\xa0°C') and pressure ('1017 mbar')",
            ],
            "missing_cells_after_ffill": missing_cells_after_ffill,
            "duplicate_division_year_month_rows": dup_keys,
            "expected_division_year_months": expected_pairs,
            "actual_valid_rows": int(len(valid_df)),
            "missing_periods_count": missing_period_rows,
            "missing_periods_detail": missing_periods_detail,
        },
        "cross_source_comparison": {
            "annual_vs_dghs_heoc": annual_comparison,
            "division_month_2022_2024_vs_dataset_a": {
                "joined_division_months": int(len(comp_ab)),
                "exact_matches": exact_matches,
                "exact_match_pct": round(exact_matches / max(len(comp_ab), 1) * 100, 2),
                "within_5pct_count": within_5pct,
                "within_5pct_pct": round(within_5pct / max(len(comp_ab), 1) * 100, 2),
            },
            "top_5_monthly_diffs_vs_dghs_heoc_2023_2025": top_monthly_diffs,
        },
        "ingestion_decision": (
            "KEEP SEPARATE / DO NOT MERGE INTO WEEKLY FORECASTING PIPELINE: Dataset B provides valuable "
            "2020–2025 monthly reconciliation context (showing 2020–2021 divisions and 2025 monthly deaths), "
            "but it is monthly-only, has discrepancies vs DGHS HEOC/Dataset A (e.g., 2022: +4.3% vs DGHS, "
            "2025: -1.6% vs DGHS; 221/288 exact division-month matches with Dataset A), and cannot be "
            "disaggregated to weekly observations without inventing data."
        ),
    }

    PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)
    out_path = PROCESSED_DATA_DIR / "dataset_b_validation_report.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    res = run_dataset_b_investigation()
    print(json.dumps(res, indent=2))
