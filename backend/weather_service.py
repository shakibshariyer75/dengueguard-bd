"""NASA POWER Daily Weather API service with SQLite caching and honest error states."""

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

import requests

from backend.config import (
    DIVISION_BY_ID,
    NASA_POWER_DAILY_URL,
    NASA_POWER_PARAMS,
)
from backend.db import get_cached_weather, upsert_weather_rows


def _is_valid_nasa_val(val: Any) -> bool:
    """NASA POWER uses -999 or -999.0 for unprocessed/missing days."""
    return isinstance(val, (int, float)) and val > -900


def fetch_nasa_power_weather(
    division_id: str, days: int = 30, force_refresh: bool = False
) -> Dict[str, Any]:
    """Fetch real daily temperature, rainfall, and humidity for a Bangladesh division.

    Returns a structured response indicating availability; never fabricates weather values
    when the upstream NASA POWER API is unreachable and no cache exists.
    """
    div = DIVISION_BY_ID.get(division_id.lower())
    if not div:
        return {
            "available": False,
            "error": f"Unknown division '{division_id}'. Supported: {', '.join(DIVISION_BY_ID.keys())}.",
            "division": None,
            "daily": [],
            "summary": None,
        }

    cached = get_cached_weather(div["id"], limit_days=days)
    if cached and not force_refresh:
        latest_fetch = cached[-1].get("fetched_at", "")
        try:
            fetched_dt = datetime.fromisoformat(latest_fetch.replace("Z", "+00:00"))
            age_hours = (datetime.now(timezone.utc) - fetched_dt).total_seconds() / 3600
            if age_hours < 6 and len(cached) >= min(days, 10):
                return _build_weather_payload(div, cached, from_cache=True)
        except ValueError:
            pass

    # Query a slightly wider window because NASA POWER satellite processing lags ~2-4 days
    end_dt = datetime.now(timezone.utc).date()
    start_dt = end_dt - timedelta(days=days + 7)
    params = {
        "parameters": NASA_POWER_PARAMS,
        "community": "AG",
        "longitude": div["lon"],
        "latitude": div["lat"],
        "start": start_dt.strftime("%Y%m%d"),
        "end": end_dt.strftime("%Y%m%d"),
        "format": "JSON",
    }

    try:
        resp = requests.get(NASA_POWER_DAILY_URL, params=params, timeout=15)
        resp.raise_for_status()
        payload = resp.json()
        param_dict = payload.get("properties", {}).get("parameter", {})
        t2m_map = param_dict.get("T2M", {})
        tmax_map = param_dict.get("T2M_MAX", {})
        tmin_map = param_dict.get("T2M_MIN", {})
        rain_map = param_dict.get("PRECTOTCORR", {})
        rh_map = param_dict.get("RH2M", {})

        cleaned_rows: List[Dict[str, Any]] = []
        for date_key in sorted(t2m_map.keys()):
            t2m = t2m_map.get(date_key)
            tmax = tmax_map.get(date_key)
            tmin = tmin_map.get(date_key)
            rain = rain_map.get(date_key)
            rh = rh_map.get(date_key)
            if not all(_is_valid_nasa_val(v) for v in (t2m, tmax, tmin, rain, rh)):
                continue
            iso_date = f"{date_key[:4]}-{date_key[4:6]}-{date_key[6:8]}"
            cleaned_rows.append(
                {
                    "obs_date": iso_date,
                    "t2m": round(float(t2m), 2),
                    "t2m_max": round(float(tmax), 2),
                    "t2m_min": round(float(tmin), 2),
                    "precip_mm": round(float(rain), 2),
                    "rh2m": round(float(rh), 2),
                }
            )

        if not cleaned_rows:
            raise ValueError("NASA POWER returned no valid processed days in the requested window.")

        upsert_weather_rows(
            div["id"],
            cleaned_rows,
            source="NASA POWER Daily API (MERRA-2 / Satellite Reanalysis)",
        )
        final_rows = get_cached_weather(div["id"], limit_days=days)
        return _build_weather_payload(div, final_rows, from_cache=False)

    except Exception as exc:
        if cached:
            res = _build_weather_payload(div, cached, from_cache=True)
            res["warning"] = f"Live NASA POWER refresh failed ({exc}); showing previously cached observations."
            return res
        return {
            "available": False,
            "error": f"NASA POWER weather data is currently unavailable ({exc}).",
            "source": "NASA POWER Daily API",
            "division": div,
            "daily": [],
            "summary": None,
        }


def _build_weather_payload(
    div: Dict[str, Any], rows: List[Dict[str, Any]], from_cache: bool
) -> Dict[str, Any]:
    """Summarize daily weather rows into KPIs + chart-ready series."""
    latest = rows[-1]
    recent_14 = rows[-14:] if len(rows) >= 14 else rows
    avg_temp = round(sum(r["t2m"] for r in recent_14) / len(recent_14), 1)
    avg_rh = round(sum(r["rh2m"] for r in recent_14) / len(recent_14), 1)
    total_rain_14d = round(sum(r["precip_mm"] for r in recent_14), 1)

    return {
        "available": True,
        "from_cache": from_cache,
        "source": rows[-1]["source"],
        "source_type": "observed_weather",
        "division": div,
        "date_range": f"{rows[0]['obs_date']} to {rows[-1]['obs_date']}",
        "summary": {
            "latest_date": latest["obs_date"],
            "latest_temp_c": latest["t2m"],
            "latest_humidity_pct": latest["rh2m"],
            "latest_rain_mm": latest["precip_mm"],
            "avg_14d_temp_c": avg_temp,
            "avg_14d_humidity_pct": avg_rh,
            "total_14d_rain_mm": total_rain_14d,
        },
        "daily": rows,
    }
