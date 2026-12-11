"""Gated Live Inference Safety Service (Task 4).

A live forecast is generated ONLY when ALL 6 safety gates pass:
1. Requested horizon is supported and its joblib artifact exists.
2. Serialized model calibration is verified acceptable.
3. Current validated division weekly observations (>= 4 contiguous weeks) exist in SQLite.
4. Latest observation date is sufficiently recent (<= MAX_OBSERVATION_STALENESS_DAYS).
5. Aligned NASA POWER daily weather is available for those exact 4 weeks.
6. Built feature vector passes strict schema and domain validation.

Never substitutes historical 2024 benchmark metrics for live prediction confidence.
"""

from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional

import joblib
import numpy as np
import pandas as pd

from backend.config import (
    BANGLADESH_DIVISIONS,
    DIVISION_BY_ID,
    MAX_OBSERVATION_STALENESS_DAYS,
    MODELS_DIR,
    SUPPORTED_FORECAST_HORIZONS,
)
from backend.db import get_division_weekly_observations
from backend.weather_service import fetch_nasa_power_weather


def _load_model_artifact(horizon: int) -> Optional[Dict[str, Any]]:
    if horizon not in SUPPORTED_FORECAST_HORIZONS:
        return None
    path = MODELS_DIR / f"ew_research_v1_{horizon}w.joblib"
    if not path.exists():
        return None
    return joblib.load(path)


def _are_weeks_contiguous(obs_rows: List[Dict[str, Any]]) -> bool:
    if len(obs_rows) < 4:
        return False
    last_four = obs_rows[-4:]
    mondays = [
        date.fromisocalendar(r["iso_year"], r["iso_week"], 1) for r in last_four
    ]
    return all((mondays[i + 1] - mondays[i]).days == 7 for i in range(3))


def _aggregate_weather_by_iso_week(daily_rows: List[Dict[str, Any]]) -> Dict[tuple, Dict[str, float]]:
    if not daily_rows:
        return {}
    df = pd.DataFrame(daily_rows)
    dt = pd.to_datetime(df["obs_date"], errors="coerce")
    df = df[dt.notna()].copy()
    iso = dt[dt.notna()].dt.isocalendar()
    df["iso_year"] = iso.year.astype(int)
    df["iso_week"] = iso.week.astype(int)

    grouped = (
        df.groupby(["iso_year", "iso_week"], as_index=False)
        .agg(
            temp_mean=("t2m", "mean"),
            rain_sum=("precip_mm", "sum"),
            humidity_mean=("rh2m", "mean"),
            day_count=("obs_date", "count"),
        )
    )
    result: Dict[tuple, Dict[str, float]] = {}
    for _, r in grouped.iterrows():
        if int(r["day_count"]) >= 4:
            result[(int(r["iso_year"]), int(r["iso_week"]))] = {
                "temp_mean": float(r["temp_mean"]),
                "rain_sum": float(r["rain_sum"]),
                "humidity_mean": float(r["humidity_mean"]),
            }
    return result


def _validate_feature_vector(
    vec: Dict[str, float], schema: Dict[str, Any]
) -> Optional[str]:
    ordered = schema.get("ordered_features", [])
    constraints = schema.get("constraints", {})

    for col in ordered:
        if col not in vec:
            return f"Missing required feature '{col}'."
        val = vec[col]
        if val is None or not np.isfinite(val):
            return f"Non-finite or missing value for '{col}'."

    for col in constraints.get("cases_non_negative", []):
        if vec[col] < 0:
            return f"Invalid negative case feature '{col}': {vec[col]}."
    for col in constraints.get("rain_non_negative", []):
        if vec[col] < 0:
            return f"Invalid negative rainfall feature '{col}': {vec[col]}."
    for col in constraints.get("humidity_range_0_100", []):
        if not (0.0 <= vec[col] <= 100.0):
            return f"Humidity '{col}' out of [0, 100]: {vec[col]}."
    return None


