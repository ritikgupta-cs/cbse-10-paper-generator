import json
import secrets
import socket
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
CONFIG_FILE = DATA_DIR / "config.json"
DEFAULT_PIN = "2026"


def _load_config() -> dict[str, Any]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not CONFIG_FILE.exists():
        cfg = {"teacher_pin": DEFAULT_PIN}
        CONFIG_FILE.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        return cfg
    try:
        return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"teacher_pin": DEFAULT_PIN}


def _save_config(cfg: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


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
        self._tokens: set[str] = set()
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

    def verify_and_create_token(self, pin: str) -> str | None:
        if secrets.compare_digest(str(pin or "").strip(), self.get_pin()):
            token = secrets.token_urlsafe(32)
            self._tokens.add(token)
            return token
        return None

    def is_valid_token(self, token: str | None) -> bool:
        return bool(token and token in self._tokens)

    def revoke_token(self, token: str | None) -> None:
        if token:
            self._tokens.discard(token)
