import argparse
import json
import mimetypes
import os
import shutil
import threading
import webbrowser
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from engine.auth import AdminAuth, get_lan_ip
from engine.cloud_sync import CLOUD_SYNC
from engine.exam_manager import ExamManager, SUBMISSIONS_DIR, sanitize_paper_for_student
from engine.paper_generator import PaperGenerator, SAVED_DIR
from engine.tunnel import FreeTunnelManager


BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
APK_OUTPUT_PATH = BASE_DIR / "dist" / "cbse-student-exam.apk"
GENERATOR = PaperGenerator()
EXAM_MANAGER = ExamManager()
AUTH = AdminAuth()
TUNNEL = FreeTunnelManager()
SERVER_PORT = 8765


class AppHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return

    def _get_session_token(self) -> str | None:
        raw_cookie = self.headers.get("Cookie", "")
        if not raw_cookie:
            return None
        cookie = SimpleCookie()
        cookie.load(raw_cookie)
        morsel = cookie.get(AUTH.COOKIE_NAME)
        return morsel.value if morsel else None

    def _is_admin(self) -> bool:
        return AUTH.is_valid_token(self._get_session_token())

    def _require_admin_api(self) -> bool:
        if self._is_admin():
            return True
        self._send_json({"error": "Teacher login required."}, HTTPStatus.UNAUTHORIZED)
        return False

    def _send_json(
        self, payload: dict | list, status: int = HTTPStatus.OK, set_cookie: str | None = None
    ) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if set_cookie:
            self.send_header("Set-Cookie", set_cookie)
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, file_path: Path, force_mime: str | None = None) -> None:
        if not file_path.exists() or not file_path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return
        ext = file_path.suffix.lower()
        if force_mime:
            mime = force_mime
        elif ext == ".svg":
            mime = "image/svg+xml"
        elif ext == ".webmanifest":
            mime = "application/manifest+json"
        else:
            mime = mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"

        is_binary = mime.startswith("application/pdf") or mime.startswith("image/") and ext != ".svg"
        content_type = mime if is_binary else f"{mime}; charset=utf-8"
        content = file_path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw) if raw else {}

    def _enriched_admin_papers(self) -> list[dict]:
        papers = GENERATOR.list_saved_papers()
        pub_map = EXAM_MANAGER.get_published_map()
        sessions = EXAM_MANAGER.list_sessions()
        by_paper: dict[str, list[dict]] = {}
        for s in sessions:
            by_paper.setdefault(s["paper_id"], []).append(s)

        for p in papers:
            pub = pub_map.get(p["paper_id"], {})
            p["is_published"] = bool(pub.get("is_published", False))
            p["published_at"] = pub.get("published_at")
            p["sessions"] = by_paper.get(p["paper_id"], [])
        return papers

    def _share_info(self) -> dict:
        lan_ip = get_lan_ip()
        t_st = TUNNEL.status()
        pub_base = t_st.get("public_url")
        cloud = CLOUD_SYNC.get_status()
        return {
            "lan_ip": lan_ip,
            "port": SERVER_PORT,
            "lan_student_url": f"http://{lan_ip}:{SERVER_PORT}/student",
            "local_student_url": f"http://127.0.0.1:{SERVER_PORT}/student",
            "local_admin_url": f"http://127.0.0.1:{SERVER_PORT}/admin",
            "teacher_pin": AUTH.get_pin(),
            "cloudflared_installed": bool(t_st["installed"]),
            "tunnel_running": bool(t_st["running"]),
            "public_base_url": pub_base,
            "remote_student_url": f"{pub_base}/student" if pub_base else None,
            "remote_admin_url": f"{pub_base}/admin" if pub_base else None,
            "remote_apk_url": f"{pub_base}/download/cbse-student-exam.apk" if pub_base else None,
            "tunnel_command": f"cloudflared tunnel --url http://127.0.0.1:{SERVER_PORT}",
            "apk_available": APK_OUTPUT_PATH.exists(),
            "apk_download_url": f"http://{lan_ip}:{SERVER_PORT}/download/cbse-student-exam.apk",
            "is_render": cloud["is_render"],
            "cloud_sync": cloud,
        }

    def _send_apk(self, head_only: bool = False) -> None:
        if not APK_OUTPUT_PATH.exists():
            self.send_error(HTTPStatus.NOT_FOUND, "Student APK not built yet.")
            return
        size = APK_OUTPUT_PATH.stat().st_size
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/vnd.android.package-archive")
        self.send_header("Content-Disposition", 'attachment; filename="cbse-student-exam.apk"')
        self.send_header("Content-Length", str(size))
        self.end_headers()
        if not head_only:
            self.wfile.write(APK_OUTPUT_PATH.read_bytes())

    def do_HEAD(self) -> None:
        path = urlparse(self.path).path
        if path == "/download/cbse-student-exam.apk":
            self._send_apk(head_only=True)
            return
        self.send_response(HTTPStatus.OK)
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        # Teacher/Admin Pages (require Teacher PIN login)
        if path in ("/", "/admin"):
            if not self._is_admin():
                self._send_file(STATIC_DIR / "login.html")
                return
            self._send_file(STATIC_DIR / "index.html")
            return

        if path == "/demo":
            if not self._is_admin():
                self._send_file(STATIC_DIR / "login.html")
                return
            self._send_file(STATIC_DIR / "demo.html")
            return

        # Student Exam Portal + PWA Assets (Open via shared Student Link)
        if path == "/student":
            self._send_file(STATIC_DIR / "student.html")
            return

        if path == "/manifest.webmanifest":
            self._send_file(STATIC_DIR / "manifest.webmanifest", force_mime="application/manifest+json")
            return

        if path == "/sw.js":
            self._send_file(STATIC_DIR / "sw.js", force_mime="application/javascript")
            return

        if path == "/download/cbse-student-exam.apk":
            self._send_apk(head_only=False)
            return

        if path.startswith("/static/"):
            rel = path.removeprefix("/static/")
            target = (STATIC_DIR / rel).resolve()
            if STATIC_DIR.resolve() not in target.parents:
                self.send_error(HTTPStatus.FORBIDDEN)
                return
            self._send_file(target)
            return

        # Protected Teacher File Endpoints
        if path.startswith("/saved/"):
            if not self._is_admin():
                self.send_error(HTTPStatus.UNAUTHORIZED, "Teacher login required")
                return
            rel = path.removeprefix("/saved/")
            target = (SAVED_DIR / rel).resolve()
            if SAVED_DIR.resolve() not in target.parents:
                self.send_error(HTTPStatus.FORBIDDEN)
                return
            self._send_file(target)
            return

        if path.startswith("/submissions/"):
            if not self._is_admin():
                self.send_error(HTTPStatus.UNAUTHORIZED, "Teacher login required")
                return
            rel = path.removeprefix("/submissions/")
            target = (SUBMISSIONS_DIR / rel).resolve()
            if SUBMISSIONS_DIR.resolve() not in target.parents:
                self.send_error(HTTPStatus.FORBIDDEN)
                return
            self._send_file(target, force_mime="application/pdf")
            return

        # Protected Admin APIs
        if path == "/api/status":
            if not self._require_admin_api():
                return
            st = GENERATOR.get_status()
            st["cloud_sync"] = CLOUD_SYNC.get_status()
            self._send_json(st)
            return

        if path == "/api/papers":
            if not self._require_admin_api():
                return
            self._send_json({"papers": self._enriched_admin_papers()})
            return

        if path == "/api/paper":
            if not self._require_admin_api():
                return
            qs = parse_qs(parsed.query)
            paper_id = (qs.get("id") or [""])[0]
            paper = GENERATOR.get_saved_paper(paper_id)
            if not paper:
                self._send_json({"error": "Paper not found"}, HTTPStatus.NOT_FOUND)
                return
            pub = EXAM_MANAGER.get_published_map().get(paper_id, {})
            paper["is_published"] = bool(pub.get("is_published", False))
            paper["published_at"] = pub.get("published_at")
            self._send_json(paper)
            return

        if path == "/api/admin/sessions":
            if not self._require_admin_api():
                return
            qs = parse_qs(parsed.query)
            paper_id = (qs.get("paper_id") or [None])[0]
            self._send_json({"sessions": EXAM_MANAGER.list_sessions(paper_id)})
            return

        if path == "/api/admin/share-info":
            if not self._require_admin_api():
                return
            self._send_json(self._share_info())
            return

        # Student Endpoints (STRICTLY Published Only, No Answers/Book Sources)
        if path == "/api/student/papers":
            qs = parse_qs(parsed.query)
            student_id = (qs.get("student_id") or ["STU-01"])[0]
            pub_map = EXAM_MANAGER.get_published_map()
            published_list = []
            for p in GENERATOR.list_saved_papers():
                pub = pub_map.get(p["paper_id"])
                if not pub or not pub.get("is_published"):
                    continue
                sess = EXAM_MANAGER.get_session_status(p["paper_id"], student_id)
                published_list.append({
                    "paper_id": p["paper_id"],
                    "paper_number": p["paper_number"],
                    "subject": p["subject"],
                    "subject_name": p["subject_name"],
                    "subject_code": p["subject_code"],
                    "max_marks": p["max_marks"],
                    "total_questions": p["total_questions"],
                    "time_allowed": "3 Hours 5 Minutes",
                    "published_at": pub.get("published_at"),
                    "session": sess,
                })
            self._send_json({"papers": published_list})
            return

        if path == "/api/student/session":
            qs = parse_qs(parsed.query)
            paper_id = (qs.get("paper_id") or [""])[0]
            student_id = (qs.get("student_id") or ["STU-01"])[0]
            is_pub = EXAM_MANAGER.is_published(paper_id)
            sess = EXAM_MANAGER.get_session_status(paper_id, student_id)
            if not is_pub or not sess:
                self._send_json({
                    "session": None,
                    "is_published": is_pub,
                })
                return
            self._send_json({
                "session": sess,
                "is_published": True,
            })
            return

        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            body = self._read_json_body()
        except Exception:
            self._send_json({"error": "Invalid JSON body"}, HTTPStatus.BAD_REQUEST)
            return

        # Auth Endpoints
        if path == "/api/admin/login":
            pin = body.get("pin", "")
            token = AUTH.verify_and_create_token(pin)
            if not token:
                self._send_json({"error": "Incorrect Teacher PIN."}, HTTPStatus.UNAUTHORIZED)
                return
            cookie_hdr = f"{AUTH.COOKIE_NAME}={token}; Path=/; HttpOnly; SameSite=Lax"
            self._send_json({"ok": True}, set_cookie=cookie_hdr)
            return

        if path == "/api/admin/logout":
            AUTH.revoke_token(self._get_session_token())
            cookie_hdr = f"{AUTH.COOKIE_NAME}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax"
            self._send_json({"ok": True}, set_cookie=cookie_hdr)
            return

        # Protected Admin Actions
        if path == "/api/admin/set-pin":
            if not self._require_admin_api():
                return
            try:
                new_pin = AUTH.set_pin(body.get("pin", ""))
            except ValueError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            self._send_json({"ok": True, "teacher_pin": new_pin, "share_info": self._share_info()})
            return

        if path == "/api/admin/tunnel/start":
            if not self._require_admin_api():
                return
            st = TUNNEL.start(port=SERVER_PORT)
            self._send_json({"tunnel": st, "share_info": self._share_info()})
            return

        if path == "/api/admin/tunnel/stop":
            if not self._require_admin_api():
                return
            st = TUNNEL.stop()
            self._send_json({"tunnel": st, "share_info": self._share_info()})
            return

        if path == "/api/admin/cloud-sync":
            if not self._require_admin_api():
                return
            sync_res = CLOUD_SYNC.sync_down()
            st = GENERATOR.get_status()
            st["cloud_sync"] = sync_res
            self._send_json({
                "cloud_sync": sync_res,
                "status": st,
                "papers": self._enriched_admin_papers(),
                "sessions": EXAM_MANAGER.list_sessions(),
                "share_info": self._share_info(),
            })
            return

        if path == "/api/generate":
            if not self._require_admin_api():
                return
            subject = body.get("subject", "").strip().lower()
            if subject not in ("math", "science"):
                self._send_json({"error": "Invalid subject. Use 'math' or 'science'."}, HTTPStatus.BAD_REQUEST)
                return
            paper = GENERATOR.generate_paper(subject)
            paper["is_published"] = False
            self._send_json({"paper": paper, "status": GENERATOR.get_status()})
            return

        if path == "/api/admin/publish":
            if not self._require_admin_api():
                return
            paper_id = body.get("paper_id", "").strip()
            publish = bool(body.get("publish", True))
            if not GENERATOR.get_saved_paper(paper_id):
                self._send_json({"error": "Paper not found"}, HTTPStatus.NOT_FOUND)
                return
            pub = EXAM_MANAGER.set_publish(paper_id, publish)
            self._send_json({"publish": pub, "papers": self._enriched_admin_papers()})
            return

        if path == "/api/admin/reset-timer":
            if not self._require_admin_api():
                return
            paper_id = body.get("paper_id", "").strip()
            student_id = body.get("student_id")
            allow_resubmit = bool(body.get("allow_resubmit", True))
            updated = EXAM_MANAGER.reset_timer(paper_id, student_id=student_id, allow_resubmit=allow_resubmit)
            self._send_json({
                "updated_sessions": updated,
                "sessions": EXAM_MANAGER.list_sessions(),
                "papers": self._enriched_admin_papers(),
            })
            return

        if path == "/api/admin/reset-strikes":
            if not self._require_admin_api():
                return
            paper_id = body.get("paper_id", "").strip()
            student_id = body.get("student_id")
            updated = EXAM_MANAGER.reset_strikes(paper_id, student_id=student_id)
            self._send_json({
                "updated_sessions": updated,
                "sessions": EXAM_MANAGER.list_sessions(),
                "papers": self._enriched_admin_papers(),
            })
            return

        if path == "/api/admin/end-session":
            if not self._require_admin_api():
                return
            paper_id = body.get("paper_id", "").strip()
            student_id = body.get("student_id")
            updated = EXAM_MANAGER.force_end_session(paper_id, student_id=student_id)
            self._send_json({
                "updated_sessions": updated,
                "sessions": EXAM_MANAGER.list_sessions(),
                "papers": self._enriched_admin_papers(),
            })
            return

        if path == "/api/reset-history":
            if not self._require_admin_api():
                return
            subject = body.get("subject")
            status = GENERATOR.reset_history(subject)
            self._send_json({"status": status})
            return

        if path == "/api/open-folder":
            if not self._require_admin_api():
                return
            subject = body.get("subject")
            target = SAVED_DIR / subject if subject in ("math", "science") else SAVED_DIR
            target.mkdir(parents=True, exist_ok=True)
            try:
                if os.name == "nt":
                    os.startfile(str(target))
                self._send_json({"opened": str(target)})
            except Exception as exc:
                self._send_json({"error": str(exc), "path": str(target)}, HTTPStatus.INTERNAL_SERVER_ERROR)
            return

        # Student Actions
        if path == "/api/student/open":
            paper_id = body.get("paper_id", "").strip()
            student_id = body.get("student_id", "STU-01")
            student_name = body.get("student_name", "Candidate")
            paper = GENERATOR.get_saved_paper(paper_id)
            if not paper:
                self._send_json({"error": "Paper not found"}, HTTPStatus.NOT_FOUND)
                return
            try:
                sess = EXAM_MANAGER.start_or_get_session(paper_id, student_id, student_name)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.FORBIDDEN)
                return
            self._send_json({
                "paper": sanitize_paper_for_student(paper),
                "session": sess,
            })
            return

        if path == "/api/student/submit":
            paper_id = body.get("paper_id", "").strip()
            student_id = body.get("student_id", "STU-01")
            student_name = body.get("student_name", "Candidate")
            filename = body.get("filename", "")
            file_b64 = body.get("file_b64", "")
            try:
                sess = EXAM_MANAGER.submit_answer_pdf(
                    paper_id=paper_id,
                    student_id=student_id,
                    student_name=student_name,
                    filename=filename,
                    file_b64=file_b64,
                )
            except ValueError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            self._send_json({"session": sess})
            return

        if path == "/api/student/strike":
            paper_id = body.get("paper_id", "").strip()
            student_id = body.get("student_id", "STU-01")
            reason = body.get("reason", "Exited fullscreen or switched window")
            try:
                sess = EXAM_MANAGER.record_strike(
                    paper_id=paper_id,
                    student_id=student_id,
                    reason=reason,
                )
            except ValueError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            self._send_json({"session": sess})
            return

        self.send_error(HTTPStatus.NOT_FOUND)


