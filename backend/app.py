"""Flask application and REST API for DengueGuard BD."""

import base64
import binascii
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from xml.sax.saxutils import escape as xml_escape

import pandas as pd
from flask import Flask, Response, g, jsonify, redirect, request, send_from_directory
from werkzeug.middleware.proxy_fix import ProxyFix

# Ensure project root is importable regardless of launch directory
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.auth import (
    check_login_rate_limit,
    check_report_rate_limit,
    clear_login_failures,
    get_token_max_age,
    is_https_enforced,
    issue_admin_token,
    record_login_failure,
    record_report_submission,
    require_admin,
    validate_security_config,
    verify_admin_credentials,
)
from backend.config import (
    BANGLADESH_DIVISIONS,
    BREEDING_SITE_CATEGORIES,
    DIVISION_BY_ID,
    DIVISION_BY_NAME,
    DIVISIONS_GEOJSON_PATH,
    FRONTEND_DIR,
    MODELS_DIR,
    PROCESSED_DATA_DIR,
    REPORT_STATUSES,
    SUPPORTED_FORECAST_HORIZONS,
    get_app_env,
    is_production_mode,
    is_vercel_runtime,
)
from backend.data_pipeline import SOURCE_NAME as DGHS_SOURCE_NAME, run_dghs_cleaning_pipeline
from backend.dataset_b_audit import run_dataset_b_investigation
from backend.db import (
    get_db_backend_name,
    init_db,
    insert_citizen_report,
    list_citizen_reports,
    list_dataset_metadata,
    list_upload_audit_logs,
    update_citizen_report_status,
    upsert_dataset_metadata,
)
from backend.early_warning_research import run_early_warning_research
from backend.inference_service import generate_live_forecast, get_system_readiness_summary
from backend.ingestion_service import validate_and_ingest_weekly_csv
from backend.ml_pipeline import run_ml_assessment
from backend.model_calibration import run_calibration_and_serialization
from backend.weather_service import fetch_nasa_power_weather

if is_production_mode():
    validate_security_config()

app = Flask(__name__, static_folder=None)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)
app.config["MAX_CONTENT_LENGTH"] = 3 * 1024 * 1024
app.config["DEBUG"] = False
app.config["PROPAGATE_EXCEPTIONS"] = False
app.config["SESSION_COOKIE_SECURE"] = is_https_enforced()
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

GEOJSON_NAME_MAP = {
    "Chittagong": "Chattogram",
    "Barisal": "Barishal",
    "Rajshani": "Rajshahi",
    "Dhaka": "Dhaka",
    "Khulna": "Khulna",
    "Mymensingh": "Mymensingh",
    "Rangpur": "Rangpur",
    "Sylhet": "Sylhet",
}


def _ensure_processed_data() -> None:
    """Initialize active database schema and seed metadata without breaking read-only serverless FS."""
    init_db()
    required = [
        PROCESSED_DATA_DIR / "dghs_annual_national_clean.csv",
        PROCESSED_DATA_DIR / "dghs_monthly_national_clean.csv",
        PROCESSED_DATA_DIR / "dghs_division_2026_clean.csv",
        PROCESSED_DATA_DIR / "dghs_weekly_division_2026_clean.csv",
    ]
    quality_path = PROCESSED_DATA_DIR / "data_quality_report.json"

    if all(p.exists() for p in required):
        if not list_dataset_metadata() and quality_path.exists():
            report = json.loads(quality_path.read_text(encoding="utf-8"))
            for meta in (report.get("datasets") or {}).values():
                upsert_dataset_metadata(meta)
        return

    run_dghs_cleaning_pipeline()


def _load_csv_records(filename: str):
    path = PROCESSED_DATA_DIR / filename
    if not path.exists():
        return []
    return pd.read_csv(path).to_dict(orient="records")


