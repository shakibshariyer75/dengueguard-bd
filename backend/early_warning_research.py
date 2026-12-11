"""True 2-to-4-Week-Ahead Early Warning Research Experiment (Tasks 2, 3, 4 & 5).

Evaluates whether NASA POWER weather (temperature, rainfall, humidity) adds genuine
predictive value beyond historical dengue case counts at 2-, 3-, and 4-week horizons.

Strict anti-leakage rules:
- All features use only information available at prediction time t (grouped by division).
- Outbreak threshold (75th percentile of weekly division cases) is computed strictly
  on the 2022-2023 training split.
- All scalers and classifiers are fit exclusively on 2022-2023 and evaluated on
  chronologically unseen 2024 division-weeks.
"""

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    balanced_accuracy_score,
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

from backend.config import PROCESSED_DATA_DIR
from backend.db import utc_now_iso

DENGUE_FEATURES = [
    "cases_t",
    "cases_t_minus_1",
    "cases_t_minus_2",
    "cases_t_minus_3",
    "rolling_4w_cases_t",
    "case_momentum_1w",
]

WEATHER_FEATURES = [
    "temp_mean_t",
    "rain_sum_t",
    "humidity_mean_t",
    "temp_mean_t_minus_1",
    "rain_sum_t_minus_1",
    "humidity_mean_t_minus_1",
    "rolling_4w_temp_t",
    "rolling_4w_rain_t",
    "rolling_4w_humidity_t",
]


def build_weekly_division_panel() -> pd.DataFrame:
    """Build complete 7-day ISO week panel (2022-2024) aligning Dataset A + NASA POWER."""
    cases_path = PROCESSED_DATA_DIR / "secondary_division_daily_2022_2024_clean.csv"
    weather_path = PROCESSED_DATA_DIR / "nasa_power_2022_2024_divisions_daily.csv"
    if not cases_path.exists() or not weather_path.exists():
        raise FileNotFoundError(
            "Missing aligned 2022-2024 CSVs. Run backend.data_audit first."
        )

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
    merged = merged[merged["iso_year"].isin([2022, 2023, 2024])].copy()

    weekly = (
        merged.groupby(["division_id", "division", "iso_year", "iso_week"], as_index=False)
        .agg(
            dengue_cases=("dengue_cases", "sum"),
            days_in_week=("date", "count"),
            week_end_date=("date", "max"),
            temp_mean=("t2m", "mean"),
            rain_sum=("precip_mm", "sum"),
            humidity_mean=("rh2m", "mean"),
        )
        .sort_values(["division_id", "iso_year", "iso_week"])
        .reset_index(drop=True)
    )
    weekly = weekly[weekly["days_in_week"] == 7].reset_index(drop=True)

    # Prediction-time (week t) predictors strictly using t and past weeks (t-1..t-3)
    grp = weekly.groupby("division_id", group_keys=False)
    weekly["cases_t"] = weekly["dengue_cases"]
    weekly["cases_t_minus_1"] = grp["dengue_cases"].shift(1)
    weekly["cases_t_minus_2"] = grp["dengue_cases"].shift(2)
    weekly["cases_t_minus_3"] = grp["dengue_cases"].shift(3)
    weekly["rolling_4w_cases_t"] = grp["dengue_cases"].transform(lambda s: s.rolling(4).mean())
    weekly["case_momentum_1w"] = (weekly["cases_t"] - weekly["cases_t_minus_1"]) / (
        weekly["cases_t_minus_1"] + 1.0
    )

    weekly["temp_mean_t"] = weekly["temp_mean"]
    weekly["rain_sum_t"] = weekly["rain_sum"]
    weekly["humidity_mean_t"] = weekly["humidity_mean"]
    weekly["temp_mean_t_minus_1"] = grp["temp_mean"].shift(1)
    weekly["rain_sum_t_minus_1"] = grp["rain_sum"].shift(1)
    weekly["humidity_mean_t_minus_1"] = grp["humidity_mean"].shift(1)
    weekly["rolling_4w_temp_t"] = grp["temp_mean"].transform(lambda s: s.rolling(4).mean())
    weekly["rolling_4w_rain_t"] = grp["rain_sum"].transform(lambda s: s.rolling(4).sum())
    weekly["rolling_4w_humidity_t"] = grp["humidity_mean"].transform(lambda s: s.rolling(4).mean())

    return weekly


