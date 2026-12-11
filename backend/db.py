"""Dual PostgreSQL / SQLite database abstraction for DengueGuard BD.

- Local development & tests: uses SQLite at DB_PATH (zero external services needed).
- Production (Vercel): uses PostgreSQL when DATABASE_URL is set (persistent across
  serverless invocations). Refuses local SQLite fallback when running in production.
"""

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

from backend.config import DB_PATH, get_database_url, is_production_mode


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_db_backend_name() -> str:
    """Return active database engine ('postgres' or 'sqlite')."""
    db_url = get_database_url()
    if db_url.startswith("postgres://") or db_url.startswith("postgresql://"):
        return "postgres"
    if is_production_mode():
        raise RuntimeError(
            "SQLite is disabled in production mode. Set DATABASE_URL to a PostgreSQL instance."
        )
    return "sqlite"


class _DBSession:
    """Thin cross-driver session normalizing placeholders (? -> %s) and returning-ID inserts."""

    def __init__(self, raw_conn: Any, backend: str) -> None:
        self.raw_conn = raw_conn
        self.backend = backend

    def _adapt_sql(self, sql: str) -> str:
        if self.backend == "postgres":
            return sql.replace("?", "%s")
        return sql

    def execute(self, sql: str, params: Sequence[Any] = ()) -> Any:
        cur = self.raw_conn.cursor()
        cur.execute(self._adapt_sql(sql), tuple(params))
        return cur

    def executemany(self, sql: str, seq_of_params: Sequence[Sequence[Any]]) -> Any:
        cur = self.raw_conn.cursor()
        cur.executemany(self._adapt_sql(sql), [tuple(p) for p in seq_of_params])
        return cur

    def execute_ddl(self, statements: Sequence[str]) -> None:
        cur = self.raw_conn.cursor()
        for stmt in statements:
            clean = stmt.strip()
            if clean:
                cur.execute(clean)

    def insert_returning_id(self, sql_insert: str, params: Sequence[Any]) -> int:
        if self.backend == "postgres":
            cur = self.raw_conn.cursor()
            cur.execute(self._adapt_sql(sql_insert) + " RETURNING id", tuple(params))
            row = cur.fetchone()
            return int(row["id"])
        cur = self.execute(sql_insert, params)
        return int(cur.lastrowid)


@contextmanager
def get_connection() -> Iterator[_DBSession]:
    """Yield a transactional database session (PostgreSQL or SQLite)."""
    backend = get_db_backend_name()
    if backend == "postgres":
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:
            raise RuntimeError(
                "psycopg is required when DATABASE_URL points to PostgreSQL."
            ) from exc

        db_url = get_database_url()
        if db_url.startswith("postgres://"):
            db_url = "postgresql://" + db_url[len("postgres://") :]
        raw_conn = psycopg.connect(db_url, row_factory=dict_row)
    else:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        raw_conn = sqlite3.connect(DB_PATH)
        raw_conn.row_factory = sqlite3.Row

    session = _DBSession(raw_conn, backend)
    try:
        yield session
        raw_conn.commit()
    except Exception:
        raw_conn.rollback()
        raise
    finally:
        raw_conn.close()


def _ddl_statements(backend: str) -> List[str]:
    pk = "SERIAL PRIMARY KEY" if backend == "postgres" else "INTEGER PRIMARY KEY AUTOINCREMENT"
    real_t = "DOUBLE PRECISION" if backend == "postgres" else "REAL"
    return [
        f"""
        CREATE TABLE IF NOT EXISTS citizen_reports (
            id {pk},
            report_code TEXT UNIQUE NOT NULL,
            reporter_name TEXT NOT NULL,
            division TEXT NOT NULL,
            address TEXT NOT NULL,
            category TEXT NOT NULL,
            description TEXT NOT NULL,
            photo_data TEXT DEFAULT '',
            latitude {real_t},
            longitude {real_t},
            status TEXT NOT NULL DEFAULT 'Pending Verification',
            source_type TEXT NOT NULL DEFAULT 'community_submitted',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS weather_cache (
            id {pk},
            division_id TEXT NOT NULL,
            obs_date TEXT NOT NULL,
            t2m {real_t},
            t2m_max {real_t},
            t2m_min {real_t},
            precip_mm {real_t},
            rh2m {real_t},
            source TEXT NOT NULL,
            fetched_at TEXT NOT NULL,
            UNIQUE(division_id, obs_date)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS dataset_metadata (
            dataset_key TEXT PRIMARY KEY,
            source_name TEXT NOT NULL,
            source_url TEXT NOT NULL,
            date_range TEXT NOT NULL,
            geographic_level TEXT NOT NULL,
            record_count INTEGER NOT NULL,
            missing_count INTEGER NOT NULL,
            duplicate_count INTEGER NOT NULL,
            notes TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS upload_audit_log (
            id {pk},
            upload_code TEXT UNIQUE NOT NULL,
            original_filename TEXT NOT NULL,
            stored_raw_path TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            source_name TEXT NOT NULL,
            uploader TEXT NOT NULL,
            uploaded_at TEXT NOT NULL,
            row_count INTEGER NOT NULL,
            date_range TEXT NOT NULL,
            missing_weeks_note TEXT NOT NULL,
            status TEXT NOT NULL
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS weekly_division_observations (
            id {pk},
            upload_id INTEGER NOT NULL,
            division TEXT NOT NULL,
            division_id TEXT NOT NULL,
            iso_year INTEGER NOT NULL,
            iso_week INTEGER NOT NULL,
            week_end_date TEXT NOT NULL,
            dengue_cases INTEGER NOT NULL,
            source_name TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(division_id, iso_year, iso_week),
            FOREIGN KEY(upload_id) REFERENCES upload_audit_log(id)
        )
        """,
    ]


