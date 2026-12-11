"""Machine learning readiness assessment and chronological evaluation (Task 4).

Evaluates:
1. District-level (ADM2) ML: DISABLED (0 district historical case rows).
2. Division-level (ADM1) weekly ML experiment (2022-2024):
   Uses verified-aligned secondary DGHS press-release transcriptions
   (Mendeley Dataset A, 10.17632/z5mvwrfgsz.1) + NASA POWER 8-division weather.
   Strict chronological split: Train = 2022-2023, Test = 2024.
3. National-level weekly ML experiment (2023-2025):
   Uses DGHS HEOC national weekly series + NASA POWER central weather.
   Strict chronological split: Train = 2023-2024, Test = 2025.

No fabricated data is ever used, and all limitations are explicitly documented.
"""

import json
import sys
from pathlib import Path
from typing import Any, Dict

import pandas as pd
import requests
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.config import (
    DIVISION_BY_ID,
    NASA_POWER_DAILY_URL,
    NASA_POWER_PARAMS,
    PROCESSED_DATA_DIR,
    RAW_DATA_DIR,
)
from backend.db import utc_now_iso


def fetch_historical_nasa_power_2023_2025() -> pd.DataFrame:
    """Download or load cached 2023-2025 NASA POWER daily weather for central BD (Dhaka coords)."""
    raw_cache = RAW_DATA_DIR / "nasa_power_2023_2025_dhaka.json"
    clean_csv = PROCESSED_DATA_DIR / "nasa_power_2023_2025_weekly.csv"

    if clean_csv.exists():
        return pd.read_csv(clean_csv)

    dhaka = DIVISION_BY_ID["dhaka"]
    if not raw_cache.exists():
        params = {
            "parameters": NASA_POWER_PARAMS,
            "community": "AG",
            "longitude": dhaka["lon"],
            "latitude": dhaka["lat"],
            "start": "20230101",
            "end": "20251231",
            "format": "JSON",
        }
        resp = requests.get(NASA_POWER_DAILY_URL, params=params, timeout=30)
        resp.raise_for_status()
        raw_cache.write_text(resp.text, encoding="utf-8")

    payload = json.loads(raw_cache.read_text(encoding="utf-8"))
    p = payload["properties"]["parameter"]
    rows = []
    for dt_str in sorted(p["T2M"].keys()):
        t2m = p["T2M"][dt_str]
        rain = p["PRECTOTCORR"][dt_str]
        rh = p["RH2M"][dt_str]
        if min(t2m, rain, rh) <= -900:
            continue
        dt = pd.to_datetime(dt_str, format="%Y%m%d")
        iso = dt.isocalendar()
        rows.append(
            {
                "date": dt,
                "year": int(iso.year),
                "week_num": int(iso.week),
                "t2m": float(t2m),
                "precip_mm": float(rain),
                "rh2m": float(rh),
            }
        )

    daily_df = pd.DataFrame(rows)
    weekly_df = (
        daily_df.groupby(["year", "week_num"], as_index=False)
        .agg(
            temp_mean=("t2m", "mean"),
            rain_sum=("precip_mm", "sum"),
            humidity_mean=("rh2m", "mean"),
        )
        .round(2)
    )
    PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)
    weekly_df.to_csv(clean_csv, index=False)
    return weekly_df


def _eval_preds(y_true, y_pred) -> Dict[str, Any]:
    return {
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "macro_f1": round(float(f1_score(y_true, y_pred, average="macro", zero_division=0)), 4),
        "weighted_f1": round(float(f1_score(y_true, y_pred, average="weighted", zero_division=0)), 4),
        "precision_elevated": round(float(precision_score(y_true, y_pred, pos_label=1, zero_division=0)), 4),
        "recall_elevated": round(float(recall_score(y_true, y_pred, pos_label=1, zero_division=0)), 4),
        "confusion_matrix": confusion_matrix(y_true, y_pred, labels=[0, 1]).tolist(),
    }