def _compute_metrics(y_true: np.ndarray, y_pred: np.ndarray, y_prob: np.ndarray) -> Dict[str, Any]:
    return {
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "precision": round(float(precision_score(y_true, y_pred, pos_label=1, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_pred, pos_label=1, zero_division=0)), 4),
        "macro_f1": round(float(f1_score(y_true, y_pred, average="macro", zero_division=0)), 4),
        "balanced_accuracy": round(float(balanced_accuracy_score(y_true, y_pred)), 4),
        "pr_auc": round(float(average_precision_score(y_true, y_prob)), 4),
        "confusion_matrix": confusion_matrix(y_true, y_pred, labels=[0, 1]).tolist(),
    }


def _evaluate_horizon(weekly: pd.DataFrame, horizon: int) -> Dict[str, Any]:
    """Run chronological validation & 2024 holdout test for horizon h weeks ahead."""
    df = weekly.copy()
    grp = df.groupby("division_id", group_keys=False)
    df["future_cases"] = grp["dengue_cases"].shift(-horizon)
    df["target_year"] = grp["iso_year"].shift(-horizon)

    required_cols = DENGUE_FEATURES + WEATHER_FEATURES + ["future_cases", "target_year"]
    df = df.dropna(subset=required_cols).reset_index(drop=True)

    # Strict chronological split by TARGET year (prediction target occurs in target_year)
    train_df = df[df["target_year"] <= 2023].copy()
    test_df = df[df["target_year"] == 2024].copy()

    # Outbreak threshold derived STRICTLY from 2022-2023 training observations (P75)
    threshold_train = float(train_df["dengue_cases"].quantile(0.75))
    y_train = (train_df["future_cases"] >= threshold_train).astype(int).to_numpy()
    y_test = (test_df["future_cases"] >= threshold_train).astype(int).to_numpy()

    # Chronological validation sub-check within training period (2022 -> 2023)
    val_tr = train_df[train_df["target_year"] == 2022]
    val_te = train_df[train_df["target_year"] == 2023]
    val_thresh = float(val_tr["dengue_cases"].quantile(0.75))
    val_y_tr = (val_tr["future_cases"] >= val_thresh).astype(int).to_numpy()
    val_y_te = (val_te["future_cases"] >= val_thresh).astype(int).to_numpy()
    val_rf = RandomForestClassifier(
        n_estimators=150, max_depth=6, min_samples_leaf=5, class_weight="balanced_subsample", random_state=42
    )
    val_rf.fit(val_tr[DENGUE_FEATURES + WEATHER_FEATURES], val_y_tr)
    val_prob = val_rf.predict_proba(val_te[DENGUE_FEATURES + WEATHER_FEATURES])[:, 1]
    val_pred = val_rf.predict(val_te[DENGUE_FEATURES + WEATHER_FEATURES])

    # A. Persistence Baseline (predicts future t+h elevated iff current week t >= threshold_train)
    persist_pred = (test_df["cases_t"] >= threshold_train).astype(int).to_numpy()
    persist_prob = persist_pred.astype(float)

    # B. Historical Dengue-Only (Logistic Regression)
    lr_dengue = Pipeline(
        [
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(max_iter=1000, class_weight="balanced", random_state=42)),
        ]
    )
    lr_dengue.fit(train_df[DENGUE_FEATURES], y_train)
    b_pred = lr_dengue.predict(test_df[DENGUE_FEATURES])
    b_prob = lr_dengue.predict_proba(test_df[DENGUE_FEATURES])[:, 1]

    # C. Weather-Only (Logistic Regression)
    lr_weather = Pipeline(
        [
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(max_iter=1000, class_weight="balanced", random_state=42)),
        ]
    )
    lr_weather.fit(train_df[WEATHER_FEATURES], y_train)
    c_pred = lr_weather.predict(test_df[WEATHER_FEATURES])
    c_prob = lr_weather.predict_proba(test_df[WEATHER_FEATURES])[:, 1]

    # D. Combined Weather + Historical Dengue (Logistic Regression)
    combined_cols = DENGUE_FEATURES + WEATHER_FEATURES
    lr_combined = Pipeline(
        [
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(max_iter=1000, class_weight="balanced", random_state=42)),
        ]
    )
    lr_combined.fit(train_df[combined_cols], y_train)
    d_pred = lr_combined.predict(test_df[combined_cols])
    d_prob = lr_combined.predict_proba(test_df[combined_cols])[:, 1]

    # E. Random Forest (Combined Weather + Historical Dengue) + Dengue-only / Weather-only ablations
    rf_params = {
        "n_estimators": 150,
        "max_depth": 6,
        "min_samples_leaf": 5,
        "class_weight": "balanced_subsample",
        "random_state": 42,
    }
    rf_combined = RandomForestClassifier(**rf_params)
    rf_combined.fit(train_df[combined_cols], y_train)
    e_pred = rf_combined.predict(test_df[combined_cols])
    e_prob = rf_combined.predict_proba(test_df[combined_cols])[:, 1]

    rf_dengue = RandomForestClassifier(**rf_params)
    rf_dengue.fit(train_df[DENGUE_FEATURES], y_train)
    rf_d_pred = rf_dengue.predict(test_df[DENGUE_FEATURES])
    rf_d_prob = rf_dengue.predict_proba(test_df[DENGUE_FEATURES])[:, 1]

    rf_weather = RandomForestClassifier(**rf_params)
    rf_weather.fit(train_df[WEATHER_FEATURES], y_train)
    rf_w_pred = rf_weather.predict(test_df[WEATHER_FEATURES])
    rf_w_prob = rf_weather.predict_proba(test_df[WEATHER_FEATURES])[:, 1]

    # Task 5: Explainable AI (Gini importance + Permutation importance on 2024 holdout test set)
    gini_map = {
        col: round(float(imp), 4)
        for col, imp in zip(combined_cols, rf_combined.feature_importances_)
    }
    gini_sorted = dict(sorted(gini_map.items(), key=lambda x: x[1], reverse=True))

    perm = permutation_importance(
        rf_combined,
        test_df[combined_cols],
        y_test,
        scoring="average_precision",
        n_repeats=15,
        random_state=42,
    )
    perm_map = {
        col: {
            "mean_drop_pr_auc": round(float(m), 4),
            "std": round(float(s), 4),
            "group": "weather" if col in WEATHER_FEATURES else "historical_dengue",
        }
        for col, m, s in sorted(
            zip(combined_cols, perm.importances_mean, perm.importances_std),
            key=lambda x: x[1],
            reverse=True,
        )
    }

    gini_weather_share = round(
        sum(gini_map[c] for c in WEATHER_FEATURES) / max(sum(gini_map.values()), 1e-9) * 100, 1
    )
    gini_dengue_share = round(100.0 - gini_weather_share, 1)

    pos_perm_weather = sum(max(0.0, perm_map[c]["mean_drop_pr_auc"]) for c in WEATHER_FEATURES)
    pos_perm_dengue = sum(max(0.0, perm_map[c]["mean_drop_pr_auc"]) for c in DENGUE_FEATURES)
    total_pos_perm = pos_perm_weather + pos_perm_dengue
    perm_weather_share = round(pos_perm_weather / total_pos_perm * 100, 1) if total_pos_perm > 0 else 0.0
    perm_dengue_share = round(pos_perm_dengue / total_pos_perm * 100, 1) if total_pos_perm > 0 else 0.0

    lr_d_metrics = _compute_metrics(y_test, b_pred, b_prob)
    lr_comb_metrics = _compute_metrics(y_test, d_pred, d_prob)
    rf_d_metrics = _compute_metrics(y_test, rf_d_pred, rf_d_prob)
    rf_comb_metrics = _compute_metrics(y_test, e_pred, e_prob)

    return {
        "horizon_weeks": horizon,
        "target_definition": f"Future Week (t+{horizon}) High-Burden Outbreak (>= {int(round(threshold_train))} cases; 2022–2023 training P75)",
        "train_rows": int(len(train_df)),
        "test_rows": int(len(test_df)),
        "class_imbalance": {
            "train_positive_rate": round(float(y_train.mean()), 4),
            "test_positive_rate": round(float(y_test.mean()), 4),
            "random_baseline_pr_auc": round(float(y_test.mean()), 4),
        },
        "chronological_validation_2022_to_2023": _compute_metrics(val_y_te, val_pred, val_prob),
        "models": {
            "A_persistence_baseline": _compute_metrics(y_test, persist_pred, persist_prob),
            "B_dengue_only_logreg": lr_d_metrics,
            "C_weather_only_logreg": _compute_metrics(y_test, c_pred, c_prob),
            "D_combined_logreg": lr_comb_metrics,
            "E_combined_random_forest": rf_comb_metrics,
        },
        "rf_ablation_comparison": {
            "rf_dengue_only": rf_d_metrics,
            "rf_weather_only": _compute_metrics(y_test, rf_w_pred, rf_w_prob),
            "rf_combined": rf_comb_metrics,
        },
        "climate_contribution_evidence": {
            "logreg_delta_pr_auc_combined_vs_dengue_only": round(
                lr_comb_metrics["pr_auc"] - lr_d_metrics["pr_auc"], 4
            ),
            "logreg_delta_macro_f1_combined_vs_dengue_only": round(
                lr_comb_metrics["macro_f1"] - lr_d_metrics["macro_f1"], 4
            ),
            "rf_delta_pr_auc_combined_vs_dengue_only": round(
                rf_comb_metrics["pr_auc"] - rf_d_metrics["pr_auc"], 4
            ),
            "rf_delta_macro_f1_combined_vs_dengue_only": round(
                rf_comb_metrics["macro_f1"] - rf_d_metrics["macro_f1"], 4
            ),
            "gini_weather_share_pct": gini_weather_share,
            "gini_historical_dengue_share_pct": gini_dengue_share,
            "permutation_weather_share_pct": perm_weather_share,
            "permutation_historical_dengue_share_pct": perm_dengue_share,
        },
        "explainability": {
            "rf_gini_importances": gini_sorted,
            "rf_permutation_importance_pr_auc": perm_map,
            "causation_disclaimer": (
                "Feature importance and permutation importance measure predictive association within "
                "this historical dataset and MUST NOT be interpreted as biological causation."
            ),
        },
    }


