"""Automated test suite for DengueGuard BD APIs, data validation, and edge cases."""

import importlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import tomllib
import unittest
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import MagicMock, patch

import joblib
import requests
from werkzeug.security import generate_password_hash

import backend.app as app_module
import backend.auth as auth_module
import backend.config as config_module
import backend.db as db_module
import backend.ingestion_service as ingestion_module
from backend.data_pipeline import _classify_observed_burden
from backend.inference_service import generate_live_forecast
from backend.init_storage import verify_and_initialize
from backend.storage_adapter import VercelBlobStorage, get_storage_adapter


class DengueGuardTestCase(unittest.TestCase):
    """Test suite using an isolated temporary SQLite database per test."""

    def setUp(self) -> None:
        auth_module.reset_login_rate_limits()
        auth_module.reset_report_rate_limits()
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.test_db_path = Path(self.tmp_dir.name) / "test_dengueguard.db"
        self.test_uploads_dir = Path(self.tmp_dir.name) / "uploads_raw"
        self.test_uploads_dir.mkdir(parents=True, exist_ok=True)
        self.orig_db_path = db_module.DB_PATH
        self.orig_cfg_db_path = config_module.DB_PATH
        self.orig_uploads_dir = ingestion_module.UPLOADS_RAW_DIR

        db_module.DB_PATH = self.test_db_path
        config_module.DB_PATH = self.test_db_path
        ingestion_module.UPLOADS_RAW_DIR = self.test_uploads_dir
        db_module.init_db()
        app_module._ensure_processed_data()
        self.client = app_module.app.test_client()

    def tearDown(self) -> None:
        auth_module.reset_login_rate_limits()
        auth_module.reset_report_rate_limits()
        db_module.DB_PATH = self.orig_db_path
        config_module.DB_PATH = self.orig_cfg_db_path
        ingestion_module.UPLOADS_RAW_DIR = self.orig_uploads_dir
        self.tmp_dir.cleanup()

    # 1. Dashboard API
    def test_dashboard_api_returns_verified_dghs_data(self) -> None:
        resp = self.client.get("/api/dashboard")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["source_type"], "official_surveillance")
        self.assertTrue(data["data_available"])
        self.assertEqual(len(data["divisions_2026"]), 8)
        self.assertEqual(data["summary"]["total_2026_ytd_division_cases"], 3450)
        self.assertEqual(data["summary"]["total_2026_ytd_division_deaths"], 6)
        self.assertEqual(data["summary"]["community_reports_count"], 0)
        self.assertGreaterEqual(len(data["dataset_metadata"]), 6)

    # 2. Weather API + NASA POWER -999 sentinel filtering & error handling
    def test_weather_api_invalid_params(self) -> None:
        bad_div = self.client.get("/api/weather?division=unknown_city")
        self.assertEqual(bad_div.status_code, 400)
        self.assertFalse(bad_div.get_json()["available"])

        bad_days = self.client.get("/api/weather?division=dhaka&days=notanumber")
        self.assertEqual(bad_days.status_code, 400)
        self.assertFalse(bad_days.get_json()["available"])

    @patch("backend.weather_service.requests.get")
    def test_weather_api_filters_sentinel_and_caches(self, mock_get: MagicMock) -> None:
        fake_resp = MagicMock()
        fake_resp.raise_for_status.return_value = None
        fake_resp.json.return_value = {
            "properties": {
                "parameter": {
                    "T2M": {"20261205": 22.5, "20261206": -999.0},
                    "T2M_MAX": {"20261205": 28.0, "20261206": -999.0},
                    "T2M_MIN": {"20261205": 17.0, "20261206": -999.0},
                    "PRECTOTCORR": {"20261205": 0.4, "20261206": -999.0},
                    "RH2M": {"20261205": 68.0, "20261206": -999.0},
                }
            }
        }
        mock_get.return_value = fake_resp

        resp = self.client.get("/api/weather?division=sylhet&days=14&refresh=1")
        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json()
        self.assertTrue(payload["available"])
        self.assertEqual(len(payload["daily"]), 1)
        self.assertEqual(payload["daily"][0]["obs_date"], "2026-12-05")
        self.assertEqual(payload["summary"]["latest_temp_c"], 22.5)

    @patch("backend.weather_service.requests.get")
    def test_weather_api_missing_data_unavailable_state(self, mock_get: MagicMock) -> None:
        mock_get.side_effect = requests.ConnectionError("Simulated upstream outage")
        resp = self.client.get("/api/weather?division=rangpur&days=14&refresh=1")
        self.assertEqual(resp.status_code, 503)
        payload = resp.get_json()
        self.assertFalse(payload["available"])
        self.assertIn("unavailable", payload["error"].lower())

    # 3. Citizen Reports API & Input Validation
    def test_citizen_reports_create_list_status_update(self) -> None:
        create_resp = self.client.post(
            "/api/reports",
            json={
                "reporter_name": "Unit Tester",
                "division": "Dhaka",
                "address": "Dhanmondi Road 27",
                "category": "Clogged Drain",
                "description": "Standing water observed in roadside drain for 4 days.",
            },
        )
        self.assertEqual(create_resp.status_code, 201)
        report = create_resp.get_json()["report"]
        self.assertEqual(report["report_code"], "RPT-0001")
        self.assertEqual(report["status"], "Pending Verification")

        list_resp = self.client.get("/api/reports?division=Dhaka")
        self.assertEqual(list_resp.status_code, 200)
        self.assertEqual(list_resp.get_json()["count"], 1)

        # Unauthenticated or invalid-token moderation must be rejected (401)
        unauth_patch = self.client.patch(
            f"/api/reports/{report['id']}/status",
            json={"status": "Verified by Moderator"},
        )
        self.assertEqual(unauth_patch.status_code, 401)

        bad_tok_patch = self.client.patch(
            f"/api/reports/{report['id']}/status",
            headers={"Authorization": "Bearer invalid.token.value"},
            json={"status": "Verified by Moderator"},
        )
        self.assertEqual(bad_tok_patch.status_code, 401)

        with patch.dict(os.environ, {"DENGUEGUARD_ADMIN_USER": "admin", "DENGUEGUARD_ADMIN_PASSWORD": "Test-Admin-Password-2026"}):
            login_res = self.client.post(
                "/api/admin/login",
                json={"username": "admin", "password": "Test-Admin-Password-2026"},
            )
            self.assertEqual(login_res.status_code, 200)
            headers = {"Authorization": f"Bearer {login_res.get_json()['token']}"}

            patch_resp = self.client.patch(
                f"/api/reports/{report['id']}/status",
                headers=headers,
                json={"status": "Verified by Moderator"},
            )
            self.assertEqual(patch_resp.status_code, 200)
            self.assertEqual(patch_resp.get_json()["report"]["status"], "Verified by Moderator")

            not_found = self.client.patch(
                "/api/reports/99999/status",
                headers=headers,
                json={"status": "Resolved"},
            )
            self.assertEqual(not_found.status_code, 404)

    def test_citizen_reports_rejects_invalid_inputs(self) -> None:
        invalid_cases = [
            {"division": "InvalidCity", "address": "Road 1", "category": "Other", "description": "Valid desc"},
            {"division": "Dhaka", "address": "ab", "category": "Other", "description": "Valid desc"},
            {"division": "Dhaka", "address": "Road 1", "category": "BadCategory", "description": "Valid desc"},
            {"division": "Dhaka", "address": "Road 1", "category": "Other", "description": "abc"},
            {
                "division": "Dhaka",
                "address": "Road 1",
                "category": "Other",
                "description": "Valid desc",
                "photo_data": "text/plain;base64,AAAA",
            },
            {
                "division": "Dhaka",
                "address": "Road 1",
                "category": "Other",
                "description": "Valid desc",
                "photo_data": "data:image/png;base64," + ("A" * 1_600_000),
            },
        ]
        for body in invalid_cases:
            resp = self.client.post("/api/reports", json=body)
            self.assertEqual(resp.status_code, 400, msg=f"Expected 400 for {body}")

        with patch.dict(os.environ, {"DENGUEGUARD_ADMIN_USER": "admin", "DENGUEGUARD_ADMIN_PASSWORD": "Test-Admin-Password-2026"}):
            login_res = self.client.post(
                "/api/admin/login",
                json={"username": "admin", "password": "Test-Admin-Password-2026"},
            )
            headers = {"Authorization": f"Bearer {login_res.get_json()['token']}"}
            bad_status = self.client.patch("/api/reports/1/status", headers=headers, json={"status": "FakeStatus"})
            self.assertEqual(bad_status.status_code, 400)

    # 4. Risk Classification Edge Cases & Alerts Provenance
    def test_risk_classification_edge_cases(self) -> None:
        self.assertEqual(_classify_observed_burden(1000, 1.0), "Very High")
        self.assertEqual(_classify_observed_burden(100, 6.0), "Very High")
        self.assertEqual(_classify_observed_burden(500, 1.0), "High")
        self.assertEqual(_classify_observed_burden(100, 2.5), "High")
        self.assertEqual(_classify_observed_burden(120, 0.5), "Moderate")
        self.assertEqual(_classify_observed_burden(50, 0.8), "Moderate")
        self.assertEqual(_classify_observed_burden(119, 0.79), "Low")
        self.assertEqual(_classify_observed_burden(0, 0.0), "Low")

    def test_alerts_api_includes_full_provenance_metadata(self) -> None:
        resp = self.client.get("/api/alerts")
        self.assertEqual(resp.status_code, 200)
        advisories = resp.get_json()["advisories"]
        self.assertGreaterEqual(len(advisories), 3)
        required_keys = [
            "data_source",
            "observation_period",
            "geographic_coverage",
            "risk_methodology",
            "last_updated",
            "assessment_kind",
            "is_realtime",
        ]
        for adv in advisories:
            for key in required_keys:
                self.assertIn(key, adv)
                self.assertNotEqual(adv[key], "")
            if adv["source_type"] == "official_surveillance":
                self.assertFalse(adv["is_realtime"])
                self.assertIn("Not Future Risk Prediction", adv["assessment_kind"])

    # 5. ML Readiness & Data Audit APIs
    def test_ml_status_and_data_audit_endpoints(self) -> None:
        ml_resp = self.client.get("/api/ml-status")
        self.assertEqual(ml_resp.status_code, 200)
        ml = ml_resp.get_json()
        self.assertFalse(ml["district_level_ml"]["supported"])
        self.assertFalse(ml["division_official_2026_only_status"]["supported_for_live_forecasting"])
        self.assertTrue(ml["division_weekly_experiment"]["supported"])
        self.assertTrue(ml["national_weekly_experiment"]["supported"])

        audit_resp = self.client.get("/api/data-audit")
        self.assertEqual(audit_resp.status_code, 200)
        audit = audit_resp.get_json()
        self.assertEqual(audit["task2_weather_alignment"]["alignment_rate_pct"], 100.0)

    # 6. Dataset B Investigation & 2-4 Week Early Warning Research
    def test_dataset_b_audit_endpoint_and_integrity(self) -> None:
        resp = self.client.get("/api/dataset-b-audit")
        self.assertEqual(resp.status_code, 200)
        b_rep = resp.get_json()
        self.assertTrue(b_rep["provenance_and_licensing"]["sha256_verified_match"])
        self.assertEqual(b_rep["coverage_and_quality"]["actual_valid_rows"], 576)
        self.assertEqual(b_rep["coverage_and_quality"]["years_covered"], [2020, 2021, 2022, 2023, 2024, 2025])
        self.assertIn("KEEP SEPARATE", b_rep["ingestion_decision"])

    def test_early_warning_research_endpoint_and_anti_leakage(self) -> None:
        from backend.early_warning_research import build_weekly_division_panel

        panel = build_weekly_division_panel()
        self.assertGreaterEqual(len(panel), 1200)
        # Ensure division lag boundary never leaks previous division into next division
        first_rows = panel.groupby("division_id").head(1)
        self.assertTrue(first_rows["cases_t_minus_1"].isna().all())

        resp = self.client.get("/api/early-warning-research")
        self.assertEqual(resp.status_code, 200)
        ew = resp.get_json()
        self.assertEqual(ew["model_version"], "ew-research-v1")
        self.assertFalse(ew["live_deployment_status"]["live_forecasting_enabled"])

        for h_key in ("2w_ahead", "3w_ahead", "4w_ahead"):
            h = ew["horizons"][h_key]
            self.assertEqual(h["test_rows"], 416)
            for model_key in (
                "A_persistence_baseline",
                "B_dengue_only_logreg",
                "C_weather_only_logreg",
                "D_combined_logreg",
                "E_combined_random_forest",
            ):
                m = h["models"][model_key]
                for metric in ("accuracy", "precision", "recall", "macro_f1", "balanced_accuracy", "pr_auc", "confusion_matrix"):
                    self.assertIn(metric, m)
            self.assertIn("causation", h["explainability"]["causation_disclaimer"].lower())

    # 7. Probability Calibration & Joblib Serialization (Tasks 1 & 2)
    def test_calibration_api_and_joblib_artifacts(self) -> None:
        resp = self.client.get("/api/calibration")
        self.assertEqual(resp.status_code, 200)
        cal = resp.get_json()
        self.assertEqual(cal["model_version"], "ew-research-v1-calibrated")
        self.assertEqual(len(cal["feature_schema"]["ordered_features"]), 15)

        manifest_path = config_module.MODELS_DIR / "manifest.json"
        self.assertTrue(manifest_path.exists())
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual([m["horizon_weeks"] for m in manifest["models"]], [2, 3, 4])

        for h_weeks in (2, 3, 4):
            h_key = f"{h_weeks}w_ahead"
            h_data = cal["horizons"][h_key]
            meta = h_data["calibration_metadata"]
            self.assertTrue(meta["calibration_acceptable"])
            self.assertIn("zero 2024 leakage", meta["calibrated_on"].lower())
            hold = meta["holdout_2024"]
            for m_key in ("raw_rf", "calibrated_sigmoid_rf", "calibrated_isotonic_rf"):
                self.assertIn("brier_score", hold[m_key])
                self.assertIn("ece", hold[m_key])
                self.assertLessEqual(hold[m_key]["brier_score"], 0.15)
                curve = hold[m_key]["curve"]
                self.assertGreaterEqual(len(curve["mean_predicted_prob"]), 2)
                self.assertEqual(len(curve["mean_predicted_prob"]), len(curve["fraction_of_positives"]))

            bundle_path = config_module.MODELS_DIR / f"ew_research_v1_{h_weeks}w.joblib"
            self.assertTrue(bundle_path.exists())
            bundle = joblib.load(bundle_path)
            for req_key in (
                "model_version",
                "forecast_horizon_weeks",
                "training_period",
                "feature_schema",
                "preprocessing_pipeline",
                "threshold",
                "dataset_provenance",
                "calibration_metadata",
            ):
                self.assertIn(req_key, bundle)
            self.assertEqual(bundle["forecast_horizon_weeks"], h_weeks)

    # 8. Admin Auth & Weekly CSV Ingestion Validation (Tasks 3 & 6)
    @patch.dict(os.environ, {"DENGUEGUARD_ADMIN_USER": "admin", "DENGUEGUARD_ADMIN_PASSWORD": "Test-Admin-Password-2026"})
    def test_admin_auth_and_csv_validation(self) -> None:
        # Unauthenticated upload/audit requests must be rejected
        self.assertEqual(self.client.get("/api/admin/uploads").status_code, 401)
        self.assertEqual(self.client.post("/api/admin/upload-weekly-csv").status_code, 401)

        bad_login = self.client.post("/api/admin/login", json={"username": "admin", "password": "wrong"})
        self.assertEqual(bad_login.status_code, 401)

        good_login = self.client.post(
            "/api/admin/login",
            json={"username": "admin", "password": "Test-Admin-Password-2026"},
        )
        self.assertEqual(good_login.status_code, 200)
        token = good_login.get_json()["token"]
        headers = {"Authorization": f"Bearer {token}"}

        # 8a. Reject wrong extension
        r_ext = self.client.post(
            "/api/admin/upload-weekly-csv",
            headers=headers,
            data={"source": "DGHS Test", "file": (io.BytesIO(b"a,b\n1,2\n"), "bad.txt")},
            content_type="multipart/form-data",
        )
        self.assertEqual(r_ext.status_code, 400)

        # 8b. Reject missing columns
        r_cols = self.client.post(
            "/api/admin/upload-weekly-csv",
            headers=headers,
            data={"source": "DGHS Test", "file": (io.BytesIO(b"division,year\nDhaka,2026\n"), "cols.csv")},
            content_type="multipart/form-data",
        )
        self.assertEqual(r_cols.status_code, 400)

        # 8c. Reject formula injection attempt
        formula_csv = b"division,year,week_num,week_end_date,dengue_cases\n=cmd|'/C calc'!A0,2026,40,2026-10-04,12\n"
        r_formula = self.client.post(
            "/api/admin/upload-weekly-csv",
            headers=headers,
            data={"source": "DGHS Test", "file": (io.BytesIO(formula_csv), "formula.csv")},
            content_type="multipart/form-data",
        )
        self.assertEqual(r_formula.status_code, 400)

        # 8d. Reject invalid division and negative count
        bad_div_csv = b"division,year,week_num,week_end_date,dengue_cases\nAtlantis,2026,40,2026-10-04,12\n"
        r_div = self.client.post(
            "/api/admin/upload-weekly-csv",
            headers=headers,
            data={"source": "DGHS Test", "file": (io.BytesIO(bad_div_csv), "div.csv")},
            content_type="multipart/form-data",
        )
        self.assertEqual(r_div.status_code, 400)

        neg_csv = b"division,year,week_num,week_end_date,dengue_cases\nDhaka,2026,40,2026-10-04,-5\n"
        r_neg = self.client.post(
            "/api/admin/upload-weekly-csv",
            headers=headers,
            data={"source": "DGHS Test", "file": (io.BytesIO(neg_csv), "neg.csv")},
            content_type="multipart/form-data",
        )
        self.assertEqual(r_neg.status_code, 400)

        # 8e. Reject intra-CSV duplicate week and missing intermediate week gap
        dup_csv = (
            b"division,year,week_num,week_end_date,dengue_cases\n"
            b"Dhaka,2026,40,2026-10-04,100\n"
            b"Dhaka,2026,40,2026-10-04,105\n"
        )
        r_dup = self.client.post(
            "/api/admin/upload-weekly-csv",
            headers=headers,
            data={"source": "DGHS Test", "file": (io.BytesIO(dup_csv), "dup.csv")},
            content_type="multipart/form-data",
        )
        self.assertEqual(r_dup.status_code, 400)

        gap_csv = (
            b"division,year,week_num,week_end_date,dengue_cases\n"
            b"Dhaka,2026,38,2026-09-20,100\n"
            b"Dhaka,2026,40,2026-10-04,120\n"
        )
        r_gap = self.client.post(
            "/api/admin/upload-weekly-csv",
            headers=headers,
            data={"source": "DGHS Test", "file": (io.BytesIO(gap_csv), "gap.csv")},
            content_type="multipart/form-data",
        )
        self.assertEqual(r_gap.status_code, 400)

        # 8f. Accept valid 4-week contiguous CSV, preserve raw file unchanged, and reject overwrite (409)
        valid_csv = (
            b"division,year,week_num,week_end_date,dengue_cases\n"
            b"Dhaka,2026,37,2026-09-13,180\n"
            b"Dhaka,2026,38,2026-09-20,210\n"
            b"Dhaka,2026,39,2026-09-27,240\n"
            b"Dhaka,2026,40,2026-10-04,265\n"
        )
        r_ok = self.client.post(
            "/api/admin/upload-weekly-csv",
            headers=headers,
            data={"source": "DGHS Weekly Surveillance", "file": (io.BytesIO(valid_csv), "dhaka_w37_40.csv")},
            content_type="multipart/form-data",
        )
        self.assertEqual(r_ok.status_code, 201)
        upload_meta = r_ok.get_json()["upload"]
        self.assertEqual(upload_meta["row_count"], 4)

        saved_raw = Path(upload_meta["stored_raw_path"])
        self.assertTrue(saved_raw.exists())
        self.assertEqual(saved_raw.read_bytes(), valid_csv)

        r_audit = self.client.get("/api/admin/uploads", headers=headers)
        self.assertEqual(r_audit.status_code, 200)
        self.assertEqual(len(r_audit.get_json()["uploads"]), 1)

        r_overwrite = self.client.post(
            "/api/admin/upload-weekly-csv",
            headers=headers,
            data={"source": "DGHS Weekly Surveillance", "file": (io.BytesIO(valid_csv), "dhaka_w37_40_again.csv")},
            content_type="multipart/form-data",
        )
        self.assertEqual(r_overwrite.status_code, 409)

    # 9. Gated Live Inference Safety (Task 4)
    @patch.dict(os.environ, {"DENGUEGUARD_ADMIN_USER": "admin", "DENGUEGUARD_ADMIN_PASSWORD": "Test-Admin-Password-2026"})
    def test_live_forecast_safety_gates_refusal_and_valid_execution(self) -> None:
        # 9a. Empty DB refuses live forecast via API
        r_empty = self.client.get("/api/forecast?division=dhaka&horizon=2")
        self.assertEqual(r_empty.status_code, 200)
        body = r_empty.get_json()
        self.assertFalse(body["forecast_available"])
        self.assertIn("current_data_available", body["failed_gates"])

        r_readiness = self.client.get("/api/forecast/readiness")
        self.assertEqual(r_readiness.status_code, 200)
        self.assertFalse(r_readiness.get_json()["live_forecasts_enabled"])

        # 9b. Unsupported horizon safely refused by model_supported gate
        r_bad_h = self.client.get("/api/forecast?division=dhaka&horizon=8")
        self.assertEqual(r_bad_h.status_code, 200)
        bad_h_body = r_bad_h.get_json()
        self.assertFalse(bad_h_body["forecast_available"])
        self.assertIn("model_supported", bad_h_body["failed_gates"])

        # 9c. Ingest 4 contiguous weeks ending at a known week (2026-W37..2026-W40)
        token = self.client.post(
            "/api/admin/login",
            json={"username": "admin", "password": "Test-Admin-Password-2026"},
        ).get_json()["token"]

        valid_csv = (
            b"division,year,week_num,week_end_date,dengue_cases\n"
            b"Dhaka,2026,37,2026-09-13,180\n"
            b"Dhaka,2026,38,2026-09-20,210\n"
            b"Dhaka,2026,39,2026-09-27,240\n"
            b"Dhaka,2026,40,2026-10-04,280\n"
        )
        r_up = self.client.post(
            "/api/admin/upload-weekly-csv",
            headers={"Authorization": f"Bearer {token}"},
            data={"source": "DGHS Test", "file": (io.BytesIO(valid_csv), "dhaka_recent.csv")},
            content_type="multipart/form-data",
        )
        self.assertEqual(r_up.status_code, 201)

        # Build aligned daily NASA POWER payload covering 2026-09-07 .. 2026-10-04 (28 days)
        start = date(2026, 9, 7)
        daily_rows = []
        for i in range(28):
            d = (start + timedelta(days=i)).strftime("%Y-%m-%d")
            daily_rows.append({"obs_date": d, "t2m": 30.2, "precip_mm": 12.5, "rh2m": 82.0})

        with patch("backend.inference_service.fetch_nasa_power_weather") as mock_w:
            mock_w.return_value = {"available": True, "daily": daily_rows}

            # Stale reference date (60 days later) must fail observation_recent gate
            stale_res = generate_live_forecast("dhaka", horizon=2, reference_date=date(2026, 12, 3))
            self.assertFalse(stale_res["forecast_available"])
            self.assertIn("observation_recent", stale_res["failed_gates"])

            # Fresh reference date (3 days after 2026-10-04) passes all 6 gates
            live_res = generate_live_forecast("dhaka", horizon=2, reference_date=date(2026, 10, 7))
            self.assertTrue(live_res["forecast_available"])
            self.assertEqual(live_res["status"], "predicted")
            self.assertEqual(live_res["last_observation_week"], "2026-W40")
            self.assertGreaterEqual(live_res["predicted_outbreak_probability"], 0.0)
            self.assertLessEqual(live_res["predicted_outbreak_probability"], 1.0)
            self.assertIn(live_res["predicted_risk_tier"], ("Low", "Moderate", "High"))

    # 10. Vercel Entrypoint, Static Assets & Clean Environment Storage Initialization
    def test_vercel_entrypoint_static_assets_and_health(self) -> None:
        pyproject_path = config_module.BASE_DIR / "pyproject.toml"
        self.assertTrue(pyproject_path.exists(), "Missing root pyproject.toml")
        pyproject = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
        entrypoint = pyproject["tool"]["vercel"]["entrypoint"]
        self.assertEqual(entrypoint, "backend.app:app")

        mod_name, attr_name = entrypoint.split(":", 1)
        ep_mod = importlib.import_module(mod_name)
        self.assertIs(getattr(ep_mod, attr_name), app_module.app)

        req_lines = [
            ln.strip()
            for ln in (config_module.BASE_DIR / "requirements.txt").read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        ]
        self.assertEqual(sorted(pyproject["project"]["dependencies"]), sorted(req_lines))

        # Obsolete api/index.py should not exist alongside pyproject.toml entrypoint
        self.assertFalse((config_module.BASE_DIR / "api" / "index.py").exists())

        vercel_cfg = json.loads((config_module.BASE_DIR / "vercel.json").read_text(encoding="utf-8"))
        self.assertIn("backend/app.py", vercel_cfg["functions"])
        self.assertNotIn("api/index.py", vercel_cfg["functions"])
        self.assertNotIn("rewrites", vercel_cfg)

        for rel in (
            "pyproject.toml",
            "frontend/index.html",
            "frontend/css/style.css",
            "frontend/js/app.js",
            "frontend/js/charts.js",
            "frontend/js/dashboard.js",
            "frontend/js/map.js",
            "frontend/assets/images/logo-mark.svg",
            ".env.example",
            ".gitignore",
            ".vercelignore",
            ".python-version",
        ):
            self.assertTrue((config_module.BASE_DIR / rel).exists(), f"Missing release file: {rel}")

        # Verify frontend HTML has zero hardcoded secrets or passwords
        html_text = (config_module.FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
        js_text = (config_module.FRONTEND_DIR / "js" / "dashboard.js").read_text(encoding="utf-8")
        self.assertNotIn("TechArenaX-Admin", html_text)
        self.assertNotIn("TechArenaX-Admin", js_text)
        self.assertNotIn("localStorage.setItem(\"adminToken", js_text)

        # Health and landing checks
        for ep in ("/healthz", "/api/health"):
            res = self.client.get(ep)
            self.assertEqual(res.status_code, 200)
            body = res.get_json()
            self.assertEqual(body["status"], "ok")
            self.assertTrue(body["models_ready"])
            self.assertTrue(body["geojson_available"])
            self.assertEqual(res.headers.get("X-Content-Type-Options"), "nosniff")
            self.assertEqual(res.headers.get("X-Frame-Options"), "DENY")

        root_res = self.client.get("/")
        self.assertEqual(root_res.status_code, 200)
        self.assertIn(b"DengueGuard BD", root_res.data)
        root_res.close()

        # Verify static CSS, JS, and SVG logo resolve 200 with real MIME/content (never index.html)
        css_res = self.client.get("/css/style.css")
        self.assertEqual(css_res.status_code, 200)
        self.assertIn("text/css", css_res.content_type)
        self.assertIn(b"--navy", css_res.data)
        self.assertNotIn(b"<!DOCTYPE html>", css_res.data)
        self.assertNotIn("immutable", css_res.headers.get("Cache-Control", ""))
        css_res.close()

        for js_url in ("/js/app.js", "/js/charts.js", "/js/dashboard.js", "/js/map.js"):
            js_res = self.client.get(js_url)
            self.assertEqual(js_res.status_code, 200, f"JS asset failed: {js_url}")
            self.assertIn("javascript", js_res.content_type)
            self.assertNotIn(b"<!DOCTYPE html>", js_res.data)
            self.assertNotIn("immutable", js_res.headers.get("Cache-Control", ""))
            js_res.close()

        logo_res = self.client.get("/assets/images/logo-mark.svg")
        self.assertEqual(logo_res.status_code, 200)
        self.assertIn("image/svg+xml", logo_res.content_type)
        self.assertIn(b"<svg", logo_res.data)
        self.assertNotIn(b"<!DOCTYPE html>", logo_res.data)
        logo_res.close()

        # Missing static assets must return HTTP 404, NOT index.html fallback
        for missing_asset in (
            "/css/nonexistent.css",
            "/js/nonexistent.js",
            "/assets/images/nonexistent.svg",
            "/frontend/css/style.css",
        ):
            m_res = self.client.get(missing_asset)
            self.assertEqual(m_res.status_code, 404, f"Missing asset did not 404: {missing_asset}")
            self.assertNotIn(b"<!DOCTYPE html>", m_res.data)
            m_res.close()

        # Legitimate non-file SPA route falls back cleanly to index.html
        spa_res = self.client.get("/overview")
        self.assertEqual(spa_res.status_code, 200)
        self.assertIn(b"DengueGuard BD", spa_res.data)
        spa_res.close()

        for api_url in (
            "/api/dashboard",
            "/api/map/divisions",
            "/api/ml-status",
            "/api/early-warning-research",
            "/api/calibration",
            "/api/forecast/readiness",
            "/api/alerts",
        ):
            api_res = self.client.get(api_url)
            self.assertEqual(api_res.status_code, 200, f"API route failed: {api_url}")

        missing_api = self.client.get("/api/nonexistent-endpoint")
        self.assertEqual(missing_api.status_code, 404)
        self.assertEqual(missing_api.get_json()["error"], "API endpoint not found.")

    def test_seo_robots_sitemap_and_html_crawlability(self) -> None:
        # 1. /robots.txt returns HTTP 200 plain text with valid directives and HTTPS origin when forwarded
        rob_res = self.client.get(
            "/robots.txt",
            headers={
                "X-Forwarded-Proto": "https",
                "X-Forwarded-Host": "dengueguard-bd.vercel.app",
                "Host": "dengueguard-bd.vercel.app",
            },
        )
        self.assertEqual(rob_res.status_code, 200)
        self.assertTrue(rob_res.content_type.startswith("text/plain"))
        rob_text = rob_res.data.decode("utf-8")
        self.assertIn("User-agent: *", rob_text)
        self.assertIn("Allow: /", rob_text)
        self.assertIn("Disallow: /api/admin/", rob_text)
        self.assertIn("Sitemap: https://dengueguard-bd.vercel.app/sitemap.xml", rob_text)
        self.assertNotIn("<!DOCTYPE html>", rob_text)
        self.assertNotIn("immutable", rob_res.headers.get("Cache-Control", ""))
        rob_res.close()

        # 2. /sitemap.xml returns HTTP 200 valid XML with verified public URL and HTTPS origin
        sm_res = self.client.get(
            "/sitemap.xml",
            headers={
                "X-Forwarded-Proto": "https",
                "X-Forwarded-Host": "dengueguard-bd.vercel.app",
                "Host": "dengueguard-bd.vercel.app",
            },
        )
        self.assertEqual(sm_res.status_code, 200)
        self.assertIn("application/xml", sm_res.content_type)
        self.assertNotIn("immutable", sm_res.headers.get("Cache-Control", ""))
        root_xml = ET.fromstring(sm_res.data)
        self.assertEqual(root_xml.tag, "{http://www.sitemaps.org/schemas/sitemap/0.9}urlset")
        locs = [el.text for el in root_xml.findall(".//{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
        self.assertEqual(locs, ["https://dengueguard-bd.vercel.app/"])
        sm_res.close()

        # Verify listed public path resolves HTTP 200 locally
        loc_path = locs[0].replace("https://dengueguard-bd.vercel.app", "") or "/"
        check_loc = self.client.get(loc_path)
        self.assertEqual(check_loc.status_code, 200)
        check_loc.close()

        # 3. Missing .txt and .xml paths must return HTTP 404, never index.html
        for missing_doc in ("/missing.txt", "/unknown.xml"):
            miss_res = self.client.get(missing_doc)
            self.assertEqual(miss_res.status_code, 404, f"Expected 404 for {missing_doc}")
            self.assertNotIn(b"<!DOCTYPE html>", miss_res.data)
            miss_res.close()

        # 4. Homepage HTML contains meta description and every <a> link has a valid crawlable href
        class _SeoHtmlParser(HTMLParser):
            def __init__(self) -> None:
                super().__init__()
                self.meta_descriptions = []
                self.anchors = []

            def handle_starttag(self, tag, attrs):
                attr_map = dict(attrs)
                if tag == "meta" and attr_map.get("name", "").lower() == "description":
                    self.meta_descriptions.append(attr_map.get("content", ""))
                elif tag == "a":
                    self.anchors.append(attr_map)

        home_res = self.client.get("/")
        self.assertEqual(home_res.status_code, 200)
        parser = _SeoHtmlParser()
        parser.feed(home_res.data.decode("utf-8"))
        home_res.close()

        self.assertEqual(len(parser.meta_descriptions), 1)
        desc = parser.meta_descriptions[0].strip()
        self.assertGreaterEqual(len(desc), 40)
        self.assertIn("DengueGuard BD", desc)

        self.assertGreaterEqual(len(parser.anchors), 11)
        query_hrefs = []
        for a in parser.anchors:
            href = a.get("href", "").strip()
            self.assertTrue(href, f"Anchor missing href attribute: {a}")
            self.assertNotEqual(href, "#", f"Uncrawlable '#' href on anchor: {a}")
            self.assertFalse(href.lower().startswith("javascript:"), f"Uncrawlable javascript: href: {a}")
            if href.startswith("/?page="):
                query_hrefs.append(href)

        self.assertEqual(len(query_hrefs), 7)
        for q_href in query_hrefs:
            q_res = self.client.get(q_href)
            self.assertEqual(q_res.status_code, 200, f"Footer link failed: {q_href}")
            q_res.close()

    def test_frontend_query_page_initialization(self) -> None:
        node_bin = shutil.which("node")
        self.assertIsNotNone(node_bin, "Node.js required to execute app.js query routing unit tests.")
        app_js_path = (config_module.FRONTEND_DIR / "js" / "app.js").as_posix()
        node_script = """
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

const code = fs.readFileSync(%s, "utf8");

function runInitWithSearch(search) {
  const rendered = [];
  const classSets = new Map();
  function makeEl(id) {
    if (!classSets.has(id)) {
      const s = new Set(["hidden"]);
      classSets.set(id, {
        classList: {
          add: (c) => s.add(c),
          remove: (c) => s.delete(c),
          toggle: (c, force) => (force ? s.add(c) : s.delete(c)),
          contains: (c) => s.has(c),
        },
        set textContent(v) {},
        setAttribute: () => {},
        addEventListener: () => {},
        value: "",
        dataset: {},
        style: {},
      });
    }
    return classSets.get(id);
  }
  const listeners = {};
  const sandbox = {
    URLSearchParams,
    console,
    fetch: async () => ({
      ok: true,
      status: 200,
      json: async () => ({ status: "ok", database_backend: "sqlite", database_ready: true, models_ready: true, geojson_available: true, datasets: [] }),
    }),
    setTimeout: () => {},
    localStorage: { getItem: () => null, setItem: () => {} },
    document: {
      getElementById: (id) => makeEl(id),
      querySelectorAll: () => [],
      addEventListener: (ev, fn) => { listeners[ev] = fn; },
    },
    window: {
      location: { search },
      scrollTo: () => {},
      DengueGuardMap: {
        initHeroMap: () => rendered.push("map:hero"),
        invalidateAll: () => {},
        initFullMap: () => rendered.push("view:map"),
      },
      DengueGuardDashboard: {
        renderOverview: () => rendered.push("view:overview"),
        renderMlPage: () => rendered.push("view:ai"),
        renderWeatherPage: () => rendered.push("view:weather"),
        renderReportsPage: () => rendered.push("view:reports"),
        renderPreventionPage: () => rendered.push("view:prevention"),
        renderAlertsPage: () => rendered.push("view:alerts"),
      },
    },
  };
  sandbox.window.window = sandbox.window;
  vm.runInNewContext(code, sandbox);
  sandbox.window.DengueGuardApp.init();
  return {
    app: sandbox.window.DengueGuardApp,
    rendered,
    landingHidden: makeEl("landing-view").classList.contains("hidden"),
    shellHidden: makeEl("app-shell").classList.contains("hidden"),
  };
}

const allowed = ["overview", "map", "ai", "weather", "reports", "prevention", "alerts"];
for (const page of allowed) {
  const res = runInitWithSearch(`?page=${page}`);
  assert.strictEqual(res.app.getInitialPageFromQuery(`?page=${page}`), page);
  assert.strictEqual(res.landingHidden, true, `landing should be hidden for ${page}`);
  assert.strictEqual(res.shellHidden, false, `app-shell should be visible for ${page}`);
  assert.ok(res.rendered.includes(`view:${page}`), `expected view:${page} rendered`);
}

for (const bad of ["", "?foo=bar", "?page=unknown", "?page=landing", "?page=__proto__", "?page=<script>"]) {
  const res = runInitWithSearch(bad);
  assert.strictEqual(res.app.getInitialPageFromQuery(bad), "landing", `expected landing for ${bad}`);
  assert.strictEqual(res.landingHidden, false, `landing should be visible for ${bad}`);
  assert.strictEqual(res.shellHidden, true, `app-shell should be hidden for ${bad}`);
  assert.ok(res.rendered.includes("map:hero"), `expected hero map rendered for ${bad}`);
}
""" % json.dumps(app_js_path)

        proc = subprocess.run(
            [node_bin, "-e", node_script],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"Node JS routing test failed:\n{proc.stderr}")

    def test_clean_environment_init_storage(self) -> None:
        # Remove SQLite DB completely and verify verify_and_initialize recreates cleanly
        if self.test_db_path.exists():
            self.test_db_path.unlink()
        summary = verify_and_initialize()
        self.assertEqual(summary["database_backend"], "sqlite")
        self.assertGreaterEqual(summary["dataset_metadata_rows"], 6)
        self.assertEqual(summary["manifest_models"], 3)
        self.assertEqual(len(summary["verified_joblib_bundles"]), 3)

    # 11. Production Security Fail-Fast, HTTPS Enforcement & Rate Limit
    def test_production_security_fail_fast_and_https(self) -> None:
        # Unconfigured dev env has NO hardcoded default admin credentials
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(auth_module.verify_admin_credentials("admin", "TechArenaX-Admin-2026!"))

        # Production mode MUST abort if required secrets / DB / storage are missing
        with patch.dict(os.environ, {"DENGUEGUARD_ENV": "production"}, clear=True):
            with self.assertRaises(RuntimeError) as ctx:
                auth_module.validate_security_config()
            msg = str(ctx.exception)
            self.assertIn("DENGUEGUARD_SECRET_KEY", msg)
            self.assertIn("DENGUEGUARD_ADMIN_USER", msg)
            self.assertIn("DENGUEGUARD_ADMIN_PASSWORD_HASH", msg)
            self.assertIn("DATABASE_URL", msg)
            self.assertIn("Persistent object storage", msg)

            # Plaintext password alone is rejected in production mode
            with patch.dict(
                os.environ,
                {
                    "DENGUEGUARD_ENV": "production",
                    "DENGUEGUARD_ADMIN_USER": "prod_admin",
                    "DENGUEGUARD_ADMIN_PASSWORD": "PlaintextShouldNotWorkInProd123",
                },
            ):
                self.assertFalse(
                    auth_module.verify_admin_credentials("prod_admin", "PlaintextShouldNotWorkInProd123")
                )

        # Valid production configuration succeeds & requires hashed password
        pw_hash = generate_password_hash("Strong-Prod-Password-2026!")
        prod_env = {
            "DENGUEGUARD_ENV": "production",
            "DENGUEGUARD_SECRET_KEY": "a" * 64,
            "DENGUEGUARD_ADMIN_USER": "prod_admin",
            "DENGUEGUARD_ADMIN_PASSWORD_HASH": pw_hash,
            "DATABASE_URL": "postgresql://user:pass@db.example.com/dengue?sslmode=require",
            "BLOB_READ_WRITE_TOKEN": "vercel_blob_rw_mocktoken_1234567890",
            "DENGUEGUARD_FORCE_HTTPS": "true",
        }
        with patch.dict(os.environ, prod_env, clear=True):
            cfg = auth_module.validate_security_config()
            self.assertTrue(cfg["production"])
            self.assertTrue(cfg["https_enforced"])
            self.assertTrue(
                auth_module.verify_admin_credentials("prod_admin", "Strong-Prod-Password-2026!")
            )
            # Insecure HTTP request to /api/dashboard refused in prod HTTPS mode (403)
            insecure_api = self.client.get("/api/dashboard", base_url="http://example.com")
            self.assertEqual(insecure_api.status_code, 403)
            # HTTPS request succeeds with HSTS header (using isolated test DB backend for route check)
            with patch("backend.db.get_db_backend_name", return_value="sqlite"):
                secure_api = self.client.get("/api/dashboard", base_url="https://example.com")
                self.assertEqual(secure_api.status_code, 200)
                self.assertIn("max-age=", secure_api.headers.get("Strict-Transport-Security", ""))

        # Login rate limiting returns 429 after repeated failed attempts
        with patch.dict(os.environ, {"DENGUEGUARD_ADMIN_USER": "admin", "DENGUEGUARD_ADMIN_PASSWORD": "GoodPassword123!"}):
            for _ in range(auth_module.LOGIN_MAX_FAILURES):
                r = self.client.post("/api/admin/login", json={"username": "admin", "password": "wrong"})
                self.assertEqual(r.status_code, 401)
            r_locked = self.client.post("/api/admin/login", json={"username": "admin", "password": "wrong"})
            self.assertEqual(r_locked.status_code, 429)

    # 12. Persistent Object Storage & PostgreSQL Database Adapter
    def test_persistent_storage_and_postgres_adapter(self) -> None:
        # Refuses /tmp fallback in Vercel / production runtime without object storage credentials
        with patch.dict(os.environ, {"VERCEL": "1", "DENGUEGUARD_ENV": "production"}, clear=True):
            with self.assertRaises(RuntimeError):
                get_storage_adapter()
            with self.assertRaises(RuntimeError):
                db_module.get_db_backend_name()

        # Vercel Blob adapter puts raw bytes via REST API
        with patch.dict(os.environ, {"BLOB_READ_WRITE_TOKEN": "vercel_blob_rw_test_123"}):
            adapter = get_storage_adapter()
            self.assertIsInstance(adapter, VercelBlobStorage)
            with patch("backend.storage_adapter.requests.put") as mock_put:
                mock_resp = MagicMock()
                mock_resp.raise_for_status.return_value = None
                mock_resp.json.return_value = {"url": "https://public.blob.vercel-storage.com/raw/test.csv"}
                mock_put.return_value = mock_resp

                out_url = adapter.save_raw_csv("20261210_dhaka.csv", b"division,year\nDhaka,2026\n")
                self.assertTrue(out_url.startswith("https://public.blob.vercel-storage.com/"))
                self.assertIn("Authorization", mock_put.call_args.kwargs["headers"])

        # PostgreSQL adapter switches backend name and translates placeholders & DDL cleanly
        with patch.dict(os.environ, {"DATABASE_URL": "postgresql://user:pass@host/db"}):
            self.assertEqual(db_module.get_db_backend_name(), "postgres")
            pg_session = db_module._DBSession(MagicMock(), "postgres")
            self.assertEqual(
                pg_session._adapt_sql("SELECT * FROM citizen_reports WHERE id = ? AND division = ?"),
                "SELECT * FROM citizen_reports WHERE id = %s AND division = %s",
            )
            pg_ddl = "\n".join(db_module._ddl_statements("postgres"))
            self.assertIn("SERIAL PRIMARY KEY", pg_ddl)
            self.assertIn("DOUBLE PRECISION", pg_ddl)

    # 13. Phase 1: System Transparency, Health Diagnostics, Loading/Empty/Error States & Mobile Nav
    def test_phase1_transparency_health_states_and_mobile_search(self) -> None:
        # 1. Verify no hardcoded SQLite / local DB file path leakage in visible UI templates & JS
        html_text = (config_module.FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
        dash_js = (config_module.FRONTEND_DIR / "js" / "dashboard.js").read_text(encoding="utf-8")
        map_js = (config_module.FRONTEND_DIR / "js" / "map.js").read_text(encoding="utf-8")
        css_text = (config_module.FRONTEND_DIR / "css" / "style.css").read_text(encoding="utf-8")

        for forbidden in ("data/dengueguard.db", "SQLite Persisted", "Citizen Reports (SQLite)", "SQLite Cached", "SQLite + Flask"):
            self.assertNotIn(forbidden, html_text)
            self.assertNotIn(forbidden, dash_js)
            self.assertNotIn(forbidden, map_js)

        self.assertIn("id=\"topbar-freshness-text\"", html_text)
        self.assertIn("id=\"mobile-search-toggle\"", html_text)
        self.assertIn(".mobile-search-btn", css_text)
        self.assertIn(".skeleton-line", css_text)
        self.assertIn(".empty-state-box", css_text)

        # 2. Backend /api/health success and degraded 503 states
        ok_health = self.client.get("/api/health")
        self.assertEqual(ok_health.status_code, 200)
        ok_body = ok_health.get_json()
        self.assertEqual(ok_body["status"], "ok")
        self.assertEqual(ok_body["database_backend"], "sqlite")
        self.assertTrue(ok_body["models_ready"])

        with patch("backend.app.init_db", side_effect=RuntimeError("db down")):
            bad_health = self.client.get("/api/health")
            self.assertEqual(bad_health.status_code, 503)
            self.assertEqual(bad_health.get_json()["status"], "degraded")

        # 3. Node VM checks for app.js (/api/health sync, error fallback, mobile search toggle) and dashboard.js states
        node_bin = shutil.which("node")
        self.assertIsNotNone(node_bin)
        app_js_path = (config_module.FRONTEND_DIR / "js" / "app.js").as_posix()
        dash_js_path = (config_module.FRONTEND_DIR / "js" / "dashboard.js").as_posix()

        node_script = """
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

const appCode = fs.readFileSync(%s, "utf8");
const dashCode = fs.readFileSync(%s, "utf8");

function makeHarness(fetchImpl) {
  const els = new Map();
  const docListeners = {};
  function getEl(id) {
    if (!els.has(id)) {
      const cls = new Set(id === "notif-popover" || id === "profile-popover" || id === "global-search-dropdown" || id === "system-modal" ? ["hidden"] : []);
      const evs = {};
      const attrs = {};
      els.set(id, {
        id,
        classList: {
          add: (...c) => c.forEach((x) => cls.add(x)),
          remove: (...c) => c.forEach((x) => cls.delete(x)),
          toggle: (c, force) => {
            const on = force === undefined ? !cls.has(c) : Boolean(force);
            if (on) cls.add(c); else cls.delete(c);
            return on;
          },
          contains: (c) => cls.has(c),
        },
        textContent: "",
        innerHTML: "",
        value: "",
        options: [],
        dataset: {},
        style: {},
        setAttribute: (k, v) => { attrs[k] = String(v); },
        getAttribute: (k) => attrs[k],
        addEventListener: (ev, fn) => { evs[ev] = fn; },
        dispatch: (ev, evtObj = {}) => evs[ev] && evs[ev]({ stopPropagation: () => {}, preventDefault: () => {}, target: getEl(id), ...evtObj }),
        focus: () => {},
        scrollIntoView: () => {},
      });
    }
    return els.get(id);
  }
  const sandbox = {
    URLSearchParams,
    console,
    fetch: fetchImpl,
    setTimeout: () => {},
    localStorage: { getItem: () => null, setItem: () => {} },
    document: {
      activeElement: { tagName: "BODY" },
      getElementById: getEl,
      querySelectorAll: () => [],
      addEventListener: (ev, fn) => { docListeners[ev] = fn; },
    },
    window: {
      location: { search: "" },
      scrollTo: () => {},
      DengueGuardMap: { initHeroMap: () => {}, invalidateAll: () => {}, initFullMap: () => {} },
      DengueGuardCharts: { renderDashboardCharts: () => {}, renderWeatherCharts: () => {}, renderMlFeatureImportances: () => {}, renderCalibrationChart: () => {} },
    },
  };
  sandbox.window.window = sandbox.window;
  vm.runInNewContext(dashCode, sandbox);
  sandbox.window.DengueGuardDashboard = sandbox.window.DengueGuardDashboard;
  vm.runInNewContext(appCode, sandbox);
  return { sandbox, getEl, docListeners };
}

(async () => {
  // Health OK with Postgres production payload
  const h1 = makeHarness(async (url) => {
    if (url === "/api/health") {
      return {
        ok: true,
        status: 200,
        json: async () => ({
          status: "ok",
          service: "DengueGuard BD API",
          environment: "production",
          database_backend: "postgres",
          database_ready: true,
          models_ready: true,
          geojson_available: true,
          datasets: [{ dataset_key: "a" }, { dataset_key: "b" }],
        }),
      };
    }
    return { ok: true, status: 200, json: async () => ({ reports: [], valid_statuses: [], advisories: [] }) };
  });
  h1.sandbox.window.DengueGuardApp.init();
  const res1 = await h1.sandbox.window.DengueGuardApp.syncSystemHealth();
  assert.strictEqual(res1.ok, true);
  assert.strictEqual(h1.getEl("topbar-freshness-text").textContent, "PostgreSQL · 2 Audited Datasets");
  assert.strictEqual(h1.getEl("sidebar-runtime-title").textContent, "Flask + PostgreSQL Active");
  assert.ok(h1.getEl("sidebar-runtime-meta").textContent.includes("Production"));
  assert.strictEqual(h1.getEl("topbar-freshness-dot").classList.contains("is-degraded"), false);

  await h1.sandbox.window.DengueGuardApp.openSystemModal();
  assert.ok(h1.getEl("system-modal-body").innerHTML.includes("Database (PostgreSQL)"));
  assert.ok(h1.getEl("system-modal-body").innerHTML.includes("3 Joblib Bundles Verified"));

  // Mobile search toggle opens and Escape closes
  h1.getEl("mobile-search-toggle").dispatch("click");
  assert.strictEqual(h1.getEl("global-search-box").classList.contains("mobile-open"), true);
  assert.strictEqual(h1.getEl("mobile-search-toggle").getAttribute("aria-expanded"), "true");
  h1.docListeners.keydown({ key: "Escape" });
  assert.strictEqual(h1.getEl("global-search-box").classList.contains("mobile-open"), false);
  assert.strictEqual(h1.getEl("mobile-search-toggle").getAttribute("aria-expanded"), "false");

  // Health degraded/offline fallback
  const h2 = makeHarness(async () => { throw new Error("offline"); });
  const res2 = await h2.sandbox.window.DengueGuardApp.syncSystemHealth();
  assert.strictEqual(res2.ok, false);
  assert.strictEqual(h2.getEl("topbar-freshness-text").textContent, "API Status Unavailable");
  assert.strictEqual(h2.getEl("topbar-freshness-dot").classList.contains("is-degraded"), true);
  await h2.sandbox.window.DengueGuardApp.openSystemModal();
  assert.ok(h2.getEl("system-modal-body").innerHTML.includes("Retry Health Check"));

  // Empty reports CTA & error states in dashboard.js
  await h1.sandbox.window.DengueGuardDashboard.renderReportsPage();
  assert.ok(h1.getEl("citizen-reports-list").innerHTML.includes("Open Reporting Form"));

  await h2.sandbox.window.DengueGuardDashboard.renderOverview();
  assert.ok(h2.getEl("overview-weather-strip").innerHTML.includes("Retry Dashboard"));

  await h2.sandbox.window.DengueGuardDashboard.renderAlertsPage();
  assert.ok(h2.getEl("alerts-list-container").innerHTML.includes("Retry Advisories"));
})();
""" % (json.dumps(app_js_path), json.dumps(dash_js_path))

        proc = subprocess.run(
            [node_bin, "-e", node_script],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"Phase 1 Node check failed:\n{proc.stderr}")

    def test_phase2_ai_and_alerts_redesign(self) -> None:
        with self.client.get("/") as html_res:
            self.assertEqual(html_res.status_code, 200)
            html = html_res.get_data(as_text=True)
        for token in (
            'class="ai-band-divider"',
            'class="card ai-scope-bar"',
            'class="card ai-comparison-card"',
            'class="data-table ai-comparison-table"',
            'id="calibration-artifacts-list" class="ai-artifacts-grid"',
            'id="ml-limitations-list" class="ai-limitations-grid"',
            'id="alerts-summary-count"',
            'id="alerts-list-container" class="advisories-stack"',
        ):
            self.assertIn(token, html)

        # Ensure full-width comparison table is outside any narrow grid-1-2 wrapper
        ai_section = html.split('<section id="page-ai"', 1)[1].split('<section id="page-weather"', 1)[0]
        self.assertNotIn("grid-1-2", ai_section)
        self.assertIn('<div class="grid-2">', ai_section)

        with self.client.get("/css/style.css") as css_res:
            self.assertEqual(css_res.status_code, 200)
            css = css_res.get_data(as_text=True)
        for selector in (
            ".forecast-status-banner",
            ".safety-gates-stepper",
            ".safety-gate-step",
            ".ai-comparison-table",
            ".advisory-meta-strip",
            ".advisory-action-callout",
            ".advisory-provenance",
        ):
            self.assertIn(selector, css)

        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("Node.js not available for Phase 2 UI unit tests")

        dash_js_path = str(Path(__file__).resolve().parents[1] / "frontend" / "js" / "dashboard.js")
        ml_payload = self.client.get("/api/ml-status").get_json()
        ew_payload = self.client.get("/api/early-warning-research").get_json()
        cal_payload = self.client.get("/api/calibration").get_json()
        alerts_payload = self.client.get("/api/alerts").get_json()
        divisions_payload = self.client.get("/api/divisions").get_json()

        node_script = """
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

const dashCode = fs.readFileSync(%s, "utf8");
const mlPayload = %s;
const ewPayload = %s;
const calPayload = %s;
const alertsPayload = %s;
const divisionsPayload = %s;

function makeEl(id) {
  return {
    id,
    innerHTML: "",
    textContent: "",
    value: id === "live-forecast-division" ? "dhaka" : (id === "live-forecast-horizon" ? "2" : ""),
    options: [],
    classList: { toggle() {}, add() {}, remove() {} },
  };
}

let liveReadyMode = false;
const els = new Map();
function getEl(id) {
  if (!els.has(id)) els.set(id, makeEl(id));
  return els.get(id);
}

const sandbox = {
  document: { getElementById: getEl, querySelectorAll: () => [] },
  fetch: async (url) => {
    if (url.startsWith("/api/divisions")) return { ok: true, status: 200, json: async () => divisionsPayload };
    if (url.startsWith("/api/ml-status")) return { ok: true, status: 200, json: async () => mlPayload };
    if (url.startsWith("/api/early-warning-research")) return { ok: true, status: 200, json: async () => ewPayload };
    if (url.startsWith("/api/calibration")) return { ok: true, status: 200, json: async () => calPayload };
    if (url.startsWith("/api/alerts")) return { ok: true, status: 200, json: async () => alertsPayload };
    if (url.startsWith("/api/forecast")) {
      if (liveReadyMode) {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            forecast_available: true,
            division: { id: "dhaka", name: "Dhaka" },
            predicted_outbreak_probability: 0.42,
            predicted_risk_tier: "Moderate",
            prediction_kind: "Calibrated Forward Forecast",
            last_observation_week: "2026-W40",
            last_observation_date: "2026-10-04",
            threshold_cases: 150,
            calibration_metadata: { method: "sigmoid", holdout_brier_score: 0.145 },
            gates: {
              model_supported: true,
              calibration_acceptable: true,
              current_data_available: true,
              observation_recent: true,
              weather_features_available: true,
              schema_valid: true,
            },
          }),
        };
      }
      return {
        ok: true,
        status: 200,
        json: async () => ({
          forecast_available: false,
          division: { id: "dhaka", name: "Dhaka" },
          reasons: ["Missing >=4 contiguous weekly surveillance rows."],
          gates: {
            model_supported: true,
            calibration_acceptable: true,
            current_data_available: false,
            observation_recent: false,
            weather_features_available: false,
            schema_valid: false,
          },
        }),
      };
    }
    return { ok: true, status: 200, json: async () => ({}) };
  },
  window: {
    DengueGuardCharts: {
      renderMlFeatureImportances() {},
      renderCalibrationChart() {},
    },
    DengueGuardApp: { showToast() {}, escapeHtml: (s) => String(s ?? "") },
  },
};
sandbox.window.window = sandbox.window;
vm.runInNewContext(dashCode, sandbox);
const dash = sandbox.window.DengueGuardDashboard;

(async () => {
  // 1. Blocked 6-gate safety stepper + status banner
  await dash.checkLiveForecast();
  const blockedHtml = getEl("live-forecast-status-box").innerHTML;
  assert.ok(blockedHtml.includes("forecast-status-banner is-blocked"));
  assert.ok(blockedHtml.includes("2/6 Safety Gates Passed"));
  assert.strictEqual((blockedHtml.match(/class="safety-gate-step /g) || []).length, 6);
  assert.ok(blockedHtml.includes("Safety-Gated Unavailable State"));

  // 2. Ready 6-gate safety stepper + probability banner
  liveReadyMode = true;
  await dash.checkLiveForecast();
  const readyHtml = getEl("live-forecast-status-box").innerHTML;
  assert.ok(readyHtml.includes("forecast-status-banner is-ready"));
  assert.ok(readyHtml.includes("6/6 Safety Gates Passed"));
  assert.ok(readyHtml.includes("42.0%%"));

  // 3. All 5 ML research scopes + 3 calibration artifacts + comparison table
  await dash.renderMlPage();
  for (const scope of ["division", "national", "ew_2w", "ew_3w", "ew_4w"]) {
    dash.setMlScope(scope);
    await new Promise((r) => setTimeout(r, 10));
    const tbodyHtml = getEl("ml-metrics-body").innerHTML;
    assert.ok(tbodyHtml.includes("<tr>"), "Missing comparison rows for scope " + scope);
  }
  const calHtml = getEl("calibration-artifacts-list").innerHTML;
  assert.strictEqual((calHtml.match(/class="ai-artifact-card /g) || []).length, 3);

  // 4. Alerts redesign: count chip, visible action, compact meta strip, expandable provenance, filter empty state
  await dash.renderAlertsPage("All");
  const alertsHtml = getEl("alerts-list-container").innerHTML;
  assert.ok(getEl("alerts-summary-count").textContent.includes("Advisories"));
  assert.ok(alertsHtml.includes("advisory-action-callout"));
  assert.ok(alertsHtml.includes("advisory-meta-strip"));
  assert.ok(alertsHtml.includes('<details class="advisory-provenance">'));
  assert.ok(alertsHtml.includes("<summary>Methodology &amp; Provenance</summary>"));

  await dash.renderAlertsPage("NonExistentCategory");
  assert.ok(getEl("alerts-list-container").innerHTML.includes("No advisories match this filter"));
})();
""" % (
            json.dumps(dash_js_path),
            json.dumps(ml_payload),
            json.dumps(ew_payload),
            json.dumps(cal_payload),
            json.dumps(alerts_payload),
            json.dumps(divisions_payload),
        )

        proc = subprocess.run(
            [node_bin, "-"],
            input=node_script,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"Phase 2 Node check failed:\n{proc.stderr}")

    def test_phase3_landing_overview_and_map_redesign(self) -> None:
        with self.client.get("/") as html_res:
            self.assertEqual(html_res.status_code, 200)
            html = html_res.get_data(as_text=True)
        for token in (
            'class="landing-snapshot-card"',
            'id="landing-snap-cases"',
            'id="governance"',
            'class="governance-card"',
            'class="kpi-card kpi-accent-blue"',
            'class="data-table overview-ranking-table"',
            'id="recent-activity-list" class="activity-list provenance-audit-list"',
            'class="card map-inspector-card" id="map-selected-panel"',
            'Unavailable</span>',
        ):
            self.assertIn(token, html)

        with self.client.get("/css/style.css") as css_res:
            self.assertEqual(css_res.status_code, 200)
            css = css_res.get_data(as_text=True)
        for selector in (
            ".landing-snapshot-wrap",
            ".governance-card",
            ".overview-weather-card",
            ".provenance-audit-item",
            ".map-metric-grid",
            ".breadcrumb-full",
            ".breadcrumb-short",
        ):
            self.assertIn(selector, css)

        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("Node.js not available for Phase 3 UI unit tests")

        app_js_path = str(Path(__file__).resolve().parents[1] / "frontend" / "js" / "app.js")
        dash_js_path = str(Path(__file__).resolve().parents[1] / "frontend" / "js" / "dashboard.js")
        map_js_path = str(Path(__file__).resolve().parents[1] / "frontend" / "js" / "map.js")
        dash_payload = self.client.get("/api/dashboard").get_json()
        map_payload = self.client.get("/api/map/divisions").get_json()
        reports_payload = self.client.get("/api/reports").get_json()

        node_script = """
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

const appCode = fs.readFileSync(%s, "utf8");
const dashCode = fs.readFileSync(%s, "utf8");
const mapCode = fs.readFileSync(%s, "utf8");
const dashPayload = %s;
const mapPayload = %s;
const reportsPayload = %s;

function makeClassList() {
  const set = new Set();
  return {
    add: (...c) => c.forEach((x) => set.add(x)),
    remove: (...c) => c.forEach((x) => set.delete(x)),
    toggle: (c, force) => {
      if (force === undefined) {
        if (set.has(c)) { set.delete(c); return false; }
        set.add(c); return true;
      }
      if (force) set.add(c); else set.delete(c);
      return force;
    },
    contains: (c) => set.has(c),
  };
}

function makeEl(id) {
  return {
    id,
    innerHTML: "",
    textContent: "",
    value: "",
    options: [],
    listeners: {},
    classList: makeClassList(),
    addEventListener(ev, fn) { this.listeners[ev] = fn; },
    setAttribute() {},
    focus() {},
    scrollIntoView() {},
  };
}

const els = new Map();
function getEl(id) {
  if (!els.has(id)) els.set(id, makeEl(id));
  return els.get(id);
}

let failDash = false;
const fakeLayer = () => ({
  clearLayers() {},
  addTo() { return this; },
  on() { return this; },
  bindPopup() { return this; },
  bindTooltip() { return this; },
  openPopup() {},
  setStyle() {},
  getBounds() { return {}; },
});

const sandbox = {
  URLSearchParams,
  console,
  setTimeout: (fn) => { if (typeof fn === "function") fn(); },
  localStorage: { getItem: () => null, setItem: () => {} },
  L: {
    map: () => ({ setView() { return this; }, invalidateSize() {}, fitBounds() {} }),
    tileLayer: () => ({ addTo() { return this; } }),
    layerGroup: () => fakeLayer(),
    geoJSON: (_geo, opts) => {
      if (opts && typeof opts.onEachFeature === "function" && _geo && Array.isArray(_geo.features)) {
        _geo.features.forEach((f) => opts.onEachFeature(f, fakeLayer()));
      }
      return fakeLayer();
    },
    circleMarker: () => fakeLayer(),
  },
  fetch: async (url) => {
    if (url.startsWith("/api/dashboard")) {
      if (failDash) throw new Error("network down");
      return { ok: true, status: 200, json: async () => dashPayload };
    }
    if (url.startsWith("/api/map/divisions")) {
      return { ok: true, status: 200, json: async () => mapPayload };
    }
    if (url.startsWith("/api/reports")) {
      return { ok: true, status: 200, json: async () => reportsPayload };
    }
    if (url.startsWith("/api/weather")) {
      return {
        ok: true,
        status: 200,
        json: async () => ({
          available: true,
          source: "NASA POWER Daily API",
          summary: { latest_date: "2026-06-03", latest_temp_c: 30.2, latest_humidity_pct: 78, total_14d_rain_mm: 54.4 },
        }),
      };
    }
    return { ok: true, status: 200, json: async () => ({ status: "ok", datasets: [], advisories: [] }) };
  },
  document: {
    activeElement: { tagName: "BODY" },
    getElementById: getEl,
    querySelectorAll: () => [],
    addEventListener: () => {},
  },
  window: {
    location: { search: "" },
    scrollTo: () => {},
    DengueGuardCharts: { renderDashboardCharts() {} },
  },
};
sandbox.window.window = sandbox.window;
vm.runInNewContext(dashCode, sandbox);
sandbox.window.DengueGuardDashboard = sandbox.window.DengueGuardDashboard;
vm.runInNewContext(mapCode, sandbox);
sandbox.window.DengueGuardMap = sandbox.window.DengueGuardMap;
vm.runInNewContext(appCode, sandbox);
const app = sandbox.window.DengueGuardApp;
const dash = sandbox.window.DengueGuardDashboard;
const mapMod = sandbox.window.DengueGuardMap;

(async () => {
  // 1. Landing snapshot hydrates from /api/dashboard
  await app.loadLandingSnapshot();
  assert.ok(getEl("landing-snap-cases").textContent.length > 0 && getEl("landing-snap-cases").textContent !== "—");
  assert.ok(getEl("landing-snap-high").textContent.includes("/ 8"));
  assert.ok(getEl("landing-snap-period").textContent.includes("Coverage:"));

  // Graceful fallback when /api/dashboard fails
  failDash = true;
  await app.loadLandingSnapshot();
  assert.strictEqual(getEl("landing-snap-cases").textContent, "—");
  failDash = false;

  // 2. Responsive breadcrumb full + short labels on navigateTo
  app.navigateTo("ai");
  const crumbHtml = getEl("breadcrumb-current").innerHTML;
  assert.ok(crumbHtml.includes("breadcrumb-full"));
  assert.ok(crumbHtml.includes("AI Risk Analysis"));
  assert.ok(crumbHtml.includes("breadcrumb-short") && crumbHtml.includes("AI Audit"));

  // 3. Overview KPIs, weather metric pills, CFR in ranking table, and compact provenance items
  await dash.renderOverview();
  assert.ok(getEl("overview-weather-strip").innerHTML.includes("overview-metric-pill"));
  assert.ok(getEl("district-ranking-body").innerHTML.includes("rank-badge"));
  assert.ok(getEl("district-ranking-body").innerHTML.includes("CFR)"));
  assert.ok(getEl("recent-activity-list").innerHTML.includes("provenance-audit-item"));

  // 4. Risk Map 2x2 metrics (Cases, Deaths, CFR, Incidence) + zero-match empty state
  await mapMod.initFullMap(true);
  const panelHtml = getEl("map-selected-panel").innerHTML;
  assert.ok(panelHtml.includes("map-metric-grid"));
  assert.ok(panelHtml.includes("Case Fatality (CFR)"));
  assert.ok(panelHtml.includes("Forecast Readiness"));
  assert.ok(panelHtml.includes("Inspect Weather"));

  mapMod.setSearch("NoSuchDivision");
  const emptyMapHtml = getEl("map-selected-panel").innerHTML;
  assert.ok(emptyMapHtml.includes("No divisions match the active filter"));
  assert.ok(emptyMapHtml.includes("Reset Map Filters"));
})();
""" % (
            json.dumps(app_js_path),
            json.dumps(dash_js_path),
            json.dumps(map_js_path),
            json.dumps(dash_payload),
            json.dumps(map_payload),
            json.dumps(reports_payload),
        )

        proc = subprocess.run(
            [node_bin, "-"],
            input=node_script,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"Phase 3 Node check failed:\n{proc.stderr}")

    def test_phase4_weather_reports_and_prevention_redesign(self) -> None:
        with self.client.get("/") as html_res:
            self.assertEqual(html_res.status_code, 200)
            html = html_res.get_data(as_text=True)
        for token in (
            'id="weather-status-banner"',
            'id="weather-kpi-temp-foot"',
            'id="reports-count-badge"',
            'id="reports-search-input"',
            'id="reports-status-filter"',
            'id="report-address-count"',
            'id="report-desc-count"',
            'id="report-photo-clear"',
            'class="card prevention-edu-card"',
            'id="checklist-reset-btn"',
            'class="checklist-storage-note"',
            'class="card clinical-guidance-card"',
        ):
            self.assertIn(token, html)

        with self.client.get("/css/style.css") as css_res:
            self.assertEqual(css_res.status_code, 200)
            css = css_res.get_data(as_text=True)
        for selector in (
            ".weather-status-banner",
            ".weather-status-grid",
            ".photo-upload-box",
            ".reports-filter-bar",
            ".prevention-edu-card",
            ".prevention-svg-well",
            ".checklist-storage-note",
        ):
            self.assertIn(selector, css)

        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("Node.js not available for Phase 4 UI unit tests")

        dash_js_path = str(Path(__file__).resolve().parents[1] / "frontend" / "js" / "dashboard.js")
        node_script = """
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

const dashCode = fs.readFileSync(%s, "utf8");

function makeClassList() {
  const set = new Set();
  return {
    add: (...c) => c.forEach((x) => set.add(x)),
    remove: (...c) => c.forEach((x) => set.delete(x)),
    toggle: (c, f) => (f ? set.add(c) : set.delete(c)),
    contains: (c) => set.has(c),
  };
}

function makeEl(id) {
  return {
    id,
    innerHTML: "",
    textContent: "",
    value: "",
    options: [],
    style: {},
    className: "",
    classList: makeClassList(),
    querySelector: () => ({ disabled: false }),
  };
}

const els = new Map();
function getEl(id) {
  if (!els.has(id)) els.set(id, makeEl(id));
  return els.get(id);
}

const storage = new Map();
let weatherAvailable = true;
const mockReports = [
  {
    id: 1,
    report_code: "DG-0001",
    reporter_name: "Amina",
    division: "Dhaka",
    address: "Mirpur 10 culvert",
    category: "Clogged Drain",
    description: "Standing water for 4 days",
    status: "Reported",
    created_at: "2026-06-01 10:00",
  },
  {
    id: 2,
    report_code: "DG-0002",
    reporter_name: "Rafiq",
    division: "Chattogram",
    address: "Agrabad yard",
    category: "Construction Site",
    description: "Basement puddle after rain",
    status: "Verified",
    created_at: "2026-06-02 12:00",
  },
];

const sandbox = {
  localStorage: {
    getItem: (k) => (storage.has(k) ? storage.get(k) : null),
    setItem: (k, v) => storage.set(k, String(v)),
  },
  document: { getElementById: getEl, querySelectorAll: () => [] },
  fetch: async (url, opts) => {
    if (url.startsWith("/api/weather")) {
      if (!weatherAvailable) {
        return { ok: false, status: 503, json: async () => ({ available: false, error: "NASA API timeout" }) };
      }
      return {
        ok: true,
        status: 200,
        json: async () => ({
          available: true,
          source: "NASA POWER Daily API",
          from_cache: true,
          date_range: "2026-11-10 to 2026-12-09",
          division: { id: "dhaka", name: "Dhaka", lat: 23.81, lon: 90.41 },
          summary: { latest_date: "2026-12-09", latest_temp_c: 22.4, latest_humidity_pct: 64.5, total_14d_rain_mm: 4.2 },
          daily: [{ obs_date: "2026-12-09", t2m: 22.4, t2m_max: 27.1, t2m_min: 18.0, precip_mm: 0.0, rh2m: 64.5 }],
        }),
      };
    }
    if (url === "/api/reports" && opts && opts.method === "POST") {
      const body = JSON.parse(opts.body);
      const created = {
        id: 3,
        report_code: "DG-0003",
        reporter_name: body.reporter_name || "Anonymous Citizen",
        division: body.division,
        address: body.address,
        category: body.category,
        description: body.description,
        status: "Reported",
        created_at: "2026-06-03 09:00",
      };
      mockReports.unshift(created);
      return { ok: true, status: 201, json: async () => ({ report: created }) };
    }
    if (url.startsWith("/api/reports")) {
      return {
        ok: true,
        status: 200,
        json: async () => ({ reports: mockReports, valid_statuses: ["Reported", "Under Review", "Verified", "Resolved"] }),
      };
    }
    return { ok: true, status: 200, json: async () => ({ divisions_2026: [], summary: {}, advisories: [] }) };
  },
  window: {
    DengueGuardCharts: { renderWeatherCharts() {}, renderDashboardCharts() {} },
    DengueGuardApp: { showToast() {}, escapeHtml: (s) => String(s ?? "") },
  },
};
sandbox.window.window = sandbox.window;
vm.runInNewContext(dashCode, sandbox);
const dash = sandbox.window.DengueGuardDashboard;

(async () => {
  // 1. Weather Intelligence: ready status banner + unavailable error state
  await dash.renderWeatherPage("dhaka", false);
  const wBanner = getEl("weather-status-banner").innerHTML;
  assert.ok(wBanner.includes("Station Coordinate") && wBanner.includes("-999 excluded"));
  assert.strictEqual(getEl("weather-kpi-temp").textContent, "22.4 °C");
  assert.ok(getEl("weather-kpi-temp-foot").textContent.includes("2026-12-09"));

  weatherAvailable = false;
  await dash.renderWeatherPage("dhaka", false);
  assert.strictEqual(getEl("weather-kpi-temp").textContent, "Unavailable");
  assert.ok(getEl("weather-status-banner").innerHTML.includes("Retry NASA POWER"));

  // 2. Citizen Reports: list, search & status filter, empty filter, and POST submission cleanup
  await dash.renderReportsPage();
  assert.strictEqual(getEl("reports-count-badge").textContent, "2 Reports");
  assert.ok(getEl("reports-status-filter").innerHTML.includes("Verified"));

  getEl("reports-search-input").value = "Mirpur";
  dash.filterReports();
  assert.strictEqual(getEl("reports-count-badge").textContent, "1 of 2 Reports");
  assert.ok(getEl("citizen-reports-list").innerHTML.includes("DG-0001"));

  getEl("reports-search-input").value = "NonexistentRoad";
  dash.filterReports();
  assert.ok(getEl("citizen-reports-list").innerHTML.includes("Reset Report Filters"));

  dash.resetReportFilters();
  assert.strictEqual(getEl("reports-count-badge").textContent, "2 Reports");

  getEl("report-name").value = "Karim";
  getEl("report-district").value = "Dhaka";
  getEl("report-address").value = "Dhanmondi 27 Road";
  getEl("report-category").value = "Stagnant Water";
  getEl("report-desc").value = "Uncovered water drum near market";
  let formResetCalled = false;
  const savedOk = await dash.handleReportSubmit(
    { preventDefault() {}, target: { querySelector: () => ({ disabled: false }), reset() { formResetCalled = true; } } },
    ""
  );
  assert.strictEqual(savedOk, true);
  assert.strictEqual(formResetCalled, true);
  assert.ok(getEl("report-success-box").textContent.includes("DG-0003"));
  assert.strictEqual(getEl("report-address-count").textContent, "0 / 180");

  // 3. Prevention checklist localStorage persistence & reset
  dash.renderPreventionPage();
  assert.strictEqual(getEl("checklist-progress-text").textContent, "0 of 6 completed (0%%)");
  dash.toggleChecklist("chk-1");
  dash.toggleChecklist("chk-2");
  assert.strictEqual(getEl("checklist-progress-text").textContent, "2 of 6 completed (33%%)");
  assert.strictEqual(getEl("checklist-progress-bar").style.width, "33%%");
  assert.ok(storage.get("dengueguard_checklist_v1").includes("chk-1"));
  dash.resetChecklist();
  assert.strictEqual(getEl("checklist-progress-text").textContent, "0 of 6 completed (0%%)");
})();
""" % json.dumps(dash_js_path)

        proc = subprocess.run(
            [node_bin, "-"],
            input=node_script,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"Phase 4 Node check failed:\n{proc.stderr}")

    def test_phase5_security_xss_moderation_csp_and_rate_limiting(self) -> None:
        # 1. Photo URL strict raster validation (reject quotes, onerror, SVG, bad base64, oversized)
        bad_photos = [
            'data:image/png;base64,iVBORw0KGgo=" onclick="alert(1)',
            'data:image/jpeg;base64,AAAA" onerror="alert(1)',
            "data:image/svg+xml;base64,PHN2ZyBvbmxvYWQ9YWxlcnQoMSk+PC9zdmc+",
            "data:image/png;base64,not-valid-base64!!!",
            "data:image/png;base64," + ("QUFB" * 400_000),
        ]
        for idx, photo_val in enumerate(bad_photos):
            res = self.client.post(
                "/api/reports",
                json={
                    "division": "Dhaka",
                    "address": f"Mirpur Road {idx + 1}",
                    "category": "Stagnant Water",
                    "description": "Validation check description.",
                    "photo_data": photo_val,
                },
            )
            self.assertEqual(res.status_code, 400, f"Expected 400 for malicious/invalid photo {idx}")

        # Valid 1x1-style tiny base64 payloads for PNG, JPEG, WebP, and GIF must succeed (201)
        valid_photos = [
            ("png", "data:image/png;base64,iVBORw0KGgo="),
            ("jpeg", "data:image/jpeg;base64,/9j/"),
            ("webp", "data:image/webp;base64,UklGRg=="),
            ("gif", "data:image/gif;base64,R0lGODlh"),
        ]
        for idx, (ext, pdata) in enumerate(valid_photos):
            ok_res = self.client.post(
                "/api/reports",
                json={
                    "division": "Dhaka",
                    "address": f"Valid Raster Test Road {idx} ({ext})",
                    "category": "Clogged Drain",
                    "description": f"Valid {ext} upload verification test.",
                    "photo_data": pdata,
                },
            )
            self.assertEqual(ok_res.status_code, 201, f"Valid {ext} upload rejected: {ok_res.get_json()}")

        # 2. Duplicate suppression & per-client rate limiting (5 accepted submissions / window -> 6th gets 429)
        dup_res = self.client.post(
            "/api/reports",
            json={
                "division": "Dhaka",
                "address": "Valid Raster Test Road 0 (png)",
                "category": "Clogged Drain",
                "description": "Valid png upload verification test.",
            },
        )
        self.assertEqual(dup_res.status_code, 429)
        self.assertTrue(dup_res.headers.get("Retry-After"))

        # Submit 5th unique accepted report -> 201, then 6th unique -> 429
        fifth_res = self.client.post(
            "/api/reports",
            json={
                "division": "Sylhet",
                "address": "Zindabazar Main Road",
                "category": "Stagnant Water",
                "description": "Fifth distinct submission within window.",
            },
        )
        self.assertEqual(fifth_res.status_code, 201)

        sixth_res = self.client.post(
            "/api/reports",
            json={
                "division": "Khulna",
                "address": "Shib Bari Circle",
                "category": "Other",
                "description": "Sixth distinct submission triggers rate limit.",
            },
        )
        self.assertEqual(sixth_res.status_code, 429)
        self.assertTrue(sixth_res.headers.get("Retry-After"))

        # 3. CSP header, non-duplicated Content-Type headers, privacy text, and CSS 1120px breadcrumb rule
        with self.client.get("/") as home_res:
            csp = home_res.headers.get("Content-Security-Policy", "")
            self.assertIn("object-src 'none'", csp)
            self.assertIn("frame-ancestors 'none'", csp)
            self.assertIn("https://*.tile.openstreetmap.org", csp)
            html_body = home_res.get_data(as_text=True)
            self.assertIn("do not enter full legal names", html_body)
            self.assertIn("avoid exact private house or apartment numbers", html_body)

        with self.client.get("/css/style.css") as css_res:
            ct_css = css_res.headers.get("Content-Type", "")
            self.assertEqual(ct_css.count("charset=utf-8"), 1, f"Duplicate charset in CSS header: {ct_css}")
            css_text = css_res.get_data(as_text=True)
            self.assertIn("@media (max-width: 1120px)", css_text)
            block_1120 = css_text.split("@media (max-width: 1120px)", 1)[1].split("@media (max-width: 980px)", 1)[0]
            self.assertIn(".breadcrumb-short", block_1120)

        with self.client.get("/robots.txt") as rob_res:
            ct_rob = rob_res.headers.get("Content-Type", "")
            self.assertEqual(ct_rob.count("charset=utf-8"), 1, f"Duplicate charset in robots.txt header: {ct_rob}")

        # 4. Node VM check: dashboard.js drops malicious photo_data and requires adminToken for moderation select
        node_bin = shutil.which("node")
        if node_bin:
            dash_js_path = str(config_module.FRONTEND_DIR / "js" / "dashboard.js")
            node_script = """
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");
const dashCode = fs.readFileSync(%s, "utf8");

const els = new Map();
function makeEl(id) {
  return { id, innerHTML: "", textContent: "", value: "", options: [], classList: { add() {}, remove() {}, toggle() {} } };
}
function getEl(id) {
  if (!els.has(id)) els.set(id, makeEl(id));
  return els.get(id);
}

const unsafeReports = [
  {
    id: 1,
    report_code: "RPT-0001",
    reporter_name: "Citizen",
    division: "Dhaka",
    address: "Mirpur 10",
    category: "Other",
    description: "Safe desc",
    status: "Pending Verification",
    created_at: "2026-06-03",
    photo_data: 'data:image/png;base64,AAAA" onerror="alert(1)'
  },
  {
    id: 2,
    report_code: "RPT-0002",
    reporter_name: "Citizen",
    division: "Dhaka",
    address: "Dhanmondi",
    category: "Other",
    description: "Valid PNG",
    status: "Pending Verification",
    created_at: "2026-06-03",
    photo_data: "data:image/png;base64,iVBORw0KGgo="
  }
];

let patchedAuthHeader = "";
const sandbox = {
  document: { getElementById: getEl, querySelectorAll: () => [] },
  fetch: async (url, opts) => {
    if (url === "/api/admin/login") {
      return { ok: true, status: 200, json: async () => ({ token: "signed-admin-token", expires_in_seconds: 7200 }) };
    }
    if (url.startsWith("/api/reports/") && opts && opts.method === "PATCH") {
      patchedAuthHeader = opts.headers && opts.headers.Authorization ? opts.headers.Authorization : "";
      return { ok: true, status: 200, json: async () => ({ report: { status: "Resolved" } }) };
    }
    if (url.startsWith("/api/reports")) {
      return { ok: true, status: 200, json: async () => ({ reports: unsafeReports, valid_statuses: ["Pending Verification", "Resolved"] }) };
    }
    return { ok: true, status: 200, json: async () => ({ advisories: [] }) };
  },
  window: { DengueGuardApp: { showToast() {}, escapeHtml: (s) => String(s ?? "") } },
};
sandbox.window.window = sandbox.window;
vm.runInNewContext(dashCode, sandbox);
const dash = sandbox.window.DengueGuardDashboard;

(async () => {
  await dash.renderReportsPage();
  const listHtml = getEl("citizen-reports-list").innerHTML;
  assert.strictEqual(listHtml.includes("onerror="), false, "Unsafe photo_data leaked into DOM");
  assert.ok(listHtml.includes("data:image/png;base64,iVBORw0KGgo="), "Valid PNG did not render");
  assert.ok(listHtml.includes("Moderation: Admin sign-in required"), "Unauth moderation select should be hidden");

  getEl("admin-username").value = "admin";
  getEl("admin-password").value = "password";
  await dash.handleAdminLogin({ preventDefault() {} });
  const adminHtml = getEl("citizen-reports-list").innerHTML;
  assert.ok(adminHtml.includes("Update report status"), "Admin moderation select missing after auth");

  await dash.updateReportStatus(2, "Resolved");
  assert.strictEqual(patchedAuthHeader, "Bearer signed-admin-token");
})();
""" % json.dumps(dash_js_path)
            proc = subprocess.run([node_bin, "-"], input=node_script, capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, f"Phase 5 Node security check failed:\n{proc.stderr}")


if __name__ == "__main__":
    unittest.main()