def init_db() -> None:
    """Create database tables if they do not already exist."""
    with get_connection() as conn:
        conn.execute_ddl(_ddl_statements(conn.backend))


def insert_citizen_report(
    reporter_name: str,
    division: str,
    address: str,
    category: str,
    description: str,
    photo_data: str = "",
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
) -> Dict[str, Any]:
    """Insert a validated citizen breeding-site report and return the created record."""
    now = utc_now_iso()
    with get_connection() as conn:
        row_id = conn.insert_returning_id(
            """
            INSERT INTO citizen_reports (
                report_code, reporter_name, division, address, category,
                description, photo_data, latitude, longitude, status,
                source_type, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'Pending Verification', 'community_submitted', ?, ?)
            """,
            (
                "TEMP",
                reporter_name,
                division,
                address,
                category,
                description,
                photo_data,
                latitude,
                longitude,
                now,
                now,
            ),
        )
        report_code = f"RPT-{row_id:04d}"
        conn.execute(
            "UPDATE citizen_reports SET report_code = ? WHERE id = ?",
            (report_code, row_id),
        )
        row = conn.execute(
            "SELECT * FROM citizen_reports WHERE id = ?", (row_id,)
        ).fetchone()
    return dict(row)


def list_citizen_reports(
    division: Optional[str] = None, status: Optional[str] = None
) -> List[Dict[str, Any]]:
    """Return citizen reports ordered newest-first, with optional filters."""
    query = "SELECT * FROM citizen_reports WHERE 1=1"
    params: List[Any] = []
    if division:
        query += " AND LOWER(division) = LOWER(?)"
        params.append(division.strip())
    if status:
        query += " AND LOWER(status) = LOWER(?)"
        params.append(status.strip())
    query += " ORDER BY id DESC"

    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(r) for r in rows]


def update_citizen_report_status(report_id: int, status: str) -> Optional[Dict[str, Any]]:
    """Update a report's moderation/action status and return the updated row."""
    now = utc_now_iso()
    with get_connection() as conn:
        cur = conn.execute(
            "UPDATE citizen_reports SET status = ?, updated_at = ? WHERE id = ?",
            (status, now, report_id),
        )
        if cur.rowcount == 0:
            return None
        row = conn.execute(
            "SELECT * FROM citizen_reports WHERE id = ?", (report_id,)
        ).fetchone()
    return dict(row)


def upsert_weather_rows(division_id: str, rows: List[Dict[str, Any]], source: str) -> None:
    """Cache daily weather observations in the active database."""
    now = utc_now_iso()
    with get_connection() as conn:
        conn.executemany(
            """
            INSERT INTO weather_cache (
                division_id, obs_date, t2m, t2m_max, t2m_min,
                precip_mm, rh2m, source, fetched_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(division_id, obs_date) DO UPDATE SET
                t2m = excluded.t2m,
                t2m_max = excluded.t2m_max,
                t2m_min = excluded.t2m_min,
                precip_mm = excluded.precip_mm,
                rh2m = excluded.rh2m,
                source = excluded.source,
                fetched_at = excluded.fetched_at
            """,
            [
                (
                    division_id,
                    r["obs_date"],
                    r["t2m"],
                    r["t2m_max"],
                    r["t2m_min"],
                    r["precip_mm"],
                    r["rh2m"],
                    source,
                    now,
                )
                for r in rows
            ],
        )


