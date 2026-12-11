# DengueGuard BD — Vercel Production Deployment Guide

This guide covers deploying **DengueGuard BD** to **Vercel (Python/Flask Runtime)** with persistent external PostgreSQL and object storage.

---

## 1. Vercel Compatibility Summary

- **Entrypoint:** `pyproject.toml` configures `[tool.vercel] entrypoint = "backend.app:app"` using Vercel's native zero-config Flask runtime (preserving original `PATH_INFO` for `/`, `/healthz`, and `/api/*`).
- **Runtime:** Python `3.12` (`.python-version`) matching local `scikit-learn` / `joblib` serialization.
- **Static Assets:** Served natively by Flask in `backend/app.py` (`serve_frontend`), routing `/css/*`, `/js/*`, and `/assets/*` directly from `frontend/` with MIME types and HTTP 404 handling for missing files.
- **ML & Data Bundle Size:**
  - Included project code, UI, geoBoundaries GeoJSON, processed CSVs/JSONs, and `models/ew_research_v1_{2,3,4}w.joblib`: **~5 MB**.
  - Python packages (`scipy`, `pandas`, `scikit-learn`, `numpy`, `joblib`, `Flask`, `psycopg[binary]`): **~300 MB uncompressed**.
  - Large offline research files (`data/raw/dghs-cleanpulse/**`, `data/raw/nasa_power_2022_2024/**`, `tests/**`, `.venv/**`) are excluded via `.vercelignore` and `vercel.json` `excludeFiles`, keeping the deployment inside Vercel's **500 MB** Python runtime limit (and `VERCEL_SUPPORT_LARGE_FUNCTIONS=1` can be enabled in Project Settings if future ML libraries expand).

---

## 2. Required External Managed Services (No Ephemeral SQLite or `/tmp`)

Vercel Serverless Functions use a **read-only project filesystem** with ephemeral `/tmp`. Therefore:
1. **Managed PostgreSQL (`DATABASE_URL`):** Provision a free/starter PostgreSQL database via **Neon**, **Supabase**, or **Vercel Marketplace Postgres**. Copy its SSL connection string (`postgresql://...?sslmode=require`).
2. **Persistent Object Storage (`BLOB_READ_WRITE_TOKEN` or S3/R2):**
   - **Recommended:** Create a **Vercel Blob Store** inside your Vercel Project (`Storage -> Connect Store -> Blob`). Vercel automatically injects `BLOB_READ_WRITE_TOKEN`.
   - **Alternative:** Set `DENGUEGUARD_STORAGE_BACKEND=s3`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`, `S3_REGION`, and optional `S3_ENDPOINT_URL`.

---

## 3. Production Environment Variables

Generate strong secrets locally before configuring Vercel (**never commit real values to Git**):

```powershell
.\.venv\Scripts\python.exe -m backend.auth --generate-secret
.\.venv\Scripts\python.exe -m backend.auth --hash-password
```

Configure these in **Vercel -> Project -> Settings -> Environment Variables** (for `Production` and `Preview`):

| Variable | Required | Purpose |
| --- | --- | --- |
| `DENGUEGUARD_ENV` | Yes (`production`) | Enables strict fail-fast security & external DB/storage enforcement |
| `DENGUEGUARD_SECRET_KEY` | Yes (`>= 32` chars) | Signs timed administrator Bearer tokens |
| `DENGUEGUARD_ADMIN_USER` | Yes | Administrator username for `/api/admin/login` |
| `DENGUEGUARD_ADMIN_PASSWORD_HASH` | Yes | Werkzeug `scrypt:` / `pbkdf2:` password hash (plaintext rejected in prod) |
| `DATABASE_URL` | Yes | PostgreSQL URI (`postgresql://...`) for citizen reports, weather cache, audit log & weekly uploads |
| `BLOB_READ_WRITE_TOKEN` | Yes (or S3 env vars) | Persistent raw CSV archival via Vercel Blob |
| `DENGUEGUARD_FORCE_HTTPS` | Recommended (`true`) | Redirects HTTP -> HTTPS and enforces TLS on `/api/*` |
| `VERCEL_SUPPORT_LARGE_FUNCTIONS` | Optional (`1`) | Allows ML bundles > 500 MB on Vercel Fluid Compute if needed |

---

## 4. Clean Database Initialization, Backup & Recovery

1. **Initialize PostgreSQL schema & verify models before traffic:**
   ```powershell
   $env:DENGUEGUARD_ENV="production"
   $env:DENGUEGUARD_SECRET_KEY="<64-char-hex>"
   $env:DENGUEGUARD_ADMIN_USER="<admin-user>"
   $env:DENGUEGUARD_ADMIN_PASSWORD_HASH="<scrypt-hash>"
   $env:DATABASE_URL="postgresql://..."
   $env:BLOB_READ_WRITE_TOKEN="vercel_blob_rw_..."
   .\.venv\Scripts\python.exe -m backend.init_storage
   ```
   *(App startup also calls `_ensure_processed_data()` safely on first cold start without overwriting existing rows or writing to the read-only filesystem.)*

2. **Backup & Recovery:**
   - **PostgreSQL (Production):** Enable automated Point-in-Time / daily snapshots in Neon/Supabase, or run `pg_dump "$DATABASE_URL" -Fc -f backup_$(date +%F).dump` and restore with `pg_restore -d "$DATABASE_URL" backup.dump`.
   - **SQLite (Local Development):** Create consistent online backups via `sqlite3 data/dengueguard.db ".backup data/dengueguard_backup.db"`.
   - **Raw Uploaded CSVs:** Preserved immutably with SHA-256 checksums inside Vercel Blob/S3 (`stored_raw_path` recorded in `upload_audit_log`).

---

## 5. GitHub -> Vercel Deployment Steps

1. Confirm `.gitignore` excludes `.env`, `.venv/`, `data/dengueguard.db`, `data/uploads/raw/*`, and raw research subfolders while keeping `backend/`, `frontend/`, `models/`, `data/processed/`, `data/raw/bangladesh_divisions.geojson`, `pyproject.toml`, `requirements.txt`, `vercel.json`, and `.env.example` tracked.
2. Push your repository to GitHub (`git init && git add . && git status` to double-check no secrets appear!).
3. In the **Vercel Dashboard**, click **Add New... -> Project -> Import Git Repository**.
4. Keep Vercel's detected **Flask** Framework Preset (configured via `pyproject.toml` + `vercel.json`).
5. Add all Environment Variables listed in Section 3, attach your **Vercel Blob Store** & **PostgreSQL (`DATABASE_URL`)**, and click **Deploy**.
6. Verify deployment health by visiting `https://<your-vercel-domain>/api/health` (`status: "ok"`, `database_backend: "postgres"`, `models_ready: true`).