def check_live_forecast_readiness(
    division_id: str = "dhaka",
    horizon: int = 2,
    reference_date: Optional[date] = None,
) -> Dict[str, Any]:
    """Inspect all 6 safety gates for a division and horizon without faking output."""
    ref_today = reference_date or datetime.now(timezone.utc).date()
    div = DIVISION_BY_ID.get((division_id or "").lower())

    gates = {
        "model_supported": False,
        "calibration_acceptable": False,
        "current_data_available": False,
        "observation_recent": False,
        "weather_features_available": False,
        "schema_valid": False,
    }
    reasons: List[str] = []

    artifact = _load_model_artifact(horizon)
    if artifact is not None:
        gates["model_supported"] = True
        cal_ok = bool(artifact.get("calibration_metadata", {}).get("calibration_acceptable"))
        gates["calibration_acceptable"] = cal_ok
        if not cal_ok:
            reasons.append("Serialized model calibration did not pass reliability threshold.")
    else:
        reasons.append(f"Unsupported forecast horizon ({horizon}w) or missing joblib artifact.")

    if not div:
        reasons.append(f"Unknown division '{division_id}'.")
        return {
            "forecast_available": False,
            "status": "unavailable",
            "division_id": division_id,
            "horizon_weeks": horizon,
            "gates": gates,
            "failed_gates": [k for k, v in gates.items() if not v],
            "reasons": reasons,
        }

    obs_rows = get_division_weekly_observations(div["id"], limit_weeks=8)
    if len(obs_rows) >= 4 and _are_weeks_contiguous(obs_rows):
        gates["current_data_available"] = True
        last_4 = obs_rows[-4:]
        latest_end = datetime.strptime(last_4[-1]["week_end_date"], "%Y-%m-%d").date()
        age_days = (ref_today - latest_end).days
        if 0 <= age_days <= MAX_OBSERVATION_STALENESS_DAYS:
            gates["observation_recent"] = True
        else:
            reasons.append(
                f"Latest uploaded observation for {div['name']} ({latest_end}) is {age_days} days old "
                f"(limit: {MAX_OBSERVATION_STALENESS_DAYS} days)."
            )

        weather_res = fetch_nasa_power_weather(div["id"], days=42, force_refresh=False)
        if weather_res.get("available"):
            weekly_weather = _aggregate_weather_by_iso_week(weather_res.get("daily", []))
            needed_keys = [(r["iso_year"], r["iso_week"]) for r in last_4]
            if all(k in weekly_weather for k in needed_keys):
                gates["weather_features_available"] = True
                w0, w1, w2, w3 = [weekly_weather[k] for k in needed_keys]
                c_t3, c_t2, c_t1, c_t = [float(r["dengue_cases"]) for r in last_4]
                vec = {
                    "cases_t": c_t,
                    "cases_t_minus_1": c_t1,
                    "cases_t_minus_2": c_t2,
                    "cases_t_minus_3": c_t3,
                    "rolling_4w_cases_t": (c_t + c_t1 + c_t2 + c_t3) / 4.0,
                    "case_momentum_1w": (c_t - c_t1) / (c_t1 + 1.0),
                    "temp_mean_t": w3["temp_mean"],
                    "rain_sum_t": w3["rain_sum"],
                    "humidity_mean_t": w3["humidity_mean"],
                    "temp_mean_t_minus_1": w2["temp_mean"],
                    "rain_sum_t_minus_1": w2["rain_sum"],
                    "humidity_mean_t_minus_1": w2["humidity_mean"],
                    "rolling_4w_temp_t": (w0["temp_mean"] + w1["temp_mean"] + w2["temp_mean"] + w3["temp_mean"]) / 4.0,
                    "rolling_4w_rain_t": w0["rain_sum"] + w1["rain_sum"] + w2["rain_sum"] + w3["rain_sum"],
                    "rolling_4w_humidity_t": (w0["humidity_mean"] + w1["humidity_mean"] + w2["humidity_mean"] + w3["humidity_mean"]) / 4.0,
                }
                if artifact is not None:
                    schema_err = _validate_feature_vector(vec, artifact["feature_schema"])
                    if schema_err is None:
                        gates["schema_valid"] = True
                    else:
                        reasons.append(schema_err)
                else:
                    vec = None
            else:
                vec = None
                reasons.append("NASA POWER weather coverage is incomplete for the 4 recent observation weeks.")
        else:
            vec = None
            reasons.append(f"NASA POWER weather unavailable: {weather_res.get('error', 'unknown error')}.")
    else:
        vec = None
        reasons.append(
            f"Fewer than 4 contiguous current weekly observations uploaded for {div['name']} division "
            f"(found {len(obs_rows)}). Live forecasting requires admin-ingested recent weekly data."
        )

    all_ok = all(gates.values())
    return {
        "forecast_available": all_ok,
        "status": "ready" if all_ok else "unavailable",
        "division": div,
        "horizon_weeks": horizon,
        "gates": gates,
        "failed_gates": [k for k, v in gates.items() if not v],
        "reasons": reasons,
        "_internal": {
            "artifact": artifact,
            "feature_vector": vec if all_ok else None,
            "latest_obs": obs_rows[-1] if obs_rows else None,
        },
    }


