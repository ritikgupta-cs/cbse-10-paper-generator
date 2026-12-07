import base64
import hashlib
import json
import os
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parent.parent
ALLOWED_DATA_FILES = frozenset({
    "data/config.json",
    "data/exam_state.json",
    "data/history.json",
})
ALLOWED_PREFIXES = ("saved_papers/", "submissions/")


def _git_blob_sha(raw: bytes) -> str:
    header = f"blob {len(raw)}\0".encode("utf-8")
    return hashlib.sha1(header + raw).hexdigest()


def _normalize_repo(raw_repo: str) -> str:
    val = (raw_repo or "").strip()
    if not val:
        return ""
    val = re.sub(r"^https?://github\.com/", "", val, flags=re.IGNORECASE)
    val = val.removesuffix(".git").strip("/")
    return val


def is_syncable_rel_path(rel_path: str) -> bool:
    norm = rel_path.replace("\\", "/").lstrip("/")
    return norm in ALLOWED_DATA_FILES or any(norm.startswith(p) for p in ALLOWED_PREFIXES)


class GitHubCloudSync:
    """
    Persists runtime data (papers, exam state, teacher config/PIN, and student PDFs)
    to a private GitHub repository using Python stdlib HTTP so free ephemeral hosts
    like Render never lose uploaded tests or records across restarts/sleeps.
    """

    def __init__(self, base_dir: Path | None = None, api_base: str | None = None) -> None:
        self.base_dir = (base_dir or BASE_DIR).resolve()
        self.api_base_override = api_base
        self._lock = threading.RLock()
        self._remote_shas: dict[str, str] = {}
        self._last_sync_at: str | None = None
        self._last_error: str | None = None

    def _config(self) -> tuple[str, str, str, str]:
        repo = _normalize_repo(
            os.environ.get("PERSIST_GITHUB_REPO") or os.environ.get("GITHUB_STORAGE_REPO") or ""
        )
        token = (
            os.environ.get("PERSIST_GITHUB_TOKEN") or os.environ.get("GITHUB_STORAGE_TOKEN") or ""
        ).strip()
        branch = (
            os.environ.get("PERSIST_GITHUB_BRANCH") or os.environ.get("GITHUB_STORAGE_BRANCH") or "main"
        ).strip() or "main"
        api_base = (
            self.api_base_override or os.environ.get("PERSIST_GITHUB_API_BASE") or "https://api.github.com"
        ).rstrip("/")
        return repo, token, branch, api_base

    def is_enabled(self) -> bool:
        repo, token, _, _ = self._config()
        return bool(repo and token)

    def is_render_env(self) -> bool:
        return os.environ.get("RENDER", "").lower() == "true" or bool(os.environ.get("RENDER_SERVICE_ID"))

    def reset_cache(self) -> None:
        with self._lock:
            self._remote_shas.clear()
            self._last_sync_at = None
            self._last_error = None

    def _rel_path(self, file_path: Path) -> str | None:
        try:
            rel = file_path.resolve().relative_to(self.base_dir).as_posix()
        except ValueError:
            return None
        return rel if is_syncable_rel_path(rel) else None

    def _request_json(
        self, method: str, url: str, token: str, payload: dict[str, Any] | None = None, timeout: int = 30
    ) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "cbse-10-paper-generator-sync",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        data: bytes | None = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}

    def _encode_repo_path(self, rel_path: str) -> str:
        return "/".join(urllib.parse.quote(part, safe="") for part in rel_path.split("/"))

    def _fetch_remote_sha(self, repo: str, token: str, branch: str, api_base: str, rel_path: str) -> str | None:
        enc_path = self._encode_repo_path(rel_path)
        url = f"{api_base}/repos/{repo}/contents/{enc_path}?ref={urllib.parse.quote(branch, safe='')}"
        try:
            res = self._request_json("GET", url, token, timeout=20)
            sha = res.get("sha")
            if sha:
                self._remote_shas[rel_path] = sha
            return sha
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                self._remote_shas.pop(rel_path, None)
                return None
            raise

    def _download_blob_bytes(self, repo: str, token: str, api_base: str, sha: str) -> bytes:
        url = f"{api_base}/repos/{repo}/git/blobs/{sha}"
        res = self._request_json("GET", url, token, timeout=60)
        encoding = res.get("encoding", "base64")
        content = res.get("content", "")
        if encoding == "base64":
            return base64.b64decode(content)
        return content.encode("utf-8")

    @staticmethod
    def _atomic_write_bytes(target: Path, raw: bytes) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f".{target.name}.tmp")
        tmp.write_bytes(raw)
        tmp.replace(target)

    def _iter_local_runtime_files(self) -> list[Path]:
        files: list[Path] = []
        for rel in sorted(ALLOWED_DATA_FILES):
            p = self.base_dir / rel
            if p.is_file():
                files.append(p)
        for prefix in ("saved_papers", "submissions"):
            root = self.base_dir / prefix
            if root.exists():
                for p in sorted(root.rglob("*")):
                    if p.is_file() and not p.name.startswith("."):
                        files.append(p)
        return files

    def sync_down(self) -> dict[str, Any]:
        """Pulls all runtime data & student PDFs from GitHub into local disk on startup."""
        with self._lock:
            if not self.is_enabled():
                return self.get_status()

            repo, token, branch, api_base = self._config()
            tree_url = f"{api_base}/repos/{repo}/git/trees/{urllib.parse.quote(branch, safe='')}?recursive=1"
            downloaded = 0
            seeded = 0

            try:
                tree_data: dict[str, Any] | None = None
                try:
                    tree_data = self._request_json("GET", tree_url, token, timeout=30)
                except urllib.error.HTTPError as exc:
                    if exc.code in (404, 409):
                        tree_data = {"tree": []}
                    else:
                        raise

                remote_items: dict[str, str] = {}
                for entry in tree_data.get("tree", []):
                    if entry.get("type") != "blob":
                        continue
                    rel = entry.get("path", "")
                    if is_syncable_rel_path(rel) and entry.get("sha"):
                        remote_items[rel] = entry["sha"]

                self._remote_shas.update(remote_items)

                for rel, remote_sha in remote_items.items():
                    local_path = self.base_dir / rel
                    if local_path.is_file():
                        local_sha = _git_blob_sha(local_path.read_bytes())
                        if local_sha == remote_sha:
                            continue
                    raw = self._download_blob_bytes(repo, token, api_base, remote_sha)
                    self._atomic_write_bytes(local_path, raw)
                    downloaded += 1

                # Seed any local files that do not yet exist in the remote store
                for local_path in self._iter_local_runtime_files():
                    rel = self._rel_path(local_path)
                    if rel and rel not in remote_items:
                        if self.sync_file(local_path):
                            seeded += 1

                self._last_sync_at = datetime.now().strftime("%d %b %Y, %I:%M:%S %p")
                self._last_error = None
            except Exception as exc:
                self._last_error = str(exc)

            status = self.get_status()
            status["downloaded"] = downloaded
            status["seeded"] = seeded
            return status

    def sync_file(self, file_path: Path) -> bool:
        """Uploads a local runtime file to GitHub if cloud persistence is configured."""
        with self._lock:
            if not self.is_enabled():
                return False

            rel = self._rel_path(file_path)
            if not rel or not file_path.is_file():
                return False

            repo, token, branch, api_base = self._config()
            raw = file_path.read_bytes()
            local_sha = _git_blob_sha(raw)
            if self._remote_shas.get(rel) == local_sha:
                return True

            enc_path = self._encode_repo_path(rel)
            url = f"{api_base}/repos/{repo}/contents/{enc_path}"
            b64_content = base64.b64encode(raw).decode("ascii")

            for attempt in range(2):
                known_sha = self._remote_shas.get(rel)
                if known_sha is None and attempt > 0:
                    known_sha = self._fetch_remote_sha(repo, token, branch, api_base, rel)
                elif attempt == 0 and known_sha is None:
                    # Probe once on cold cache so existing remote files get their SHA cleanly
                    known_sha = self._fetch_remote_sha(repo, token, branch, api_base, rel)

                payload: dict[str, Any] = {
                    "message": f"Persist {rel}",
                    "content": b64_content,
                    "branch": branch,
                }
                if known_sha:
                    payload["sha"] = known_sha

                try:
                    res = self._request_json("PUT", url, token, payload=payload, timeout=60)
                    new_sha = res.get("content", {}).get("sha") or local_sha
                    self._remote_shas[rel] = new_sha
                    self._last_sync_at = datetime.now().strftime("%d %b %Y, %I:%M:%S %p")
                    self._last_error = None
                    return True
                except urllib.error.HTTPError as exc:
                    if exc.code in (409, 422) and attempt == 0:
                        self._remote_shas.pop(rel, None)
                        self._fetch_remote_sha(repo, token, branch, api_base, rel)
                        continue
                    err_body = ""
                    try:
                        err_body = exc.read().decode("utf-8", errors="ignore")
                    except Exception:
                        pass
                    self._last_error = f"HTTP {exc.code}: {err_body or exc.reason}"
                    return False
                except Exception as exc:
                    self._last_error = str(exc)
                    return False
            return False

    def sync_files(self, paths: list[Path]) -> bool:
        all_ok = True
        for p in paths:
            if not self.sync_file(p):
                all_ok = False
        return all_ok

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            repo, _, branch, _ = self._config()
            enabled = self.is_enabled()
            is_render = self.is_render_env()
            return {
                "enabled": enabled,
                "is_render": is_render,
                "mode": "github" if enabled else ("ephemeral_render" if is_render else "local"),
                "repo": repo if enabled else None,
                "branch": branch if enabled else None,
                "synced_files_count": len(self._remote_shas),
                "last_sync_at": self._last_sync_at,
                "last_error": self._last_error,
            }


CLOUD_SYNC = GitHubCloudSync()
