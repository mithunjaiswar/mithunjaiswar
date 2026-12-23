"""Runtime configuration. Everything comes from environment variables; no secret has a default."""
import os
import secrets
import time
from pathlib import Path
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
if hasattr(time, "tzset"):                # date.today() must mean the Indian date even on a UTC server
    os.environ["TZ"] = "Asia/Kolkata"
    time.tzset()
ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.getenv("TM_DATA_DIR", ROOT / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DATABASE_URL = os.getenv("TM_DATABASE_URL", f"sqlite:///{DATA_DIR / 'trademind.db'}")
CACHE_DIR = Path(os.getenv("TM_CACHE_DIR", "")) if os.getenv("TM_CACHE_DIR") else None
HISTORY_DAYS = int(os.getenv("TM_HISTORY_DAYS", "1095"))
COOKIE_SECURE = os.getenv("TM_COOKIE_SECURE", "0") == "1"
IDLE_MINUTES = int(os.getenv("TM_IDLE_MINUTES", "60"))
SCHEDULER = os.getenv("TM_SCHEDULER", "1") == "1"
PUBLIC_URL = os.getenv("TM_PUBLIC_URL", "http://localhost:8000").rstrip("/")
ALLOWED_HOSTS = [h.strip() for h in os.getenv("TM_ALLOWED_HOSTS", "*").split(",") if h.strip()]
CLAUDE_MODEL = os.getenv("TM_CLAUDE_MODEL", "claude-opus-5-6")
FRONTEND_DIST = Path(os.getenv("TM_FRONTEND_DIST", ROOT / "frontend" / "dist"))


def _file_secret(name: str, make) -> str:
    """Create-once secret file (0600), used when the matching env var is not set."""
    path = DATA_DIR / name
    if not path.exists():
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(make())
    return path.read_text().strip()


def secret_key() -> str:
    from cryptography.fernet import Fernet
    return os.getenv("TM_SECRET_KEY") or _file_secret("secret.key", lambda: Fernet.generate_key().decode())


def setup_code() -> str:
    return os.getenv("TM_SETUP_CODE") or _file_secret("setup.code", lambda: secrets.token_hex(4).upper())
