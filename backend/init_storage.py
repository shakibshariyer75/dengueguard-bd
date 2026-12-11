"""Clean environment database & artifact verification/bootstrap utility.

Run this in a new local or production (PostgreSQL) environment to create all tables,
seed DGHS dataset_metadata without deleting or overwriting existing records, and
verify that serialized joblib model bundles and manifest.json load cleanly.
"""

import json
import sys
from pathlib import Path

import joblib

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.auth import validate_security_config
from backend.config import MODELS_DIR, SUPPORTED_FORECAST_HORIZONS, UPLOADS_RAW_DIR, is_production_mode, is_vercel_runtime
from backend.db import get_db_backend_name, list_dataset_metadata
from backend.app import _ensure_processed_data


def verify_and_initialize() -> dict:
    validate_security_config()
    _ensure_processed_data()
    backend_name = get_db_backend_name()

    if not (is_production_mode() or is_vercel_runtime()) and backend_name == "sqlite":
        UPLOADS_RAW_DIR.mkdir(parents=True, exist_ok=True)

    manifest_path = MODELS_DIR / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Missing model manifest: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    loaded_models = []
    for horizon in SUPPORTED_FORECAST_HORIZONS:
        bundle_path = MODELS_DIR / f"ew_research_v1_{horizon}w.joblib"
        if not bundle_path.exists():
            raise FileNotFoundError(f"Missing joblib model artifact: {bundle_path}")
        bundle = joblib.load(bundle_path)
        loaded_models.append(
            {
                "horizon_weeks": horizon,
                "model_version": bundle["model_version"],
                "feature_count": len(bundle["feature_schema"]["ordered_features"]),
                "calibration_acceptable": bundle["calibration_metadata"]["calibration_acceptable"],
            }
        )

    return {
        "database_backend": backend_name,
        "dataset_metadata_rows": len(list_dataset_metadata()),
        "manifest_models": len(manifest.get("models", [])),
        "verified_joblib_bundles": loaded_models,
    }


if __name__ == "__main__":
    summary = verify_and_initialize()
    print(json.dumps(summary, indent=2))
