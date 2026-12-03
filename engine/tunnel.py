import re
import shutil
import subprocess
import threading
import time
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
LOCAL_CLOUDFLARED = BASE_DIR / "bin" / "cloudflared.exe"
TUNNEL_URL_RE = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")


class FreeTunnelManager:
    """Manages a 100% free Cloudflare Quick Tunnel (no account/paid plan needed)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._public_url: str | None = None
        self._error: str | None = None

    def find_binary(self) -> str | None:
        if LOCAL_CLOUDFLARED.exists():
            return str(LOCAL_CLOUDFLARED)
        found = shutil.which("cloudflared")
        return found

    def status(self) -> dict[str, object]:
        with self._lock:
            running = bool(self._proc and self._proc.poll() is None)
            if not running and self._proc is not None:
                self._public_url = None
            return {
                "installed": bool(self.find_binary()),
                "running": running,
                "public_url": self._public_url,
                "error": self._error,
            }

    def start(self, port: int = 8765, wait_seconds: float = 12.0) -> dict[str, object]:
        with self._lock:
            if self._proc and self._proc.poll() is None and self._public_url:
                return self._unlocked_status()

            binary = self.find_binary()
            if not binary:
                self._error = "cloudflared binary not found."
                return self._unlocked_status()

            self._stop_unlocked()
            self._error = None
            self._public_url = None

            self._proc = subprocess.Popen(
                [binary, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )

            reader = threading.Thread(target=self._read_output, args=(self._proc,), daemon=True)
            reader.start()

        deadline = time.time() + wait_seconds
        while time.time() < deadline:
            st = self.status()
            if st["public_url"] or not st["running"]:
                return st
            time.sleep(0.3)
        return self.status()

    def stop(self) -> dict[str, object]:
        with self._lock:
            self._stop_unlocked()
            return self._unlocked_status()

    def _stop_unlocked(self) -> None:
        if self._proc and self._proc.poll() is None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=3)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
        self._proc = None
        self._public_url = None

    def _unlocked_status(self) -> dict[str, object]:
        running = bool(self._proc and self._proc.poll() is None)
        return {
            "installed": bool(self.find_binary()),
            "running": running,
            "public_url": self._public_url,
            "error": self._error,
        }

    def _read_output(self, proc: subprocess.Popen[str]) -> None:
        if not proc.stdout:
            return
        for line in proc.stdout:
            m = TUNNEL_URL_RE.search(line)
            if m:
                with self._lock:
                    self._public_url = m.group(0)
            elif "429" in line or "failed" in line.lower() or "error" in line.lower():
                with self._lock:
                    self._error = line.strip()[:180]
