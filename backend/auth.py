"""Administrator authentication, fail-fast production secret checks, and token authorization.

Credentials and signing keys are never exposed to frontend code or hardcoded.
In production (DENGUEGUARD_ENV=production or VERCEL_ENV=production), startup fails
unless DENGUEGUARD_SECRET_KEY, DENGUEGUARD_ADMIN_USER, DENGUEGUARD_ADMIN_PASSWORD_HASH,
DATABASE_URL, and persistent object storage credentials are properly configured.
"""

import argparse
import getpass
import os
import secrets
import time
from collections import defaultdict, deque
from functools import wraps
from typing import Any, Callable, Deque, Dict, Optional, Tuple

from flask import g, jsonify, request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash

from backend.config import (
    get_app_env,
    get_database_url,
    has_persistent_storage_credentials,
    is_production_mode,
)

# Ephemeral secret used ONLY in local development when DENGUEGUARD_SECRET_KEY is unset
_DEV_EPHEMERAL_SECRET = secrets.token_hex(32)
TOKEN_MAX_AGE_SECONDS = 7200
TOKEN_ISSUER = "dengueguard-bd"
TOKEN_SALT = "dengueguard-admin-auth-v1"

_PLACEHOLDER_MARKERS = (
    "change-me",
    "change_me",
    "replace-with",
    "replace_with",
    "your-secret",
    "your_password",
    "example",
)

# In-memory sliding-window brute-force & abuse trackers (per client IP)
_FAILED_LOGINS: Dict[str, Deque[float]] = defaultdict(deque)
LOGIN_MAX_FAILURES = 8
LOGIN_WINDOW_SECONDS = 900

_REPORT_SUBMISSIONS: Dict[str, Deque[float]] = defaultdict(deque)
REPORT_MAX_SUBMISSIONS = 5
REPORT_WINDOW_SECONDS = 600


def _looks_like_placeholder(value: str) -> bool:
    low = value.strip().lower()
    if low in {"secret", "password", "admin", "changeme", "default", "123456"}:
        return True
    return any(marker in low for marker in _PLACEHOLDER_MARKERS)


def is_https_enforced() -> bool:
    """Return True when HTTPS redirect/enforcement is active."""
    override = os.environ.get("DENGUEGUARD_FORCE_HTTPS", "").strip().lower()
    if override in ("true", "1", "yes"):
        return True
    if override in ("false", "0", "no"):
        return False
    return is_production_mode()


def get_token_max_age() -> int:
    raw = os.environ.get("DENGUEGUARD_TOKEN_TTL_SECONDS", "").strip()
    if not raw:
        return TOKEN_MAX_AGE_SECONDS
    try:
        ttl = int(raw)
        return max(300, min(ttl, 86400))
    except ValueError:
        return TOKEN_MAX_AGE_SECONDS


def validate_security_config() -> Dict[str, Any]:
    """Fail startup if production secrets, DB URL, or persistent storage creds are missing/weak."""
    prod = is_production_mode()
    if not prod:
        return {
            "env": get_app_env(),
            "production": False,
            "https_enforced": is_https_enforced(),
        }

    errors = []

    secret_key = os.environ.get("DENGUEGUARD_SECRET_KEY", "").strip()
    if not secret_key or len(secret_key) < 32 or _looks_like_placeholder(secret_key):
        errors.append(
            "DENGUEGUARD_SECRET_KEY must be set to a random value of at least 32 characters."
        )

    admin_user = os.environ.get("DENGUEGUARD_ADMIN_USER", "").strip()
    if not admin_user or len(admin_user) < 3 or _looks_like_placeholder(admin_user):
        errors.append(
            "DENGUEGUARD_ADMIN_USER must be set to a non-placeholder administrator username (>=3 chars)."
        )

    pw_hash = os.environ.get("DENGUEGUARD_ADMIN_PASSWORD_HASH", "").strip()
    if not pw_hash or not (pw_hash.startswith("scrypt:") or pw_hash.startswith("pbkdf2:")):
        errors.append(
            "DENGUEGUARD_ADMIN_PASSWORD_HASH must be set to a Werkzeug scrypt/pbkdf2 password hash."
        )

    db_url = get_database_url()
    if not db_url or not (db_url.startswith("postgres://") or db_url.startswith("postgresql://")):
        errors.append(
            "DATABASE_URL must be configured with a PostgreSQL connection string in production."
        )

    if not has_persistent_storage_credentials():
        errors.append(
            "Persistent object storage credentials missing (set BLOB_READ_WRITE_TOKEN or S3_BUCKET + AWS credentials)."
        )

    if errors:
        raise RuntimeError(
            "Production security configuration incomplete:\n- " + "\n- ".join(errors)
        )

    return {
        "env": "production",
        "production": True,
        "https_enforced": is_https_enforced(),
    }


def _get_secret_key() -> str:
    env_secret = os.environ.get("DENGUEGUARD_SECRET_KEY", "").strip()
    if is_production_mode():
        if not env_secret or len(env_secret) < 32 or _looks_like_placeholder(env_secret):
            raise RuntimeError("DENGUEGUARD_SECRET_KEY is missing or weak in production.")
        return env_secret
    return env_secret or _DEV_EPHEMERAL_SECRET


