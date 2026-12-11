"""Central configuration for DengueGuard BD backend and data pipelines."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
RAW_DATA_DIR = BASE_DIR / "data" / "raw"
DGHS_REPO_RAW_DIR = RAW_DATA_DIR / "bangladesh-dengue-2018-2025" / "data" / "raw"
PROCESSED_DATA_DIR = BASE_DIR / "data" / "processed"
FRONTEND_DIR = BASE_DIR / "frontend"
DB_PATH = Path(os.environ.get("DENGUEGUARD_DB_PATH") or (BASE_DIR / "data" / "dengueguard.db"))
DIVISIONS_GEOJSON_PATH = RAW_DATA_DIR / "bangladesh_divisions.geojson"
MODELS_DIR = BASE_DIR / "models"
UPLOADS_RAW_DIR = Path(os.environ.get("DENGUEGUARD_UPLOADS_DIR") or (BASE_DIR / "data" / "uploads" / "raw"))
SUPPORTED_FORECAST_HORIZONS = (2, 3, 4)
MAX_OBSERVATION_STALENESS_DAYS = 21


def get_app_env() -> str:
    """Return active runtime mode ('production' or 'development')."""
    explicit = os.environ.get("DENGUEGUARD_ENV", "").strip().lower()
    if explicit in ("production", "development"):
        return explicit
    if os.environ.get("VERCEL_ENV", "").strip().lower() == "production":
        return "production"
    return "development"


def is_production_mode() -> bool:
    """Return True when running in production environment."""
    return get_app_env() == "production"


def is_vercel_runtime() -> bool:
    """Return True when executing inside Vercel serverless runtime."""
    return bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"))


def get_database_url() -> str:
    """Return configured PostgreSQL connection URL, or empty string for local SQLite."""
    return os.environ.get("DATABASE_URL", "").strip()


def has_persistent_storage_credentials() -> bool:
    """Return True when Vercel Blob or S3-compatible persistent object storage is configured."""
    if os.environ.get("BLOB_READ_WRITE_TOKEN", "").strip():
        return True
    s3_bucket = os.environ.get("S3_BUCKET", "").strip()
    s3_key = (
        os.environ.get("S3_ACCESS_KEY_ID", "").strip()
        or os.environ.get("AWS_ACCESS_KEY_ID", "").strip()
    )
    s3_secret = (
        os.environ.get("S3_SECRET_ACCESS_KEY", "").strip()
        or os.environ.get("AWS_SECRET_ACCESS_KEY", "").strip()
    )
    return bool(s3_bucket and s3_key and s3_secret)

# Official 8 administrative divisions of Bangladesh with representative capital coordinates
# and BBS 2022 Census population figures (matching the DGHS surveillance repository).
BANGLADESH_DIVISIONS = [
    {
        "id": "dhaka",
        "name": "Dhaka",
        "lat": 23.8103,
        "lon": 90.4125,
        "population": 36054418,
    },
    {
        "id": "chattogram",
        "name": "Chattogram",
        "lat": 22.3569,
        "lon": 91.7832,
        "population": 28423019,
    },
    {
        "id": "rajshahi",
        "name": "Rajshahi",
        "lat": 24.3745,
        "lon": 88.6042,
        "population": 18484858,
    },
    {
        "id": "khulna",
        "name": "Khulna",
        "lat": 22.8456,
        "lon": 89.5403,
        "population": 15563000,
    },
    {
        "id": "barishal",
        "name": "Barishal",
        "lat": 22.7010,
        "lon": 90.3535,
        "population": 8325666,
    },
    {
        "id": "sylhet",
        "name": "Sylhet",
        "lat": 24.8949,
        "lon": 91.8687,
        "population": 10009239,
    },
    {
        "id": "rangpur",
        "name": "Rangpur",
        "lat": 25.7439,
        "lon": 89.2752,
        "population": 15665000,
    },
    {
        "id": "mymensingh",
        "name": "Mymensingh",
        "lat": 24.7471,
        "lon": 90.4203,
        "population": 11370000,
    },
]

DIVISION_BY_ID = {d["id"]: d for d in BANGLADESH_DIVISIONS}
DIVISION_BY_NAME = {d["name"]: d for d in BANGLADESH_DIVISIONS}

NASA_POWER_DAILY_URL = "https://power.larc.nasa.gov/api/temporal/daily/point"
NASA_POWER_PARAMS = "T2M,T2M_MAX,T2M_MIN,PRECTOTCORR,RH2M"
DGHS_DASHBOARD_URL = "https://dashboard.dghs.gov.bd/pages/heoc_dengue_v1.php"

BREEDING_SITE_CATEGORIES = [
    "Stagnant Water",
    "Clogged Drain",
    "Construction Site",
    "Rooftop Container",
    "Discarded Tires",
    "Other",
]

REPORT_STATUSES = [
    "Pending Verification",
    "Verified by Moderator",
    "Action Scheduled",
    "Resolved",
]