def generate_live_forecast(
    division_id: str,
    horizon: int,
    reference_date: Optional[date] = None,
) -> Dict[str, Any]:
    """Run live calibrated inference ONLY if all 6 safety gates pass."""
    readiness = check_live_forecast_readiness(
        division_id=division_id, horizon=horizon, reference_date=reference_date
    )
    internal = readiness.pop("_internal", {})

    if not readiness["forecast_available"]:
        return readiness

    artifact = internal["artifact"]
    vec = internal["feature_vector"]
    latest_obs = internal["latest_obs"]

    ordered = artifact["feature_schema"]["ordered_features"]
    X_live = pd.DataFrame([[vec[c] for c in ordered]], columns=ordered)
    prob = float(artifact["preprocessing_pipeline"].predict_proba(X_live)[0, 1])

    if prob >= 0.70:
        tier = "High"
    elif prob >= 0.35:
        tier = "Moderate"
    else:
        tier = "Low"

    return {
        "forecast_available": True,
        "status": "predicted",
        "prediction_kind": "Calibrated Forward Forecast (Not Historical Observation)",
        "division": readiness["division"],
        "horizon_weeks": horizon,
        "model_version": artifact["model_version"],
        "training_period": artifact["training_period"],
        "last_observation_week": f"{latest_obs['iso_year']}-W{latest_obs['iso_week']:02d}",
        "last_observation_date": latest_obs["week_end_date"],
        "threshold_cases": artifact["threshold"],
        "predicted_outbreak_probability": round(prob, 4),
        "predicted_risk_tier": tier,
        "calibration_metadata": {
            "method": artifact["calibration_metadata"]["calibration_method"],
            "holdout_brier_score": artifact["calibration_metadata"]["holdout_2024"]["calibrated_sigmoid_rf"]["brier_score"],
            "note": "Probability reflects Platt-scaled Random Forest output trained on 2022–2023 secondary DGHS transcriptions.",
        },
        "gates": readiness["gates"],
    }


def get_system_readiness_summary() -> Dict[str, Any]:
    """Summarize live forecast readiness across all 8 divisions for UI transparency."""
    statuses = []
    for div in BANGLADESH_DIVISIONS:
        r = check_live_forecast_readiness(div["id"], horizon=2)
        r.pop("_internal", None)
        statuses.append(
            {
                "division": div["name"],
                "division_id": div["id"],
                "forecast_available": r["forecast_available"],
                "failed_gates": r["failed_gates"],
                "reasons": r["reasons"],
            }
        )
    any_ready = any(s["forecast_available"] for s in statuses)
    return {
        "live_forecasts_enabled": any_ready,
        "required_gates": [
            "model_supported",
            "calibration_acceptable",
            "current_data_available",
            "observation_recent",
            "weather_features_available",
            "schema_valid",
        ],
        "divisions": statuses,
    }
