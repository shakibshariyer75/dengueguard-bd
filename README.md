# DengueGuard BD — Competition MVP

**TechArenaX Vibe Coding Challenge Season 01**  
A full-stack public health intelligence platform for Bangladesh dengue surveillance visualization, NASA POWER weather tracking, citizen breeding-site reporting, and honest ML feasibility evaluation.

## Project Structure

```text
dengueguard-bd/
├── pyproject.toml               # Official Vercel Python/Flask entrypoint (backend.app:app) & dependencies
├── vercel.json                  # Vercel Edge static rewrites & backend/app.py function config
├── .vercelignore                # Excludes .venv, tests, and offline raw archives
├── .env.example                 # Documented environment variable template
├── DEPLOYMENT.md                # Full Vercel + PostgreSQL + Vercel Blob deployment guide
├── requirements.txt             # Production dependencies (Flask, Pandas, Scikit-learn, psycopg, etc.)
├── README.md                    # Setup, competition checklist, and usage instructions
├── data/
│   ├── raw/                     # Untouched raw DGHS CSVs & geoBoundaries ADM1 GeoJSON
│   ├── processed/               # Cleaned CSVs, data_quality_report.json, early_warning_research.json, calibration_report.json
│   ├── uploads/raw/             # Local dev raw CSV preservation (Vercel Blob/S3 used in production)
│   └── dengueguard.db           # Local dev SQLite DB (PostgreSQL used in production)
├── models/                      # Serialized joblib model bundles (ew_research_v1_{2,3,4}w.joblib) + manifest.json
├── backend/
│   ├── config.py                # Paths, 8 Bangladesh divisions, runtime & safety-gate config
│   ├── db.py                    # Dual PostgreSQL (production) / SQLite (local) DB abstraction
│   ├── storage_adapter.py       # Vercel Blob / S3 (production) & local folder (dev) upload adapter
│   ├── auth.py                  # Fail-fast production secret checks, scrypt verification, Bearer tokens & rate limit
│   ├── init_storage.py          # Clean DB bootstrap + joblib/manifest verification script
│   ├── data_pipeline.py         # DGHS validation, cleaning & provenance audit
│   ├── weather_service.py       # NASA POWER Daily API client + DB weather cache
│   ├── ml_pipeline.py           # Chronological 1-week ML experiment & feasibility audit
│   ├── early_warning_research.py # 2-, 3-, and 4-week-ahead early warning benchmark pipeline
│   ├── model_calibration.py     # Chronological calibration evaluation + joblib serialization
│   ├── ingestion_service.py     # Schema/continuity/duplicate-validated weekly CSV ingestion
│   ├── inference_service.py     # 6-gate safety-checked live forecast inference service
│   └── app.py                   # Flask server, security headers, HTTPS enforcement & REST APIs
└── frontend/                    # HTML5, CSS3, JavaScript, Leaflet.js, Chart.js, Lucide icons
```

## Setup & Running Locally (Windows PowerShell)

1. **Create and activate virtual environment (first time only):**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

2. **Run the data cleaning, research benchmark, calibration, and model serialization pipelines:**
   ```powershell
   .\.venv\Scripts\python.exe -m backend.data_pipeline
   .\.venv\Scripts\python.exe -m backend.ml_pipeline
   .\.venv\Scripts\python.exe -m backend.early_warning_research
   .\.venv\Scripts\python.exe -m backend.model_calibration
   ```

3. **Configure administrator credentials (recommended for production/demo ingestion) & start Flask:**
   ```powershell
   $env:DENGUEGUARD_SECRET_KEY = "replace-with-strong-random-secret"
   $env:DENGUEGUARD_ADMIN_USER = "admin"
   $env:DENGUEGUARD_ADMIN_PASSWORD = "replace-with-strong-password"
   .\.venv\Scripts\python.exe backend\app.py
   ```
   Open **http://127.0.0.1:5000** in your browser.

4. **Run automated tests:**
   ```powershell
   .\.venv\Scripts\python.exe -m unittest discover -s tests -v
   ```

5. **Vercel Production Deployment:**
   See [DEPLOYMENT.md](DEPLOYMENT.md) for PostgreSQL (`DATABASE_URL`), Vercel Blob (`BLOB_READ_WRITE_TOKEN`), fail-fast production environment variables (`.env.example`), backup/recovery commands, and GitHub-to-Vercel deployment steps.

## Competition Release Checklist & Governance

- **AI Tools Disclosure:** Built with human-led software engineering, public-health domain design, and verification assisted by AI coding agents (`Antigravity` / LLM pair-programming). All datasets, model accuracy/Brier metrics, calibration curves, and tests were executed empirically and never fabricated.
- **3-Minute Judge Demo Video Outline:**
  1. `0:00–0:30` Problem & Data Integrity: Landing page transparency strip explaining real DGHS snapshot bounds vs. live NASA POWER weather and zero fake district predictions.
  2. `0:30–1:15` Surveillance Overview & Risk Map: Show official 8-division GeoJSON choropleth, 2026 YTD burden KPIs, and live NASA POWER temperature/rainfall/humidity charts.
  3. `1:15–2:00` Citizen Breeding-Site Reporting: Submit a live field report with address and category; show persistence & instant appearance on map pins and Advisories.
  4. `2:00–2:45` AI Risk Analysis & Safety Gates: Walk through Section 1 (`Live Forecast Disabled` across 6 safety gates), Section 2 (`2w`/`3w`/`4w` chronological research + permutation explainability), and Section 3 (Platt/Isotonic probability calibration & `joblib` bundles).
  5. `2:45–3:00` Production Readiness: Highlight PostgreSQL + Vercel Blob persistence, hashed admin auth, and fail-closed deployment safety.
- **Known Limitations:** Live public forecasts stay disabled without admin-ingested contiguous weekly CSVs (`<= 21` days old); district-level (`ADM2`) ML remains disabled due to lack of historical ADM2 series; `2023` epidemic base-rate shift affects `2w`/`3w` Platt probability calibration.

## Verified Data Sources, Calibration & Safety Gates

- **Dengue Surveillance:** DGHS Bangladesh HEOC Dynamic Dashboard snapshot (`2018`–`2026-06-03`) via `bangladesh-dengue-2018-2025`, plus `dataset_B` (`mendeley/B/v2`) validated separately (`2020–2025`). Live scraping of `heoc_dengue_v1.php` returned HTTP `404` on `2026-12-10`, so verified archived snapshots are used with explicit date ranges.
- **Geographic Boundaries:** Official Bangladesh 8-division (`ADM1`) boundaries from `geoBoundaries`. District-level (`ADM2`) time series is unavailable in the verified dataset.
- **Weather Observations:** Live daily `T2M`, `T2M_MAX`, `T2M_MIN`, `PRECTOTCORR`, and `RH2M` from the **NASA POWER Daily API** (`-999` unprocessed days filtered out; cached in SQLite).
- **Early Warning Research & Calibration (`2w`, `3w`, `4w`):** Chronological `2022–2023` training/calibration (`TimeSeriesSplit`) vs. untouched `2024` holdout evaluation, serialized in `models/ew_research_v1_{2,3,4}w.joblib` alongside `models/manifest.json` and `data/processed/calibration_report.json`.
- **Live Inference Safety Gates (`/api/forecast`):** Live public forecasts remain disabled (`forecast_available: false`) unless all 6 gates pass: supported horizon artifact, verified acceptable calibration, `>= 4` contiguous weeks of admin-validated weekly CSV observations (`POST /api/admin/upload-weekly-csv`), observation recency `<= 21` days, aligned NASA POWER weather, and strict feature schema validation.