def _evaluate_division_weekly_experiment() -> Dict[str, Any]:
    """Chronological division-level benchmark (2022-2023 train vs 2024 test)."""
    cases_path = PROCESSED_DATA_DIR / "secondary_division_daily_2022_2024_clean.csv"
    weather_path = PROCESSED_DATA_DIR / "nasa_power_2022_2024_divisions_daily.csv"

    if not cases_path.exists() or not weather_path.exists():
        return {
            "supported": False,
            "reason": "Run backend.data_audit first to align 2022–2024 division daily cases and NASA POWER weather.",
        }

    cases_df = pd.read_csv(cases_path)
    weather_df = pd.read_csv(weather_path)
    weather_df = weather_df[weather_df["sentinel_missing"] == False].copy()  # noqa: E712

    merged = cases_df.merge(
        weather_df[["division_id", "date", "t2m", "precip_mm", "rh2m"]],
        on=["division_id", "date"],
        how="inner",
    )
    dt = pd.to_datetime(merged["date"])
    iso = dt.dt.isocalendar()
    merged["iso_year"] = iso.year.astype(int)
    merged["iso_week"] = iso.week.astype(int)

    # Keep complete ISO years 2022-2024 (drop boundary edge weeks belonging to 2021/2025)
    merged = merged[merged["iso_year"].isin([2022, 2023, 2024])].copy()

    weekly = (
        merged.groupby(["division_id", "division", "iso_year", "iso_week"], as_index=False)
        .agg(
            dengue_cases=("dengue_cases", "sum"),
            days_in_week=("date", "count"),
            temp_mean=("t2m", "mean"),
            rain_sum=("precip_mm", "sum"),
            humidity_mean=("rh2m", "mean"),
        )
        .sort_values(["division_id", "iso_year", "iso_week"])
        .reset_index(drop=True)
    )
    # Keep full 7-day weeks only
    weekly = weekly[weekly["days_in_week"] == 7].copy()

    # Strictly past-only lag engineering per division (no cross-division or future leakage)
    grp = weekly.groupby("division_id", group_keys=False)
    weekly["lag_1w_cases"] = grp["dengue_cases"].shift(1)
    weekly["lag_2w_cases"] = grp["dengue_cases"].shift(2)
    weekly["lag_4w_cases"] = grp["dengue_cases"].shift(4)
    weekly["rolling_4w_cases"] = grp["dengue_cases"].transform(lambda s: s.shift(1).rolling(4).mean())
    weekly["lag_2w_temp"] = grp["temp_mean"].shift(2)
    weekly["lag_2w_rain"] = grp["rain_sum"].shift(2)
    weekly["lag_2w_humidity"] = grp["humidity_mean"].shift(2)
    weekly["rolling_4w_rain"] = grp["rain_sum"].transform(lambda s: s.shift(1).rolling(4).sum())

    model_df = weekly.dropna().reset_index(drop=True)

    train_df = model_df[model_df["iso_year"] <= 2023].copy()
    test_df = model_df[model_df["iso_year"] == 2024].copy()

    # Threshold strictly learned from 2022-2023 training data median
    threshold = float(train_df["dengue_cases"].median())
    train_y = (train_df["dengue_cases"] >= threshold).astype(int)
    test_y = (test_df["dengue_cases"] >= threshold).astype(int)

    feature_cols = [
        "lag_1w_cases",
        "lag_2w_cases",
        "lag_4w_cases",
        "rolling_4w_cases",
        "lag_2w_temp",
        "lag_2w_rain",
        "lag_2w_humidity",
        "rolling_4w_rain",
    ]
    X_train = train_df[feature_cols]
    X_test = test_df[feature_cols]

    dummy = DummyClassifier(strategy="most_frequent")
    dummy.fit(X_train, train_y)
    dummy_pred = dummy.predict(X_test)

    persistence_pred = (test_df["lag_1w_cases"] >= threshold).astype(int)

    logreg = Pipeline(
        [
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(max_iter=1000, random_state=42)),
        ]
    )
    logreg.fit(X_train, train_y)
    logreg_pred = logreg.predict(X_test)

    rf = RandomForestClassifier(
        n_estimators=200, max_depth=6, min_samples_leaf=5, random_state=42
    )
    rf.fit(X_train, train_y)
    rf_pred = rf.predict(X_test)

    rf_importances = {
        col: round(float(imp), 4)
        for col, imp in sorted(
            zip(feature_cols, rf.feature_importances_), key=lambda x: x[1], reverse=True
        )
    }

    return {
        "supported": True,
        "scope": "Division-level (8 ADM1 divisions) weekly chronological experiment (Secondary DGHS Press-Release Transcription + NASA POWER)",
        "data_source": "Mendeley Dataset A (DOI: 10.17632/z5mvwrfgsz.1, CC BY 4.0) + NASA POWER Daily API",
        "target_definition": f"Elevated Division Week (weekly_cases >= {int(round(threshold))}, derived strictly from 2022–2023 training median)",
        "split_strategy": "Chronological split (Train: 2022–2023, Test: 2024) — grouped per division, no random shuffling",
        "train_rows": int(len(train_df)),
        "test_rows": int(len(test_df)),
        "train_positive_rate": round(float(train_y.mean()), 4),
        "test_positive_rate": round(float(test_y.mean()), 4),
        "features_used": feature_cols,
        "models": {
            "most_frequent_baseline": _eval_preds(test_y, dummy_pred),
            "persistence_lag1_baseline": _eval_preds(test_y, persistence_pred),
            "logistic_regression": _eval_preds(test_y, logreg_pred),
            "random_forest": _eval_preds(test_y, rf_pred),
        },
        "random_forest_feature_importances": rf_importances,
        "limitations": [
            "Uses secondary third-party transcription of DGHS daily press releases (2022–2024) rather than an official live DGHS division API.",
            "Trained on 2022–2023 (including the record 2023 epidemic) and tested on 2024; 2025–2026 live division daily ground truth is not yet connected for live forecasting.",
            "Weather is sampled at division-capital centroids, which smooths intra-division microclimates.",
            "Hospitalized admission counts reflect healthcare-seeking behavior and reporting lag rather than total community infections.",
        ],
    }