def run_early_warning_research() -> Dict[str, Any]:
    """Run full 2-, 3-, and 4-week-ahead early warning evaluation."""
    weekly = build_weekly_division_panel()
    horizons = {
        f"{h}w_ahead": _evaluate_horizon(weekly, h) for h in (2, 3, 4)
    }

    report = {
        "generated_at": utc_now_iso(),
        "model_version": "ew-research-v1",
        "geographic_coverage": "8 Official Divisions of Bangladesh (ADM1); 64-district (ADM2) data unavailable",
        "training_period": "2022-W01 to 2023-W52 (thresholds & scalers fit on 2022–2023 only)",
        "test_period": "2024-W01 to 2024-W52 (chronological holdout)",
        "last_observation_date_in_panel": str(weekly["week_end_date"].max()),
        "data_sources": [
            "Mendeley Dataset A (DOI: 10.17632/z5mvwrfgsz.1, CC BY 4.0) — Secondary daily transcription of DGHS press releases (2022–2024)",
            "NASA POWER Daily Weather API (T2M, PRECTOTCORR, RH2M) at division-capital coordinates",
        ],
        "live_deployment_status": {
            "live_forecasting_enabled": False,
            "reason": (
                "Live 2026 DGHS endpoint (heoc_dengue_v1.php) returned HTTP 404 and the archived "
                "division weekly snapshot ends at 2026-W22 (early June 2026). Without current weekly "
                "observations for late 2026, live 2–4 week ahead predictions cannot be generated safely "
                "and remain disabled in production advisories."
            ),
        },
        "horizons": horizons,
        "limitations": [
            "Secondary transcription source: Dataset A reflects third-party transcription of DGHS daily press releases (2022–2024), not a direct official DGHS division API.",
            "Geographic aggregation: Division-level totals mask district/ward hotspots, and NASA POWER weather is sampled at division-capital coordinates.",
            "Training period covers 2022–2023 (including Bangladesh's extreme 2023 epidemic) tested against 2024; generalization to future shifts in viral serotypes or healthcare reporting is not guaranteed.",
            "Hospitalized DGHS admissions omit mild home-managed infections and carry reporting lags.",
        ],
    }

    PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)
    out_path = PROCESSED_DATA_DIR / "early_warning_research.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    res = run_early_warning_research()
    print(json.dumps(res, indent=2))
