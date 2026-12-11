"""Data ingestion, validation, and cleaning pipeline for DGHS Bangladesh datasets.

Raw files under data/raw/ are never overwritten. Cleaned outputs are saved to
data/processed/ alongside a structured data_quality_report.json audit trail.
"""

import json
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd

from backend.config import (
    BANGLADESH_DIVISIONS,
    DGHS_DASHBOARD_URL,
    DGHS_REPO_RAW_DIR,
    DIVISION_BY_NAME,
    PROCESSED_DATA_DIR,
)
from backend.db import init_db, upsert_dataset_metadata, utc_now_iso

SOURCE_NAME = "DGHS Bangladesh HEOC Dengue Dynamic Dashboard (archived snapshot via bangladesh-dengue-2018-2025)"
SOURCE_URL = DGHS_DASHBOARD_URL


def _audit_df(df: pd.DataFrame, subset_cols: List[str]) -> Dict[str, int]:
    """Count missing cells and duplicate key rows on a DataFrame."""
    return {
        "rows": int(len(df)),
        "missing_cells": int(df.isna().sum().sum()),
        "duplicate_rows": int(df.duplicated(subset=subset_cols).sum()),
    }


def _classify_observed_burden(cases: int, incidence_per_100k: float) -> str:
    """Transparent rule-based categorization of observed 2026 YTD burden (NOT an ML prediction)."""
    if incidence_per_100k >= 6.0 or cases >= 1000:
        return "Very High"
    if incidence_per_100k >= 2.5 or cases >= 500:
        return "High"
    if incidence_per_100k >= 0.8 or cases >= 120:
        return "Moderate"
    return "Low"