def main() -> None:
    global SERVER_PORT
    parser = argparse.ArgumentParser(description="CBSE Class 10 Question Paper Generator")
    parser.add_argument("--host", default=os.environ.get("HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8765")))
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--remote", action="store_true")
    args = parser.parse_args()
    SERVER_PORT = args.port

    if CLOUD_SYNC.is_enabled():
        sync_res = CLOUD_SYNC.sync_down()
        if sync_res.get("last_error"):
            print(f"WARNING: Cloud sync pull failed: {sync_res['last_error']}")
        else:
            print(
                f"Cloud Persistence Active: {sync_res['repo']} ({sync_res['branch']}) | "
                f"pulled={sync_res.get('downloaded', 0)}, seeded={sync_res.get('seeded', 0)}"
            )
    elif CLOUD_SYNC.is_render_env():
        print(
            "WARNING: Running on Render without PERSIST_GITHUB_REPO / PERSIST_GITHUB_TOKEN. "
            "Free-tier disk resets on sleep/restart!"
        )

    browser_url = f"http://127.0.0.1:{args.port}/admin"
    lan_ip = get_lan_ip()
    ThreadingHTTPServer.allow_reuse_address = False
    try:
        server = ThreadingHTTPServer((args.host, args.port), AppHandler)
    except OSError:
        print(f"CBSE Class 10 Paper Generator is already running at {browser_url}. Opening browser...")
        if not args.no_browser:
            webbrowser.open(browser_url)
        return

    print(f"CBSE Class 10 Paper Generator running on {args.host}:{args.port}")
    print(f"Teacher Admin (Your PC):    http://127.0.0.1:{args.port}/admin  (Default PIN: {AUTH.get_pin()})")
    print(f"Student Link (Same Wi-Fi):  http://{lan_ip}:{args.port}/student")
    print(f"Saved papers directory:     {SAVED_DIR}")

    if args.remote:
        def _start_tunnel() -> None:
            st = TUNNEL.start(port=args.port)
            if st.get("public_url"):
                print(f"Remote Student Link (Internet): {st['public_url']}/student")
                print(f"Remote Teacher Admin (Internet): {st['public_url']}/admin")
        threading.Thread(target=_start_tunnel, daemon=True).start()

    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(browser_url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
        server.shutdown()


if __name__ == "__main__":
    main()