def _evaluate_national_weekly_experiment() -> Dict[str, Any]:
    """Chronological national-level weekly benchmark (2023-2024 train vs 2025 test)."""
    weekly_nat_path = PROCESSED_DATA_DIR / "dghs_weekly_national_clean.csv"
    nat_df = pd.read_csv(weekly_nat_path)

    try:
        weather_weekly = fetch_historical_nasa_power_2023_2025()
    except Exception as exc:
        return {
            "supported": False,
            "status": f"Could not align NASA POWER 2023–2025 weather ({exc}).",
        }

    merged = nat_df.merge(weather_weekly, on=["year", "week_num"], how="inner")
    merged = merged.sort_values(["year", "week_num"]).reset_index(drop=True)

    merged["lag_1w_cases"] = merged["dengue_cases"].shift(1)
    merged["lag_2w_cases"] = merged["dengue_cases"].shift(2)
    merged["lag_4w_cases"] = merged["dengue_cases"].shift(4)
    merged["rolling_4w_cases"] = merged["dengue_cases"].shift(1).rolling(4).mean()
    merged["lag_2w_temp"] = merged["temp_mean"].shift(2)
    merged["lag_2w_rain"] = merged["rain_sum"].shift(2)
    merged["lag_2w_humidity"] = merged["humidity_mean"].shift(2)
    merged["rolling_4w_rain"] = merged["rain_sum"].shift(1).rolling(4).sum()

    model_df = merged.dropna().reset_index(drop=True)
    train_df = model_df[model_df["year"] <= 2024].copy()
    test_df = model_df[model_df["year"] == 2025].copy()

    threshold = float(train_df["dengue_cases"].median())
    train_y = (train_df["dengue_cases"] >= threshold).astype(int)
    test_y = (test_df["dengue_cases"] >= threshold).astype(int)

    feature_cols = [
        "lag_1w_cases",
        "lag_2w_cases",
        "lag_4w_cases",
        "rolling_4w_cases",
        "lag_2w_temp",
        "lag_2w_rain",
        "lag_2w_humidity",
        "rolling_4w_rain",
    ]
    X_train = train_df[feature_cols]
    X_test = test_df[feature_cols]

    dummy = DummyClassifier(strategy="most_frequent")
    dummy.fit(X_train, train_y)
    dummy_pred = dummy.predict(X_test)
    persistence_pred = (test_df["lag_1w_cases"] >= threshold).astype(int)

    logreg = Pipeline(
        [
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(max_iter=1000, random_state=42)),
        ]
    )
    logreg.fit(X_train, train_y)
    logreg_pred = logreg.predict(X_test)

    rf = RandomForestClassifier(
        n_estimators=200, max_depth=5, min_samples_leaf=3, random_state=42
    )
    rf.fit(X_train, train_y)
    rf_pred = rf.predict(X_test)

    rf_importances = {
        col: round(float(imp), 4)
        for col, imp in sorted(
            zip(feature_cols, rf.feature_importances_), key=lambda x: x[1], reverse=True
        )
    }

    return {
        "supported": True,
        "scope": "National-level weekly classification prototype (DGHS HEOC 2023–2025)",
        "target_definition": f"Elevated National Week (dengue_cases >= {int(round(threshold))} cases, derived strictly from 2023–2024 training median)",
        "split_strategy": "Chronological split (Train: 2023–2024, Test: 2025) — no random shuffling",
        "train_rows": int(len(train_df)),
        "test_rows": int(len(test_df)),
        "train_positive_rate": round(float(train_y.mean()), 4),
        "test_positive_rate": round(float(test_y.mean()), 4),
        "features_used": feature_cols,
        "models": {
            "most_frequent_baseline": _eval_preds(test_y, dummy_pred),
            "persistence_lag1_baseline": _eval_preds(test_y, persistence_pred),
            "logistic_regression": _eval_preds(test_y, logreg_pred),
            "random_forest": _eval_preds(test_y, rf_pred),
        },
        "random_forest_feature_importances": rf_importances,
        "limitations": [
            f"Small sample size ({len(train_df)} train weeks, {len(test_df)} test weeks) across only 3 calendar years (2023–2025).",
            "National aggregate only: weather taken from central Bangladesh (Dhaka coordinates) cannot represent regional spatial heterogeneity.",
            "Hospitalized DGHS admissions reflect reporting delays and exclude mild non-hospitalized infections.",
        ],
    }


