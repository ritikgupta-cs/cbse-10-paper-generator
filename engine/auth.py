import hashlib
import hmac
import json
import secrets
import socket
import time
from pathlib import Path
from typing import Any

from engine.cloud_sync import CLOUD_SYNC


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
CONFIG_FILE = DATA_DIR / "config.json"
DEFAULT_PIN = "2026"
SESSION_TTL_SECONDS = 14 * 86400


def _load_config() -> dict[str, Any]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not CONFIG_FILE.exists():
        cfg = {"teacher_pin": DEFAULT_PIN, "session_secret": secrets.token_hex(32)}
        _save_config(cfg)
        return cfg
    try:
        cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        if not cfg.get("session_secret"):
            cfg["session_secret"] = secrets.token_hex(32)
            _save_config(cfg)
        return cfg
    except Exception:
        return {"teacher_pin": DEFAULT_PIN, "session_secret": secrets.token_hex(32)}


def _save_config(cfg: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    CLOUD_SYNC.sync_file(CONFIG_FILE)


def get_lan_ip() -> str:
    """Best-effort detection of the host machine's active LAN/Wi-Fi IPv4 address."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except Exception:
        pass
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip:
            return ip
    except Exception:
        pass
    return "127.0.0.1"


class AdminAuth:
    """PIN-based session authentication protecting Teacher/Admin routes from student access."""

    COOKIE_NAME = "cbse_admin_session"

    def __init__(self) -> None:
        self._revoked: set[str] = set()
        _load_config()

    def get_pin(self) -> str:
        return str(_load_config().get("teacher_pin") or DEFAULT_PIN)

    def set_pin(self, new_pin: str) -> str:
        clean = str(new_pin or "").strip()
        if len(clean) < 4 or len(clean) > 20:
            raise ValueError("Teacher PIN must be between 4 and 20 characters.")
        cfg = _load_config()
        cfg["teacher_pin"] = clean
        _save_config(cfg)
        return clean

    @staticmethod
    def _sign_payload(secret: str, payload: str) -> str:
        return hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()

    def verify_and_create_token(self, pin: str) -> str | None:
        if secrets.compare_digest(str(pin or "").strip(), self.get_pin()):
            secret = str(_load_config().get("session_secret") or "")
            exp = str(int(time.time()) + SESSION_TTL_SECONDS)
            nonce = secrets.token_hex(8)
            payload = f"{exp}.{nonce}"
            sig = self._sign_payload(secret, payload)
            token = f"{payload}.{sig}"
            self._revoked.discard(token)
            return token
        return None

    def is_valid_token(self, token: str | None) -> bool:
        if not token or token in self._revoked:
            return False
        parts = token.split(".")
        if len(parts) != 3:
            return False
        exp_str, nonce, sig = parts
        try:
            if int(exp_str) <= int(time.time()):
                return False
        except ValueError:
            return False
        secret = str(_load_config().get("session_secret") or "")
        if not secret:
            return False
        expected = self._sign_payload(secret, f"{exp_str}.{nonce}")
        return secrets.compare_digest(sig, expected)

    def revoke_token(self, token: str | None) -> None:
        if token:
            self._revoked.add(token)
