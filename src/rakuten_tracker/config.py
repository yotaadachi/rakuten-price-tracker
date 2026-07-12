from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - package dependency should provide this
    load_dotenv = None


PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    db_path: Path
    log_level: str
    log_file: Optional[Path]
    lock_file: Path
    api_timeout_seconds: float
    api_force_ipv4: bool
    check_retry_attempts: int
    check_retry_base_delay_seconds: float
    rakuten_application_id: Optional[str]
    rakuten_access_key: Optional[str]
    rakuten_affiliate_id: Optional[str]
    notification_webhook_url: Optional[str]
    notification_email_to: Optional[str]
    smtp_host: Optional[str]
    smtp_port: int
    smtp_username: Optional[str]
    smtp_password: Optional[str]
    smtp_from: Optional[str]
    smtp_use_tls: bool
    smtp_use_ssl: bool


def load_settings(env_file: Optional[Path] = None) -> Settings:
    env_path = env_file or PROJECT_ROOT / ".env"
    if load_dotenv is not None:
        load_dotenv(env_path)
    else:
        _load_simple_env_file(env_path)

    db_path = Path(os.getenv("RAKUTEN_TRACKER_DB_PATH", "data/rakuten_tracker.sqlite3"))
    log_file_value = os.getenv("RAKUTEN_TRACKER_LOG_FILE", "logs/rakuten_tracker.log")
    lock_file = Path(os.getenv("RAKUTEN_TRACKER_LOCK_FILE", "data/rakuten_tracker.check.lock"))

    return Settings(
        db_path=_resolve_project_path(db_path),
        log_level=os.getenv("RAKUTEN_TRACKER_LOG_LEVEL", "INFO").upper(),
        log_file=_resolve_project_path(Path(log_file_value)) if log_file_value else None,
        lock_file=_resolve_project_path(lock_file),
        api_timeout_seconds=_positive_float_env("RAKUTEN_API_TIMEOUT_SECONDS", 10.0),
        api_force_ipv4=_bool_env("RAKUTEN_API_FORCE_IPV4", False),
        check_retry_attempts=_positive_int_env("RAKUTEN_CHECK_RETRY_ATTEMPTS", 3),
        check_retry_base_delay_seconds=_positive_float_env(
            "RAKUTEN_CHECK_RETRY_BASE_DELAY_SECONDS",
            1.0,
        ),
        rakuten_application_id=os.getenv("RAKUTEN_APPLICATION_ID") or None,
        rakuten_access_key=os.getenv("RAKUTEN_ACCESS_KEY") or None,
        rakuten_affiliate_id=os.getenv("RAKUTEN_AFFILIATE_ID") or None,
        notification_webhook_url=os.getenv("NOTIFICATION_WEBHOOK_URL") or None,
        notification_email_to=os.getenv("NOTIFICATION_EMAIL_TO") or None,
        smtp_host=os.getenv("SMTP_HOST") or None,
        smtp_port=_positive_int_env("SMTP_PORT", 587),
        smtp_username=os.getenv("SMTP_USERNAME") or None,
        smtp_password=_optional_secret_env("SMTP_PASSWORD"),
        smtp_from=os.getenv("SMTP_FROM") or os.getenv("SMTP_USERNAME") or None,
        smtp_use_tls=_bool_env("SMTP_USE_TLS", True),
        smtp_use_ssl=_bool_env("SMTP_USE_SSL", False),
    )


def _resolve_project_path(path: Path) -> Path:
    if path.is_absolute():
        return path
    return PROJECT_ROOT / path


def _load_simple_env_file(env_path: Path) -> None:
    if not env_path.exists():
        return

    for line in env_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def _positive_int_env(name: str, default: int) -> int:
    raw_value = os.getenv(name)
    if raw_value is None or raw_value == "":
        return default
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if value <= 0:
        raise ValueError(f"{name} must be greater than 0")
    return value


def _positive_float_env(name: str, default: float) -> float:
    raw_value = os.getenv(name)
    if raw_value is None or raw_value == "":
        return default
    try:
        value = float(raw_value)
    except ValueError as exc:
        raise ValueError(f"{name} must be a number") from exc
    if value <= 0:
        raise ValueError(f"{name} must be greater than 0")
    return value


def _bool_env(name: str, default: bool) -> bool:
    raw_value = os.getenv(name)
    if raw_value is None or raw_value == "":
        return default
    normalized = raw_value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be a boolean")


def _optional_secret_env(name: str) -> Optional[str]:
    raw_value = os.getenv(name)
    if not raw_value:
        return None
    return "".join(raw_value.split()) or None