def run_ml_assessment() -> Dict[str, Any]:
    """Run district feasibility audit + division & national chronological experiments."""
    weekly_div_path = PROCESSED_DATA_DIR / "dghs_weekly_division_2026_clean.csv"
    div_2026_df = pd.read_csv(weekly_div_path)

    division_experiment = _evaluate_division_weekly_experiment()
    national_experiment = _evaluate_national_weekly_experiment()

    report: Dict[str, Any] = {
        "generated_at": utc_now_iso(),
        "district_level_ml": {
            "supported": False,
            "available_rows": 0,
            "reason": (
                "No verified 64-district historical time-series is present in data/raw/. District-level "
                "predictions remain strictly disabled."
            ),
        },
        "division_official_2026_only_status": {
            "supported_for_live_forecasting": False,
            "available_rows": int(len(div_2026_df)),
            "date_coverage": "2026 W01–W22 only (22 off-peak weeks across 8 divisions)",
            "reason": (
                "Official DGHS division weekly snapshot covers only Jan–Jun 2026, which is insufficient "
                "for live 2026 outbreak deployment. Division ML evaluation below uses the aligned 2022–2024 "
                "secondary press-release transcription solely as an offline chronological benchmark."
            ),
        },
        "division_weekly_experiment": division_experiment,
        "national_weekly_experiment": national_experiment,
    }

    out_path = PROCESSED_DATA_DIR / "ml_evaluation_report.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    res = run_ml_assessment()
    print(json.dumps(res, indent=2))