def run_dghs_cleaning_pipeline() -> Dict[str, Any]:
    """Validate and clean raw DGHS CSVs into data/processed/ and SQLite metadata."""
    init_db()
    PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)

    if not DGHS_REPO_RAW_DIR.exists():
        raise FileNotFoundError(
            f"Raw DGHS dataset directory not found: {DGHS_REPO_RAW_DIR}"
        )

    quality_report: Dict[str, Any] = {
        "generated_at": utc_now_iso(),
        "source_name": SOURCE_NAME,
        "source_url": SOURCE_URL,
        "datasets": {},
    }

    # 1. Annual National (2018-2026)
    annual_raw = pd.read_csv(DGHS_REPO_RAW_DIR / "dengue_annual_national.csv")
    annual_audit = _audit_df(annual_raw, ["year"])
    annual_clean = (
        annual_raw.dropna(subset=["year", "dengue_cases"])
        .drop_duplicates(subset=["year"])
        .sort_values("year")
        .reset_index(drop=True)
    )
    annual_clean["year"] = annual_clean["year"].astype(int)
    annual_clean["dengue_cases"] = annual_clean["dengue_cases"].astype(int)
    annual_clean.to_csv(PROCESSED_DATA_DIR / "dghs_annual_national_clean.csv", index=False)

    annual_range = f"{annual_clean['year'].min()}–{annual_clean['year'].max()}"
    annual_meta = {
        "dataset_key": "dghs_annual_national",
        "source_name": SOURCE_NAME,
        "source_url": SOURCE_URL,
        "date_range": annual_range,
        "geographic_level": "National (Bangladesh)",
        "record_count": len(annual_clean),
        "missing_count": annual_audit["missing_cells"],
        "duplicate_count": annual_audit["duplicate_rows"],
        "notes": "Hospitalized dengue admissions by year. 2026 is year-to-date snapshot (up to June 2026).",
    }
    upsert_dataset_metadata(annual_meta)
    quality_report["datasets"]["dghs_annual_national"] = annual_meta

    # 2. Monthly National (2023-2025)
    monthly_raw = pd.read_csv(DGHS_REPO_RAW_DIR / "dengue_monthly_national.csv")
    monthly_audit = _audit_df(monthly_raw, ["year", "month_num"])
    monthly_clean = (
        monthly_raw.dropna(subset=["year", "month_num", "dengue_cases"])
        .drop_duplicates(subset=["year", "month_num"])
        .sort_values(["year", "month_num"])
        .reset_index(drop=True)
    )
    monthly_clean["year"] = monthly_clean["year"].astype(int)
    monthly_clean["month_num"] = monthly_clean["month_num"].astype(int)
    monthly_clean["dengue_cases"] = monthly_clean["dengue_cases"].astype(int)
    monthly_clean["year_month"] = (
        monthly_clean["year"].astype(str)
        + "-"
        + monthly_clean["month_num"].astype(str).str.zfill(2)
    )
    monthly_clean.to_csv(PROCESSED_DATA_DIR / "dghs_monthly_national_clean.csv", index=False)

    monthly_meta = {
        "dataset_key": "dghs_monthly_national",
        "source_name": SOURCE_NAME,
        "source_url": SOURCE_URL,
        "date_range": f"{monthly_clean['year_month'].min()} to {monthly_clean['year_month'].max()}",
        "geographic_level": "National (Bangladesh)",
        "record_count": len(monthly_clean),
        "missing_count": monthly_audit["missing_cells"],
        "duplicate_count": monthly_audit["duplicate_rows"],
        "notes": "Monthly admitted dengue cases 2023–2025. Note: Jan 2025 reports 6 cases in DGHS embedded series.",
    }
    upsert_dataset_metadata(monthly_meta)
    quality_report["datasets"]["dghs_monthly_national"] = monthly_meta

    # 3. Weekly National (2023-2025)
    weekly_raw = pd.read_csv(DGHS_REPO_RAW_DIR / "dengue_weekly_national.csv")
    weekly_audit = _audit_df(weekly_raw, ["year", "week_num"])
    weekly_clean = (
        weekly_raw.dropna(subset=["year", "week_num", "dengue_cases"])
        .drop_duplicates(subset=["year", "week_num"])
        .sort_values(["year", "week_num"])
        .reset_index(drop=True)
    )
    weekly_clean["year"] = weekly_clean["year"].astype(int)
    weekly_clean["week_num"] = weekly_clean["week_num"].astype(int)
    weekly_clean["dengue_cases"] = weekly_clean["dengue_cases"].astype(int)
    weekly_clean.to_csv(PROCESSED_DATA_DIR / "dghs_weekly_national_clean.csv", index=False)

    weekly_meta = {
        "dataset_key": "dghs_weekly_national",
        "source_name": SOURCE_NAME,
        "source_url": SOURCE_URL,
        "date_range": "2023 W01 to 2025 W55",
        "geographic_level": "National (Bangladesh)",
        "record_count": len(weekly_clean),
        "missing_count": weekly_audit["missing_cells"],
        "duplicate_count": weekly_audit["duplicate_rows"],
        "notes": "Weekly national admitted cases. Raw 2025 series includes W53–W55 and W01=0.",
    }
    upsert_dataset_metadata(weekly_meta)
    quality_report["datasets"]["dghs_weekly_national"] = weekly_meta

    # 4. Daily National 2026
    daily_raw = pd.read_csv(DGHS_REPO_RAW_DIR / "dengue_daily_2026.csv")
    daily_audit = _audit_df(daily_raw, ["date"])
    daily_clean = (
        daily_raw.dropna(subset=["date", "dengue_cases_daily"])
        .drop_duplicates(subset=["date"])
        .sort_values("date")
        .reset_index(drop=True)
    )
    daily_clean["dengue_cases_daily"] = daily_clean["dengue_cases_daily"].astype(int)
    daily_clean.to_csv(PROCESSED_DATA_DIR / "dghs_daily_2026_clean.csv", index=False)

    daily_meta = {
        "dataset_key": "dghs_daily_2026",
        "source_name": SOURCE_NAME,
        "source_url": SOURCE_URL,
        "date_range": f"{daily_clean['date'].min()} to {daily_clean['date'].max()}",
        "geographic_level": "National (Bangladesh)",
        "record_count": len(daily_clean),
        "missing_count": daily_audit["missing_cells"],
        "duplicate_count": daily_audit["duplicate_rows"],
        "notes": "Daily national admitted cases Jan–Jun 2026.",
    }
    upsert_dataset_metadata(daily_meta)
    quality_report["datasets"]["dghs_daily_2026"] = daily_meta

    # 5. Division 2026 Cumulative (clean typo 'Raishahi' -> documented explicitly)
    div_raw = pd.read_csv(DGHS_REPO_RAW_DIR / "dengue_division_2026.csv")
    div_audit = _audit_df(div_raw, ["year", "division"])
    typo_rows = div_raw[div_raw["division"] == "Raishahi"]
    typo_cases = int(typo_rows["dengue_cases_cumulative"].sum()) if not typo_rows.empty else 0

    div_clean = div_raw[div_raw["division"].isin(DIVISION_BY_NAME.keys())].copy()
    div_clean["division_id"] = div_clean["division"].map(lambda n: DIVISION_BY_NAME[n]["id"])
    div_clean["lat"] = div_clean["division"].map(lambda n: DIVISION_BY_NAME[n]["lat"])
    div_clean["lon"] = div_clean["division"].map(lambda n: DIVISION_BY_NAME[n]["lon"])
    div_clean["population"] = div_clean["division"].map(lambda n: DIVISION_BY_NAME[n]["population"])
    div_clean["dengue_cases_cumulative"] = div_clean["dengue_cases_cumulative"].astype(int)
    div_clean["dengue_deaths_cumulative"] = div_clean["dengue_deaths_cumulative"].astype(int)
    div_clean["incidence_per_100k"] = (
        div_clean["dengue_cases_cumulative"] / div_clean["population"] * 100000
    ).round(2)
    div_clean["cfr_pct"] = (
        div_clean["dengue_deaths_cumulative"] / div_clean["dengue_cases_cumulative"] * 100
    ).round(2)
    div_clean["observed_burden_tier"] = div_clean.apply(
        lambda r: _classify_observed_burden(
            int(r["dengue_cases_cumulative"]), float(r["incidence_per_100k"])
        ),
        axis=1,
    )
    div_clean = div_clean.sort_values("dengue_cases_cumulative", ascending=False).reset_index(drop=True)
    div_clean.to_csv(PROCESSED_DATA_DIR / "dghs_division_2026_clean.csv", index=False)

    div_meta = {
        "dataset_key": "dghs_division_2026",
        "source_name": SOURCE_NAME,
        "source_url": SOURCE_URL,
        "date_range": "2026-01-01 to 2026-06-03 (YTD Snapshot)",
        "geographic_level": "Division (8 Administrative Divisions of Bangladesh)",
        "record_count": len(div_clean),
        "missing_count": div_audit["missing_cells"],
        "duplicate_count": div_audit["duplicate_rows"],
        "notes": (
            f"Excluded unverified raw typo row 'Raishahi' ({typo_cases} cases) without inventing/merging "
            "unconfirmed counts; matches DGHS official 8-division mapping."
        ),
    }
    upsert_dataset_metadata(div_meta)
    quality_report["datasets"]["dghs_division_2026"] = div_meta

    # 6. Weekly Division 2026 (W01-W22)
    wdiv_raw = pd.read_csv(DGHS_REPO_RAW_DIR / "dengue_weekly_division_2026.csv")
    wdiv_audit = _audit_df(wdiv_raw, ["year", "week_num", "division"])
    wdiv_clean = wdiv_raw.copy()
    wdiv_clean["division"] = wdiv_clean["division"].replace({"Barisal": "Barishal"})
    wdiv_clean = (
        wdiv_clean[wdiv_clean["division"].isin(DIVISION_BY_NAME.keys())]
        .dropna(subset=["year", "week_num", "division", "dengue_cases"])
        .drop_duplicates(subset=["year", "week_num", "division"])
        .sort_values(["division", "week_num"])
        .reset_index(drop=True)
    )
    wdiv_clean["division_id"] = wdiv_clean["division"].map(lambda n: DIVISION_BY_NAME[n]["id"])
    wdiv_clean["week_num"] = wdiv_clean["week_num"].astype(int)
    wdiv_clean["dengue_cases"] = wdiv_clean["dengue_cases"].astype(int)
    wdiv_clean.to_csv(PROCESSED_DATA_DIR / "dghs_weekly_division_2026_clean.csv", index=False)

    wdiv_meta = {
        "dataset_key": "dghs_weekly_division_2026",
        "source_name": SOURCE_NAME,
        "source_url": SOURCE_URL,
        "date_range": f"2026 W{wdiv_clean['week_num'].min():02d} to W{wdiv_clean['week_num'].max():02d}",
        "geographic_level": "Division (8 Administrative Divisions of Bangladesh)",
        "record_count": len(wdiv_clean),
        "missing_count": wdiv_audit["missing_cells"],
        "duplicate_count": wdiv_audit["duplicate_rows"],
        "notes": "Normalized spelling 'Barisal' -> 'Barishal'. Covers 22 weeks across 8 divisions.",
    }
    upsert_dataset_metadata(wdiv_meta)
    quality_report["datasets"]["dghs_weekly_division_2026"] = wdiv_meta

    report_path = PROCESSED_DATA_DIR / "data_quality_report.json"
    report_path.write_text(json.dumps(quality_report, indent=2), encoding="utf-8")
    return quality_report


if __name__ == "__main__":
    summary = run_dghs_cleaning_pipeline()
    print(json.dumps(summary, indent=2))