@app.before_request
def _enforce_https():
    if request.path in ("/api/health", "/healthz"):
        return None
    if is_https_enforced() and not request.is_secure:
        if request.path.startswith("/api/"):
            return jsonify({"error": "HTTPS is required for production API access."}), 403
        return redirect(request.url.replace("http://", "https://", 1), code=301)
    return None


_CSP_POLICY = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' https://unpkg.com https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://unpkg.com; "
    "font-src 'self' https://fonts.gstatic.com data:; "
    "img-src 'self' data: https://*.tile.openstreetmap.org https://unpkg.com; "
    "connect-src 'self' https://*.tile.openstreetmap.org; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'none'; "
    "form-action 'self'"
)


@app.after_request
def _add_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
    response.headers.setdefault("Content-Security-Policy", _CSP_POLICY)
    if request.is_secure or is_https_enforced():
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    if request.path.startswith("/api/admin") or request.path.startswith("/api/forecast"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.errorhandler(413)
def _handle_payload_too_large(_err):
    return jsonify({"error": "Upload payload exceeds 3 MB limit."}), 413


@app.errorhandler(500)
def _handle_internal_error(_err):
    return jsonify({"error": "Internal server error."}), 500


@app.route("/healthz", methods=["GET"])
@app.route("/api/health", methods=["GET"])
def api_health():
    try:
        _ensure_processed_data()
        db_backend = get_db_backend_name()
        datasets = list_dataset_metadata()
        manifest_ok = (MODELS_DIR / "manifest.json").exists()
        models_present = all(
            (MODELS_DIR / f"ew_research_v1_{h}w.joblib").exists()
            for h in SUPPORTED_FORECAST_HORIZONS
        )
        return jsonify(
            {
                "status": "ok",
                "service": "DengueGuard BD API",
                "environment": get_app_env(),
                "database_ready": True,
                "database_backend": db_backend,
                "models_ready": bool(manifest_ok and models_present),
                "geojson_available": DIVISIONS_GEOJSON_PATH.exists(),
                "datasets": datasets,
            }
        )
    except Exception:
        return jsonify({"status": "degraded", "database_ready": False}), 503


@app.route("/api/dashboard", methods=["GET"])
def api_dashboard():
    _ensure_processed_data()
    annual = _load_csv_records("dghs_annual_national_clean.csv")
    monthly = _load_csv_records("dghs_monthly_national_clean.csv")
    weekly_nat = _load_csv_records("dghs_weekly_national_clean.csv")
    daily_2026 = _load_csv_records("dghs_daily_2026_clean.csv")
    divisions = _load_csv_records("dghs_division_2026_clean.csv")
    weekly_div = _load_csv_records("dghs_weekly_division_2026_clean.csv")
    reports = list_citizen_reports()
    metadata = list_dataset_metadata()

    quality_path = PROCESSED_DATA_DIR / "data_quality_report.json"
    quality_report = (
        json.loads(quality_path.read_text(encoding="utf-8"))
        if quality_path.exists()
        else {}
    )

    total_2026_cases = sum(int(d["dengue_cases_cumulative"]) for d in divisions)
    total_2026_deaths = sum(int(d["dengue_deaths_cumulative"]) for d in divisions)
    high_burden_divisions = [
        d["division"]
        for d in divisions
        if d["observed_burden_tier"] in ("High", "Very High")
    ]

    return jsonify(
        {
            "source_type": "official_surveillance",
            "data_available": len(divisions) > 0,
            "summary": {
                "total_2026_ytd_division_cases": total_2026_cases,
                "total_2026_ytd_division_deaths": total_2026_deaths,
                "high_burden_divisions_count": len(high_burden_divisions),
                "high_burden_divisions": high_burden_divisions,
                "surveillance_coverage": "National (2018–2026-06-03) & 8 Divisions (2026 YTD)",
                "community_reports_count": len(reports),
            },
            "annual_national": annual,
            "monthly_national": monthly,
            "weekly_national": weekly_nat,
            "daily_2026": daily_2026,
            "divisions_2026": divisions,
            "weekly_division_2026": weekly_div,
            "dataset_metadata": metadata,
            "quality_report": quality_report,
        }
    )


@app.route("/api/map/divisions", methods=["GET"])
def api_map_divisions():
    _ensure_processed_data()
    divisions = _load_csv_records("dghs_division_2026_clean.csv")
    div_lookup = {d["division"]: d for d in divisions}
    reports = list_citizen_reports()

    reports_by_div: Dict[str, int] = {}
    for r in reports:
        reports_by_div[r["division"]] = reports_by_div.get(r["division"], 0) + 1

    geojson_data = None
    if DIVISIONS_GEOJSON_PATH.exists():
        geojson_data = json.loads(DIVISIONS_GEOJSON_PATH.read_text(encoding="utf-8"))
        for feature in geojson_data.get("features", []):
            raw_name = feature.get("properties", {}).get("shapeName", "")
            norm_name = GEOJSON_NAME_MAP.get(raw_name, raw_name)
            stats = div_lookup.get(norm_name, {})
            feature["properties"]["division_name"] = norm_name
            feature["properties"]["division_id"] = stats.get("division_id", norm_name.lower())
            feature["properties"]["dengue_cases_cumulative"] = stats.get("dengue_cases_cumulative", 0)
            feature["properties"]["dengue_deaths_cumulative"] = stats.get("dengue_deaths_cumulative", 0)
            feature["properties"]["incidence_per_100k"] = stats.get("incidence_per_100k", 0)
            feature["properties"]["observed_burden_tier"] = stats.get("observed_burden_tier", "Unavailable")
            feature["properties"]["community_reports_count"] = reports_by_div.get(norm_name, 0)

    return jsonify(
        {
            "geographic_level": "Division (ADM1 — 8 Administrative Divisions)",
            "data_limitation": (
                "Current verified DGHS dataset supports Division-level (ADM1) and National spatial analysis. "
                "64-district historical case time series is unavailable and therefore not plotted."
            ),
            "geojson_available": geojson_data is not None,
            "geojson": geojson_data,
            "divisions": divisions,
            "community_reports": reports,
        }
    )


@app.route("/api/weather", methods=["GET"])
def api_weather():
    _ensure_processed_data()
    division_id = request.args.get("division", "dhaka").strip().lower()
    try:
        days = max(7, min(60, int(request.args.get("days", "30"))))
    except ValueError:
        return jsonify({"available": False, "error": "Invalid 'days' query parameter."}), 400

    force_refresh = request.args.get("refresh", "0") == "1"
    result = fetch_nasa_power_weather(
        division_id=division_id, days=days, force_refresh=force_refresh
    )
    status_code = 200 if result.get("available") else 503
    if result.get("division") is None:
        status_code = 400
    return jsonify(result), status_code


@app.route("/api/reports", methods=["GET"])
def api_get_reports():
    _ensure_processed_data()
    division = request.args.get("division")
    status = request.args.get("status")
    reports = list_citizen_reports(division=division, status=status)
    return jsonify(
        {
            "source_type": "community_submitted",
            "count": len(reports),
            "valid_divisions": [d["name"] for d in BANGLADESH_DIVISIONS],
            "valid_categories": BREEDING_SITE_CATEGORIES,
            "valid_statuses": REPORT_STATUSES,
            "reports": reports,
        }
    )


_ALLOWED_PHOTO_DATA_RE = re.compile(
    r"^data:image/(png|jpeg|jpg|webp|gif);base64,([A-Za-z0-9+/]+={0,2})$",
    re.IGNORECASE,
)


def _validate_photo_data_url(photo_data: str) -> Optional[str]:
    """Strictly validate raster base64 data URLs and reject SVG or injected attributes."""
    if not photo_data:
        return None
    if len(photo_data) > 1_500_000:
        return "Uploaded photo exceeds 1.5 MB limit."
    match = _ALLOWED_PHOTO_DATA_RE.fullmatch(photo_data)
    if not match:
        return "Uploaded photo must be a valid base64 PNG, JPEG, WebP, or GIF data URL (SVG is disallowed)."
    try:
        decoded = base64.b64decode(match.group(2), validate=True)
    except (binascii.Error, ValueError):
        return "Uploaded photo contains malformed base64 data."
    if not decoded:
        return "Uploaded photo payload cannot be empty."
    return None


def _check_persistent_report_abuse(
    division_name: str, address: str, description: str
) -> Optional[Tuple[str, int]]:
    """Enforce DB-backed duplicate & global burst limits across serverless invocations."""
    recent = list_citizen_reports(division=division_name)
    now_utc = datetime.now(timezone.utc)
    dup_cutoff = now_utc - timedelta(minutes=10)
    norm_addr = address.strip().lower()
    norm_desc = description.strip().lower()

    for r in recent[:20]:
        created_raw = str(r.get("created_at") or "")
        try:
            created_dt = datetime.fromisoformat(created_raw.replace("Z", "+00:00"))
        except ValueError:
            continue
        if created_dt >= dup_cutoff:
            if (
                str(r.get("address") or "").strip().lower() == norm_addr
                and str(r.get("description") or "").strip().lower() == norm_desc
            ):
                return (
                    "Duplicate report submitted recently for this location. Please wait before resubmitting.",
                    600,
                )

    all_recent = list_citizen_reports()
    burst_cutoff = now_utc - timedelta(minutes=5)
    recent_global_count = 0
    for r in all_recent[:35]:
        try:
            created_dt = datetime.fromisoformat(str(r.get("created_at") or "").replace("Z", "+00:00"))
            if created_dt >= burst_cutoff:
                recent_global_count += 1
        except ValueError:
            continue
    if recent_global_count >= 25:
        return ("High community submission volume detected. Please try again in a few minutes.", 300)
    return None


@app.route("/api/reports", methods=["POST"])
def api_create_report():
    _ensure_processed_data()
    client_key = request.remote_addr or "unknown"
    allowed, retry_after = check_report_rate_limit(client_key)
    if not allowed:
        resp = jsonify(
            {"error": f"Too many citizen reports submitted. Please try again in {retry_after}s."}
        )
        resp.headers["Retry-After"] = str(retry_after)
        return resp, 429

    payload: Dict[str, Any] = request.get_json(silent=True) or {}

    reporter_name = str(payload.get("reporter_name") or "Anonymous Citizen").strip()[:80]
    division_input = str(payload.get("division") or "").strip()
    address = str(payload.get("address") or "").strip()
    category = str(payload.get("category") or "").strip()
    description = str(payload.get("description") or "").strip()
    photo_data = str(payload.get("photo_data") or "").strip()

    # Validate division
    div_obj = DIVISION_BY_NAME.get(division_input) or DIVISION_BY_ID.get(division_input.lower())
    if not div_obj:
        return (
            jsonify(
                {
                    "error": "Please select a valid Bangladesh division.",
                    "valid_divisions": [d["name"] for d in BANGLADESH_DIVISIONS],
                }
            ),
            400,
        )

    if len(address) < 3 or len(address) > 200:
        return jsonify({"error": "Specific address must be between 3 and 200 characters."}), 400

    if category not in BREEDING_SITE_CATEGORIES:
        return (
            jsonify(
                {
                    "error": "Invalid breeding site category.",
                    "valid_categories": BREEDING_SITE_CATEGORIES,
                }
            ),
            400,
        )

    if len(description) < 5 or len(description) > 1000:
        return jsonify({"error": "Description must be between 5 and 1000 characters."}), 400

    photo_err = _validate_photo_data_url(photo_data)
    if photo_err:
        return jsonify({"error": photo_err}), 400

    abuse_hit = _check_persistent_report_abuse(div_obj["name"], address, description)
    if abuse_hit:
        msg, wait_s = abuse_hit
        resp = jsonify({"error": msg})
        resp.headers["Retry-After"] = str(wait_s)
        return resp, 429

    lat = payload.get("latitude", div_obj["lat"])
    lon = payload.get("longitude", div_obj["lon"])
    try:
        lat_f = float(lat)
        lon_f = float(lon)
    except (TypeError, ValueError):
        lat_f, lon_f = div_obj["lat"], div_obj["lon"]

    record_report_submission(client_key)
    created = insert_citizen_report(
        reporter_name=reporter_name,
        division=div_obj["name"],
        address=address,
        category=category,
        description=description,
        photo_data=photo_data,
        latitude=lat_f,
        longitude=lon_f,
    )
    return jsonify({"message": "Citizen report saved to surveillance DB.", "report": created}), 201


@app.route("/api/reports/<int:report_id>/status", methods=["PATCH"])
@require_admin
def api_update_report_status(report_id: int):
    _ensure_processed_data()
    payload: Dict[str, Any] = request.get_json(silent=True) or {}
    new_status = str(payload.get("status") or "").strip()
    if new_status not in REPORT_STATUSES:
        return (
            jsonify(
                {
                    "error": "Invalid report status.",
                    "valid_statuses": REPORT_STATUSES,
                }
            ),
            400,
        )

    updated = update_citizen_report_status(report_id, new_status)
    if not updated:
        return jsonify({"error": f"Report ID {report_id} not found."}), 404
    return jsonify({"message": "Report status updated.", "report": updated})


@app.route("/api/ml-status", methods=["GET"])
def api_ml_status():
    _ensure_processed_data()
    report_path = PROCESSED_DATA_DIR / "ml_evaluation_report.json"
    if not report_path.exists():
        report = run_ml_assessment()
    else:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    return jsonify(report)


@app.route("/api/data-audit", methods=["GET"])
def api_data_audit():
    _ensure_processed_data()
    audit_path = PROCESSED_DATA_DIR / "data_quality_audit.json"
    if not audit_path.exists():
        return jsonify({"available": False, "error": "Data quality audit report not generated yet."}), 404
    return jsonify(json.loads(audit_path.read_text(encoding="utf-8")))


@app.route("/api/dataset-b-audit", methods=["GET"])
def api_dataset_b_audit():
    _ensure_processed_data()
    report_path = PROCESSED_DATA_DIR / "dataset_b_validation_report.json"
    if not report_path.exists():
        report = run_dataset_b_investigation()
    else:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    return jsonify(report)


@app.route("/api/early-warning-research", methods=["GET"])
def api_early_warning_research():
    _ensure_processed_data()
    report_path = PROCESSED_DATA_DIR / "early_warning_research.json"
    if not report_path.exists():
        report = run_early_warning_research()
    else:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    return jsonify(report)


@app.route("/api/calibration", methods=["GET"])
def api_calibration():
    _ensure_processed_data()
    report_path = PROCESSED_DATA_DIR / "calibration_report.json"
    if not report_path.exists():
        report = run_calibration_and_serialization()
    else:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    return jsonify(report)


@app.route("/api/forecast/readiness", methods=["GET"])
def api_forecast_readiness():
    _ensure_processed_data()
    return jsonify(get_system_readiness_summary())


@app.route("/api/forecast", methods=["GET"])
def api_forecast():
    _ensure_processed_data()
    division_id = request.args.get("division", "dhaka").strip().lower()
    try:
        horizon = int(request.args.get("horizon", "2"))
    except ValueError:
        return jsonify({"forecast_available": False, "error": "Invalid horizon parameter."}), 400
    result = generate_live_forecast(division_id=division_id, horizon=horizon)
    return jsonify(result), 200


@app.route("/api/admin/login", methods=["POST"])
def api_admin_login():
    _ensure_processed_data()
    client_key = request.remote_addr or "unknown"
    allowed, retry_after = check_login_rate_limit(client_key)
    if not allowed:
        return jsonify(
            {"error": f"Too many failed login attempts. Try again in {retry_after}s."}
        ), 429

    payload: Dict[str, Any] = request.get_json(silent=True) or {}
    username = str(payload.get("username") or "").strip()
    password = str(payload.get("password") or "")
    if not verify_admin_credentials(username, password):
        record_login_failure(client_key)
        return jsonify({"error": "Invalid administrator credentials."}), 401

    clear_login_failures(client_key)
    ttl = get_token_max_age()
    token = issue_admin_token(username)
    return jsonify({"token": token, "role": "admin", "expires_in_seconds": ttl})


@app.route("/api/admin/uploads", methods=["GET"])
@require_admin
def api_admin_list_uploads():
    _ensure_processed_data()
    return jsonify({"uploads": list_upload_audit_logs()})


@app.route("/api/admin/upload-weekly-csv", methods=["POST"])
@require_admin
def api_admin_upload_weekly_csv():
    _ensure_processed_data()
    if "file" not in request.files:
        return jsonify({"error": "Missing multipart 'file' field."}), 400
    file_obj = request.files["file"]
    source_name = str(request.form.get("source") or "").strip()
    raw_bytes = file_obj.read()
    resp, code = validate_and_ingest_weekly_csv(
        raw_bytes=raw_bytes,
        filename=file_obj.filename or "",
        source_name=source_name,
        uploader=getattr(g, "admin_user", "admin"),
    )
    return jsonify(resp), code


@app.route("/api/alerts", methods=["GET"])
def api_alerts():
    """Return transparent rule-based advisories with complete provenance metadata."""
    _ensure_processed_data()
    divisions = _load_csv_records("dghs_division_2026_clean.csv")
    reports = list_citizen_reports()
    meta_map = {m["dataset_key"]: m for m in list_dataset_metadata()}
    div_meta = meta_map.get("dghs_division_2026", {})
    advisories = []

    for d in divisions:
        tier = d["observed_burden_tier"]
        if tier in ("Very High", "High"):
            advisories.append(
                {
                    "id": f"ADV-DGHS-{d['division_id']}",
                    "type": "Observed Burden Advisory",
                    "source_type": "official_surveillance",
                    "assessment_kind": "Observed Historical Burden (Not Future Risk Prediction)",
                    "is_realtime": False,
                    "severity": tier,
                    "division": d["division"],
                    "title": f"{d['division']}: {tier} 2026 YTD Admitted Burden (Historical Snapshot)",
                    "message": (
                        f"Observed {int(d['dengue_cases_cumulative']):,} admitted cases "
                        f"({d['incidence_per_100k']} per 100k population) in the archived DGHS snapshot."
                    ),
                    "action": "Prioritize stagnant-water inspections, drain clearance, and community fever awareness.",
                    "data_source": DGHS_SOURCE_NAME,
                    "observation_period": div_meta.get("date_range", "2026-01-01 to 2026-06-03 (YTD Snapshot)"),
                    "geographic_coverage": f"{d['division']} Division (ADM1 level; district breakdown unavailable)",
                    "risk_methodology": "Deterministic threshold on observed DGHS YTD cases (>=1000 Very High, >=500 High) or incidence/100k (>=6.0 Very High, >=2.5 High) — NOT ML-predicted future risk.",
                    "last_updated": div_meta.get("updated_at", "2026-06-04 (Archived Snapshot)"),
                    "timestamp": "Historical Snapshot (Jan 1 – Jun 3, 2026)",
                }
            )

    open_reports = [r for r in reports if r["status"] != "Resolved"]
    for r in open_reports[:5]:
        advisories.append(
            {
                "id": f"ADV-RPT-{r['id']}",
                "type": "Community Report",
                "source_type": "community_submitted",
                "assessment_kind": "Community-Submitted Hazard Report (Unverified Field Observation)",
                "is_realtime": True,
                "severity": "Moderate",
                "division": r["division"],
                "title": f"{r['division']}: {r['category']} Reported ({r['report_code']})",
                "message": f"{r['address']} — {r['description']}",
                "action": f"Current status: {r['status']}. Verify and schedule local cleanup if confirmed.",
                "data_source": "DengueGuard BD Citizen Reporting (SQLite database)",
                "observation_period": f"Submitted on {r['created_at']}",
                "geographic_coverage": f"{r['division']} Division — {r['address']}",
                "risk_methodology": "Direct community submission flagged as Moderate local environmental hazard until field verification — NOT an ML forecast.",
                "last_updated": r["updated_at"],
                "timestamp": r["created_at"],
            }
        )

    return jsonify(
        {
            "advisory_note": (
                "Advisories clearly separate archived DGHS observed historical burden from "
                "community-submitted hazard reports. No real-time government surveillance or ML-predicted "
                "future risk alerts are claimed."
            ),
            "count": len(advisories),
            "advisories": advisories,
        }
    )


_STATIC_MIME_OVERRIDES = {
    ".css": "text/css",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".json": "application/json",
    ".txt": "text/plain",
    ".xml": "application/xml",
}
_STATIC_ASSET_EXTENSIONS = set(_STATIC_MIME_OVERRIDES.keys()) | {".gif", ".woff", ".woff2", ".ttf", ".map"}


def _get_public_origin() -> str:
    origin = request.url_root.rstrip("/")
    if (
        request.is_secure
        or request.headers.get("X-Forwarded-Proto", "").split(",")[0].strip().lower() == "https"
        or is_production_mode()
        or is_vercel_runtime()
    ):
        if origin.startswith("http://"):
            origin = "https://" + origin[len("http://") :]
    return origin


@app.route("/robots.txt", methods=["GET"])
def robots_txt():
    origin = _get_public_origin()
    body = (
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /api/admin/\n"
        "\n"
        f"Sitemap: {origin}/sitemap.xml\n"
    )
    resp = Response(body, status=200, mimetype="text/plain")
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp


@app.route("/sitemap.xml", methods=["GET"])
def sitemap_xml():
    origin = xml_escape(_get_public_origin())
    xml_body = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        "  <url>\n"
        f"    <loc>{origin}/</loc>\n"
        "    <changefreq>weekly</changefreq>\n"
        "    <priority>1.0</priority>\n"
        "  </url>\n"
        "</urlset>\n"
    )
    resp = Response(xml_body, status=200, mimetype="application/xml")
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp


@app.route("/", defaults={"path": ""})
@app.route("/<path:path>")
def serve_frontend(path: str):
    clean_path = path.lstrip("/")
    if clean_path.startswith("api/"):
        return jsonify({"error": "API endpoint not found."}), 404

    frontend_root = FRONTEND_DIR.resolve()
    if clean_path:
        candidate = (frontend_root / clean_path).resolve()
        if candidate != frontend_root and not candidate.is_relative_to(frontend_root):
            return jsonify({"error": "Static asset not found."}), 404

        if candidate.is_file():
            ext = candidate.suffix.lower()
            mimetype = _STATIC_MIME_OVERRIDES.get(ext)
            resp = send_from_directory(FRONTEND_DIR, clean_path, mimetype=mimetype)
            if clean_path != "index.html":
                resp.headers["Cache-Control"] = "public, max-age=300"
            else:
                resp.headers["Cache-Control"] = "no-cache"
            return resp

        if Path(clean_path).suffix.lower() in _STATIC_ASSET_EXTENSIONS or clean_path.startswith(
            ("css/", "js/", "assets/")
        ):
            return jsonify({"error": "Static asset not found."}), 404

    resp = send_from_directory(FRONTEND_DIR, "index.html")
    resp.headers["Cache-Control"] = "no-cache"
    return resp


if __name__ == "__main__":
    validate_security_config()
    _ensure_processed_data()
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5000"))
    app.run(host=host, port=port, debug=False)