def get_cached_weather(division_id: str, limit_days: int = 30) -> List[Dict[str, Any]]:
    """Return cached daily weather rows for a division ordered chronologically."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT division_id, obs_date, t2m, t2m_max, t2m_min, precip_mm, rh2m, source, fetched_at
            FROM weather_cache
            WHERE division_id = ?
            ORDER BY obs_date DESC
            LIMIT ?
            """,
            (division_id, limit_days),
        ).fetchall()
    return [dict(r) for r in reversed(rows)]


def upsert_dataset_metadata(meta: Dict[str, Any]) -> None:
    """Record dataset source, date range, and validation counts."""
    now = utc_now_iso()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO dataset_metadata (
                dataset_key, source_name, source_url, date_range,
                geographic_level, record_count, missing_count,
                duplicate_count, notes, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(dataset_key) DO UPDATE SET
                source_name = excluded.source_name,
                source_url = excluded.source_url,
                date_range = excluded.date_range,
                geographic_level = excluded.geographic_level,
                record_count = excluded.record_count,
                missing_count = excluded.missing_count,
                duplicate_count = excluded.duplicate_count,
                notes = excluded.notes,
                updated_at = excluded.updated_at
            """,
            (
                meta["dataset_key"],
                meta["source_name"],
                meta["source_url"],
                meta["date_range"],
                meta["geographic_level"],
                meta["record_count"],
                meta["missing_count"],
                meta["duplicate_count"],
                meta["notes"],
                now,
            ),
        )


def list_dataset_metadata() -> List[Dict[str, Any]]:
    """Return all recorded dataset metadata rows."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM dataset_metadata ORDER BY dataset_key"
        ).fetchall()
    return [dict(r) for r in rows]


def find_existing_weekly_keys(keys: List[tuple]) -> List[tuple]:
    """Return (division_id, iso_year, iso_week) tuples already stored."""
    if not keys:
        return []
    existing: List[tuple] = []
    with get_connection() as conn:
        for div_id, yr, wk in keys:
            row = conn.execute(
                """
                SELECT division_id, iso_year, iso_week
                FROM weekly_division_observations
                WHERE division_id = ? AND iso_year = ? AND iso_week = ?
                """,
                (div_id, yr, wk),
            ).fetchone()
            if row:
                existing.append((row["division_id"], row["iso_year"], row["iso_week"]))
    return existing


def insert_weekly_upload(
    original_filename: str,
    stored_raw_path: str,
    sha256: str,
    source_name: str,
    uploader: str,
    row_count: int,
    date_range: str,
    missing_weeks_note: str,
    observations: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Atomically record upload audit metadata and validated weekly observations."""
    now = utc_now_iso()
    with get_connection() as conn:
        upload_id = conn.insert_returning_id(
            """
            INSERT INTO upload_audit_log (
                upload_code, original_filename, stored_raw_path, sha256,
                source_name, uploader, uploaded_at, row_count,
                date_range, missing_weeks_note, status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Ingested')
            """,
            (
                "TEMP",
                original_filename,
                stored_raw_path,
                sha256,
                source_name,
                uploader,
                now,
                row_count,
                date_range,
                missing_weeks_note,
            ),
        )
        upload_code = f"UPL-{upload_id:04d}"
        conn.execute(
            "UPDATE upload_audit_log SET upload_code = ? WHERE id = ?",
            (upload_code, upload_id),
        )
        conn.executemany(
            """
            INSERT INTO weekly_division_observations (
                upload_id, division, division_id, iso_year, iso_week,
                week_end_date, dengue_cases, source_name, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    upload_id,
                    obs["division"],
                    obs["division_id"],
                    obs["iso_year"],
                    obs["iso_week"],
                    obs["week_end_date"],
                    obs["dengue_cases"],
                    source_name,
                    now,
                )
                for obs in observations
            ],
        )
        audit_row = conn.execute(
            "SELECT * FROM upload_audit_log WHERE id = ?", (upload_id,)
        ).fetchone()
    return dict(audit_row)


def list_upload_audit_logs() -> List[Dict[str, Any]]:
    """Return administrator CSV upload audit records newest-first."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM upload_audit_log ORDER BY id DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def get_division_weekly_observations(
    division_id: str, limit_weeks: int = 12
) -> List[Dict[str, Any]]:
    """Return chronological validated weekly observations for a division."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT division, division_id, iso_year, iso_week, week_end_date,
                   dengue_cases, source_name, created_at
            FROM weekly_division_observations
            WHERE division_id = ?
            ORDER BY iso_year DESC, iso_week DESC
            LIMIT ?
            """,
            (division_id, limit_weeks),
        ).fetchall()
    return [dict(r) for r in reversed(rows)]