def _get_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(_get_secret_key(), salt=TOKEN_SALT)


def verify_admin_credentials(username: str, password: str) -> bool:
    """Verify administrator credentials from environment variables (fail closed if unset)."""
    expected_user = os.environ.get("DENGUEGUARD_ADMIN_USER", "").strip()
    env_hash = os.environ.get("DENGUEGUARD_ADMIN_PASSWORD_HASH", "").strip()
    env_pw = os.environ.get("DENGUEGUARD_ADMIN_PASSWORD", "")

    if not username or not password or not expected_user:
        return False
    if not secrets.compare_digest(username.strip(), expected_user):
        return False

    if env_hash:
        return check_password_hash(env_hash, password)

    # Plaintext DENGUEGUARD_ADMIN_PASSWORD is allowed ONLY outside production (local dev / tests)
    if not is_production_mode() and env_pw:
        return secrets.compare_digest(password, env_pw)

    return False


def check_login_rate_limit(client_key: str) -> Tuple[bool, int]:
    """Return (allowed, retry_after_seconds) for login brute-force protection."""
    now = time.monotonic()
    q = _FAILED_LOGINS[client_key]
    while q and (now - q[0]) > LOGIN_WINDOW_SECONDS:
        q.popleft()
    if len(q) >= LOGIN_MAX_FAILURES:
        retry_after = max(1, int(LOGIN_WINDOW_SECONDS - (now - q[0])))
        return False, retry_after
    return True, 0


def record_login_failure(client_key: str) -> None:
    _FAILED_LOGINS[client_key].append(time.monotonic())


def clear_login_failures(client_key: str) -> None:
    _FAILED_LOGINS.pop(client_key, None)


def reset_login_rate_limits() -> None:
    """Clear login rate-limit state (used in isolated unit tests)."""
    _FAILED_LOGINS.clear()


def _prune_window(queue: Deque[float], window_seconds: int, now: float) -> None:
    while queue and (now - queue[0]) > window_seconds:
        queue.popleft()


def check_report_rate_limit(client_key: str) -> Tuple[bool, int]:
    """Return (allowed, retry_after_seconds) for citizen report anti-spam throttling."""
    now = time.monotonic()
    q = _REPORT_SUBMISSIONS[client_key]
    _prune_window(q, REPORT_WINDOW_SECONDS, now)
    if len(q) >= REPORT_MAX_SUBMISSIONS:
        retry_after = max(1, int(REPORT_WINDOW_SECONDS - (now - q[0])))
        return False, retry_after
    return True, 0


def record_report_submission(client_key: str) -> None:
    _REPORT_SUBMISSIONS[client_key].append(time.monotonic())


def reset_report_rate_limits() -> None:
    """Clear citizen report rate-limit state (used in isolated unit tests)."""
    _REPORT_SUBMISSIONS.clear()


def issue_admin_token(username: str) -> str:
    """Create a signed time-limited admin bearer token."""
    s = _get_serializer()
    return s.dumps(
        {
            "sub": username,
            "role": "admin",
            "iss": TOKEN_ISSUER,
            "jti": secrets.token_hex(8),
        }
    )


def decode_admin_token(token: str) -> Optional[Dict[str, Any]]:
    """Validate and decode a bearer token; return None if invalid or expired."""
    try:
        s = _get_serializer()
        data = s.loads(token, max_age=get_token_max_age())
    except (BadSignature, SignatureExpired, RuntimeError):
        return None
    if not isinstance(data, dict) or data.get("iss") != TOKEN_ISSUER:
        return None
    return data


def require_admin(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Flask route decorator enforcing valid admin bearer token authorization."""

    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any):
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return jsonify({"error": "Authentication required. Provide Bearer token."}), 401
        token = auth_header.split(" ", 1)[1].strip()
        if not token:
            return jsonify({"error": "Empty administrator token."}), 401
        claims = decode_admin_token(token)
        if not claims:
            return jsonify({"error": "Invalid or expired administrator token."}), 401
        if claims.get("role") != "admin":
            return jsonify({"error": "Forbidden: administrator role required."}), 403
        g.admin_user = claims.get("sub", "admin")
        return fn(*args, **kwargs)

    return wrapper


def main() -> None:
    parser = argparse.ArgumentParser(description="DengueGuard BD Admin Security Helper")
    parser.add_argument(
        "--hash-password",
        action="store_true",
        help="Interactively generate a DENGUEGUARD_ADMIN_PASSWORD_HASH string",
    )
    parser.add_argument(
        "--generate-secret",
        action="store_true",
        help="Generate a strong 64-char hex DENGUEGUARD_SECRET_KEY",
    )
    args = parser.parse_args()
    if args.generate_secret:
        print(secrets.token_hex(32))
    if args.hash_password:
        pw = getpass.getpass("Enter administrator password (>= 12 chars): ")
        if len(pw) < 12:
            raise SystemExit("Password must be at least 12 characters.")
        print(generate_password_hash(pw))


if __name__ == "__main__":
    main()
