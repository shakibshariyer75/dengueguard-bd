"""Persistent raw-upload object storage adapter for DengueGuard BD.

- Local development & tests: writes unmodified raw CSV bytes to UPLOADS_RAW_DIR
  with safe path validation and restrictive POSIX permissions.
- Production / Vercel: uploads unmodified raw CSV bytes to persistent external
  object storage (Vercel Blob via BLOB_READ_WRITE_TOKEN or S3-compatible bucket).
  Never writes permanent user/admin artifacts to ephemeral Vercel /tmp.
"""

import os
from pathlib import Path
from typing import Optional

import requests

from backend.config import UPLOADS_RAW_DIR, is_production_mode, is_vercel_runtime

VERCEL_BLOB_PUT_BASE = "https://blob.vercel-storage.com"
VERCEL_BLOB_API_VERSION = "10"


class LocalRawUploadStorage:
    """Local filesystem storage for development/testing ONLY."""

    backend_name = "local"

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir

    def save_raw_csv(self, object_key: str, raw_bytes: bytes) -> str:
        resolved_base = self.base_dir.resolve()
        resolved_base.mkdir(parents=True, exist_ok=True)
        if os.name == "posix":
            try:
                os.chmod(resolved_base, 0o700)
            except OSError:
                pass

        # Strip directory components to guarantee flat, safe filename inside base_dir
        leaf_name = Path(object_key).name
        target_path = (resolved_base / leaf_name).resolve()
        if target_path.parent != resolved_base:
            raise ValueError("Invalid local upload path outside upload root.")

        target_path.write_bytes(raw_bytes)
        if os.name == "posix":
            try:
                os.chmod(target_path, 0o600)
            except OSError:
                pass
        return str(target_path)


class VercelBlobStorage:
    """Vercel Blob REST API persistent object storage adapter."""

    backend_name = "vercel_blob"

    def __init__(self, rw_token: str, prefix: str = "dengueguard-raw-uploads") -> None:
        if not rw_token.strip():
            raise ValueError("BLOB_READ_WRITE_TOKEN must be configured for Vercel Blob storage.")
        self.rw_token = rw_token.strip()
        self.prefix = prefix.strip("/")

    def save_raw_csv(self, object_key: str, raw_bytes: bytes) -> str:
        safe_leaf = Path(object_key).name
        blob_path = f"{self.prefix}/{safe_leaf}"
        url = f"{VERCEL_BLOB_PUT_BASE}/{blob_path}"
        headers = {
            "Authorization": f"Bearer {self.rw_token}",
            "x-api-version": VERCEL_BLOB_API_VERSION,
            "Content-Type": "text/csv; charset=utf-8",
            "x-add-random-suffix": "0",
        }
        resp = requests.put(url, headers=headers, data=raw_bytes, timeout=20)
        resp.raise_for_status()
        payload = resp.json()
        return str(payload.get("url") or f"vercel-blob://{blob_path}")


class S3CompatibleStorage:
    """S3 / Cloudflare R2 / Supabase Storage S3-compatible persistent object adapter."""

    backend_name = "s3"

    def __init__(
        self,
        bucket: str,
        access_key_id: str,
        secret_access_key: str,
        region: str = "auto",
        endpoint_url: Optional[str] = None,
        prefix: str = "dengueguard-raw-uploads",
    ) -> None:
        try:
            import boto3  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "boto3 is required when using DENGUEGUARD_STORAGE_BACKEND=s3."
            ) from exc

        self.bucket = bucket
        self.prefix = prefix.strip("/")
        self.client = boto3.client(
            "s3",
            region_name=region,
            endpoint_url=endpoint_url or None,
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
        )

    def save_raw_csv(self, object_key: str, raw_bytes: bytes) -> str:
        safe_leaf = Path(object_key).name
        key = f"{self.prefix}/{safe_leaf}"
        self.client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=raw_bytes,
            ContentType="text/csv; charset=utf-8",
        )
        return f"s3://{self.bucket}/{key}"


def get_storage_adapter(uploads_dir: Optional[Path] = None):
    """Select persistent object storage for production/Vercel or local folder for dev."""
    explicit = os.environ.get("DENGUEGUARD_STORAGE_BACKEND", "auto").strip().lower()
    blob_token = os.environ.get("BLOB_READ_WRITE_TOKEN", "").strip()
    s3_bucket = os.environ.get("S3_BUCKET", "").strip()
    s3_key = (
        os.environ.get("S3_ACCESS_KEY_ID", "").strip()
        or os.environ.get("AWS_ACCESS_KEY_ID", "").strip()
    )
    s3_secret = (
        os.environ.get("S3_SECRET_ACCESS_KEY", "").strip()
        or os.environ.get("AWS_SECRET_ACCESS_KEY", "").strip()
    )
    s3_region = os.environ.get("S3_REGION", "auto").strip() or "auto"
    s3_endpoint = os.environ.get("S3_ENDPOINT_URL", "").strip() or None

    if explicit == "vercel_blob" or (explicit == "auto" and blob_token):
        return VercelBlobStorage(rw_token=blob_token)

    if explicit == "s3" or (explicit == "auto" and s3_bucket and s3_key and s3_secret):
        return S3CompatibleStorage(
            bucket=s3_bucket,
            access_key_id=s3_key,
            secret_access_key=s3_secret,
            region=s3_region,
            endpoint_url=s3_endpoint,
        )

    if is_production_mode() or is_vercel_runtime():
        raise RuntimeError(
            "Persistent object storage required in Vercel/production runtime "
            "(configure BLOB_READ_WRITE_TOKEN or S3_BUCKET credentials; local /tmp is not allowed)."
        )

    return LocalRawUploadStorage(uploads_dir or UPLOADS_RAW_DIR)
