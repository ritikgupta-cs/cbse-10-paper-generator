import base64
import hashlib
import http.cookiejar
import json
import os
import shutil
import sys
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_DIR))

from app import AppHandler
from engine.auth import CONFIG_FILE
from engine.cloud_sync import CLOUD_SYNC
from engine.exam_manager import EXAM_DURATION_SECONDS, EXAM_STATE_FILE, ExamManager, SUBMISSIONS_DIR
from engine.paper_generator import HISTORY_FILE, PaperGenerator, SAVED_DIR


def reset_runtime_data() -> None:
    for sub in ("math", "science"):
        folder = SAVED_DIR / sub
        if folder.exists():
            for f in folder.glob("*"):
                f.unlink()
    if SUBMISSIONS_DIR.exists():
        shutil.rmtree(SUBMISSIONS_DIR)
    SUBMISSIONS_DIR.mkdir(parents=True, exist_ok=True)
    for p in (HISTORY_FILE, EXAM_STATE_FILE, CONFIG_FILE):
        if p.exists():
            p.unlink()


class TestCBSEPaperGenerator(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        reset_runtime_data()
        cls.gen = PaperGenerator()
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 8797), AppHandler)
        cls.thread = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.thread.start()
        time.sleep(0.15)
        cls.base = "http://127.0.0.1:8797"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.srv.shutdown()
        reset_runtime_data()
        PaperGenerator()

    def setUp(self) -> None:
        reset_runtime_data()
        PaperGenerator()
        self.cj = http.cookiejar.CookieJar()
        self.admin = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cj))
        self.anon = urllib.request.build_opener()

    def _post(self, opener, path: str, payload: dict) -> dict:
        req = urllib.request.Request(
            self.base + path,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        return json.loads(opener.open(req).read().decode("utf-8"))

    def _get_json(self, opener, path: str) -> dict:
        return json.loads(opener.open(self.base + path).read().decode("utf-8"))

    def _login_admin(self, pin: str = "2026") -> None:
        res = self._post(self.admin, "/api/admin/login", {"pin": pin})
        self.assertTrue(res["ok"])

    def test_01_zero_repeat_math_and_science_papers(self) -> None:
        self._login_admin()
        used_math: set[str] = set()
        for i in range(5):
            res = self._post(self.admin, "/api/generate", {"subject": "math"})
            p = res["paper"]
            self.assertEqual(p["total_questions"], 38)
            self.assertEqual(p["max_marks"], 80)
            self.assertEqual(p["recycled_questions_count"], 0)
            sec_marks = [sum(it["primary"]["marks"] for it in s["items"]) for s in p["sections"]]
            self.assertEqual(sec_marks, [20, 10, 18, 20, 12])
            qids = set(p["question_ids"])
            self.assertEqual(len(qids), 44)
            self.assertFalse(used_math & qids, f"Repeat in math paper {i+1}")
            used_math |= qids
            self.assertTrue(Path(p["files"]["html_path"]).exists())
            self.assertTrue(Path(p["files"]["json_path"]).exists())

        used_sci: set[str] = set()
        for i in range(5):
            res = self._post(self.admin, "/api/generate", {"subject": "science"})
            p = res["paper"]
            self.assertEqual(p["total_questions"], 39)
            self.assertEqual(p["max_marks"], 80)
            self.assertEqual(p["recycled_questions_count"], 0)
            sec_marks = [sum(it["primary"]["marks"] for it in s["items"]) for s in p["sections"]]
            self.assertEqual(sec_marks, [30, 25, 25])
            qids = set(p["question_ids"])
            self.assertEqual(len(qids), 48)
            self.assertFalse(used_sci & qids, f"Repeat in science paper {i+1}")
            used_sci |= qids

    def test_02_teacher_pin_auth_and_student_isolation(self) -> None:
        # Unauthenticated users get login page on /admin and /demo, 401 on APIs
        self.assertIn("Teacher Login", self.anon.open(f"{self.base}/admin").read().decode("utf-8"))
        self.assertIn("Teacher Login", self.anon.open(f"{self.base}/demo").read().decode("utf-8"))
        for ep in ("/api/status", "/api/papers", "/api/admin/sessions", "/api/admin/share-info"):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                self.anon.open(self.base + ep)
            self.assertEqual(ctx.exception.code, 401)

        # Student page + manifest + sw work without login
        self.assertIn("Student Examination Portal", self.anon.open(f"{self.base}/student").read().decode("utf-8"))
        manifest = self._get_json(self.anon, "/manifest.webmanifest")
        self.assertEqual(manifest["start_url"], "/student")

        # Wrong PIN rejected, right PIN unlocks and can change PIN
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post(self.admin, "/api/admin/login", {"pin": "9999"})
        self.assertEqual(ctx.exception.code, 401)

        self._login_admin("2026")
        self._post(self.admin, "/api/admin/set-pin", {"pin": "4321"})
        self._post(self.admin, "/api/admin/logout", {})
        with self.assertRaises(urllib.error.HTTPError):
            self._get_json(self.admin, "/api/status")
        self._login_admin("4321")
        share_info = self._get_json(self.admin, "/api/admin/share-info")
        self.assertTrue(share_info["apk_available"])
        self.assertTrue(share_info["cloudflared_installed"])
        apk_bytes = self.anon.open(f"{self.base}/download/cbse-student-exam.apk").read(4)
        self.assertEqual(apk_bytes[:2], b"PK")

    def test_03_publish_timer_persistence_expiry_and_reset(self) -> None:
        self._login_admin()
        p = self._post(self.admin, "/api/generate", {"subject": "science"})["paper"]
        pid = p["paper_id"]

        # Draft not visible to students
        stu_list = self._get_json(self.anon, "/api/student/papers?student_id=STU-10")
        self.assertEqual(len(stu_list["papers"]), 0)

        # Publish -> visible, NO session yet (timer NOT started before student opens test)
        self._post(self.admin, "/api/admin/publish", {"paper_id": pid, "publish": True})
        stu_list = self._get_json(self.anon, "/api/student/papers?student_id=STU-10")
        self.assertEqual(len(stu_list["papers"]), 1)
        self.assertIsNone(stu_list["papers"][0]["session"])

        # Student opens -> 3h 5m (11100s) starts, no answers or sources leaked
        opened = self._post(self.anon, "/api/student/open", {
            "paper_id": pid, "student_id": "STU-10", "student_name": "Ananya"
        })
        self.assertEqual(opened["session"]["status"], "in_progress")
        self.assertGreaterEqual(opened["session"]["remaining_seconds"], EXAM_DURATION_SECONDS - 5)
        raw_json = json.dumps(opened["paper"])
        for forbidden in ('"answer"', '"solution"', '"source"', '"or_answer"'):
            self.assertNotIn(forbidden, raw_json)

        # Simulate 100 seconds elapsed on server (like window switch / background time)
        state = json.loads(EXAM_STATE_FILE.read_text(encoding="utf-8"))
        key = f"{pid}__STU-10"
        state["sessions"][key]["started_at"] -= 100
        EXAM_STATE_FILE.write_text(json.dumps(state), encoding="utf-8")

        sess_res = self._get_json(self.anon, f"/api/student/session?paper_id={pid}&student_id=STU-10")
        self.assertLessEqual(sess_res["session"]["remaining_seconds"], EXAM_DURATION_SECONDS - 99)

        # Simulate timer expiry -> status becomes expired and PDF submit is blocked
        state = json.loads(EXAM_STATE_FILE.read_text(encoding="utf-8"))
        state["sessions"][key]["started_at"] -= 12000
        EXAM_STATE_FILE.write_text(json.dumps(state), encoding="utf-8")

        sess_exp = self._get_json(self.anon, f"/api/student/session?paper_id={pid}&student_id=STU-10")
        self.assertEqual(sess_exp["session"]["status"], "expired")
        self.assertEqual(sess_exp["session"]["remaining_seconds"], 0)

        pdf_b64 = base64.b64encode(b"%PDF-1.4\n%%EOF\n").decode("ascii")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post(self.anon, "/api/student/submit", {
                "paper_id": pid, "student_id": "STU-10", "student_name": "Ananya",
                "filename": "late.pdf", "file_b64": pdf_b64
            })
        self.assertEqual(ctx.exception.code, 400)

        # Teacher resets timer -> back to ~11100s and in_progress
        reset_res = self._post(self.admin, "/api/admin/reset-timer", {
            "paper_id": pid, "student_id": "STU-10", "allow_resubmit": True
        })
        self.assertEqual(reset_res["updated_sessions"][0]["status"], "in_progress")
        self.assertGreaterEqual(reset_res["updated_sessions"][0]["remaining_seconds"], EXAM_DURATION_SECONDS - 5)

        # Teacher force-ends session -> status becomes ended_by_teacher & blocks submit until reset
        end_res = self._post(self.admin, "/api/admin/end-session", {"paper_id": pid, "student_id": "STU-10"})
        self.assertEqual(end_res["updated_sessions"][0]["status"], "ended_by_teacher")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post(self.anon, "/api/student/submit", {
                "paper_id": pid, "student_id": "STU-10", "student_name": "Ananya",
                "filename": "locked.pdf", "file_b64": pdf_b64
            })
        self.assertEqual(ctx.exception.code, 400)

        # Teacher unpublishes and re-publishes -> old session cleared, student sees Start Test (session is None, timer NOT started)
        self._post(self.admin, "/api/admin/publish", {"paper_id": pid, "publish": False})
        self.assertEqual(len(self._get_json(self.anon, "/api/student/papers?student_id=STU-10")["papers"]), 0)
        self._post(self.admin, "/api/admin/publish", {"paper_id": pid, "publish": True})
        repub_list = self._get_json(self.anon, "/api/student/papers?student_id=STU-10")["papers"]
        self.assertEqual(len(repub_list), 1)
        self.assertIsNone(repub_list[0]["session"])

    def test_04_strikes_and_pdf_submission(self) -> None:
        self._login_admin()
        pid = self._post(self.admin, "/api/generate", {"subject": "math"})["paper"]["paper_id"]
        self._post(self.admin, "/api/admin/publish", {"paper_id": pid, "publish": True})
        self._post(self.anon, "/api/student/open", {
            "paper_id": pid, "student_id": "STU-02", "student_name": "Kabir"
        })

        # Strike 1
        s1 = self._post(self.anon, "/api/student/strike", {
            "paper_id": pid, "student_id": "STU-02", "reason": "Exited Fullscreen"
        })
        self.assertEqual(s1["session"]["strikes"], 1)

        # Rapid duplicate strike within 1.5s debounce should NOT double-count
        s_dup = self._post(self.anon, "/api/student/strike", {
            "paper_id": pid, "student_id": "STU-02", "reason": "Switched Window / Lost Focus"
        })
        self.assertEqual(s_dup["session"]["strikes"], 1)

        # After cooldown -> Strike 2
        time.sleep(1.6)
        s2 = self._post(self.anon, "/api/student/strike", {
            "paper_id": pid, "student_id": "STU-02", "reason": "Pressed Back Button"
        })
        self.assertEqual(s2["session"]["strikes"], 2)

        # Invalid PDF rejected
        with self.assertRaises(urllib.error.HTTPError):
            self._post(self.anon, "/api/student/submit", {
                "paper_id": pid, "student_id": "STU-02", "student_name": "Kabir",
                "filename": "notes.txt", "file_b64": base64.b64encode(b"hello").decode("ascii")
            })

        # Valid PDF accepted -> status submitted + Teacher can view PDF
        sample_pdf = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\n%%EOF\n"
        sub = self._post(self.anon, "/api/student/submit", {
            "paper_id": pid, "student_id": "STU-02", "student_name": "Kabir",
            "filename": "kabir_ans.pdf", "file_b64": base64.b64encode(sample_pdf).decode("ascii")
        })
        self.assertEqual(sub["session"]["status"], "submitted")
        pdf_url = sub["session"]["pdf_url"]

        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.anon.open(self.base + pdf_url)
        self.assertEqual(ctx.exception.code, 401)
        self.assertEqual(self.admin.open(self.base + pdf_url).read(), sample_pdf)

        # Teacher sees 2 strikes + time taken + clears strikes
        sessions = self._get_json(self.admin, "/api/admin/sessions")["sessions"]
        self.assertEqual(sessions[0]["strikes"], 2)
        self.assertIn("time_taken_str", sessions[0])
        self.assertIn("started_at_str", sessions[0])
        self.assertIn("submitted_at", sessions[0])
        cleared = self._post(self.admin, "/api/admin/reset-strikes", {"paper_id": pid, "student_id": "STU-02"})
        self.assertEqual(cleared["updated_sessions"][0]["strikes"], 0)

    def test_05_cloud_sync_persistence_across_disk_wipe(self) -> None:
        store_files: dict[str, bytes] = {}
        store_blobs: dict[str, bytes] = {}
        store_lock = threading.Lock()

        def blob_sha(raw: bytes) -> str:
            return hashlib.sha1(f"blob {len(raw)}\0".encode("utf-8") + raw).hexdigest()

        class MockGitHubHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args) -> None:
                return

            def _send(self, code: int, body: dict) -> None:
                data = json.dumps(body).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:
                path_only = self.path.split("?", 1)[0]
                with store_lock:
                    if "/git/trees/" in path_only:
                        if not store_files:
                            self._send(404, {"message": "Git Repository is empty."})
                            return
                        tree = [
                            {"path": rel, "type": "blob", "sha": blob_sha(raw)}
                            for rel, raw in store_files.items()
                        ]
                        self._send(200, {"tree": tree, "truncated": False})
                        return
                    if "/git/blobs/" in path_only:
                        sha = path_only.rsplit("/", 1)[-1]
                        raw = store_blobs.get(sha)
                        if raw is None:
                            self._send(404, {"message": "Not Found"})
                            return
                        self._send(200, {"sha": sha, "encoding": "base64", "content": base64.b64encode(raw).decode("ascii")})
                        return
                    if "/contents/" in path_only:
                        rel = urllib.parse.unquote(path_only.split("/contents/", 1)[1])
                        raw = store_files.get(rel)
                        if raw is None:
                            self._send(404, {"message": "Not Found"})
                            return
                        self._send(200, {"sha": blob_sha(raw), "path": rel})
                        return
                self._send(404, {"message": "Unknown route"})

            def do_PUT(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                path_only = self.path.split("?", 1)[0]
                rel = urllib.parse.unquote(path_only.split("/contents/", 1)[1])
                raw = base64.b64decode(payload["content"])
                with store_lock:
                    existing = store_files.get(rel)
                    if existing is not None and payload.get("sha") != blob_sha(existing):
                        self._send(409, {"message": "SHA mismatch"})
                        return
                    sha = blob_sha(raw)
                    store_files[rel] = raw
                    store_blobs[sha] = raw
                    self._send(200 if existing is not None else 201, {"content": {"sha": sha, "path": rel}})

        gh_srv = ThreadingHTTPServer(("127.0.0.1", 0), MockGitHubHandler)
        gh_port = gh_srv.server_address[1]
        gh_thread = threading.Thread(target=gh_srv.serve_forever, daemon=True)
        gh_thread.start()

        old_env = {k: os.environ.get(k) for k in (
            "PERSIST_GITHUB_REPO", "PERSIST_GITHUB_TOKEN", "PERSIST_GITHUB_API_BASE", "RENDER"
        )}
        try:
            os.environ["PERSIST_GITHUB_REPO"] = "ritikgupta-cs/cbse-10-exam-data"
            os.environ["PERSIST_GITHUB_TOKEN"] = "mock-pat-token"
            os.environ["PERSIST_GITHUB_API_BASE"] = f"http://127.0.0.1:{gh_port}"
            os.environ["RENDER"] = "true"
            CLOUD_SYNC.reset_cache()

            self._login_admin("2026")
            sync_init = self._post(self.admin, "/api/admin/cloud-sync", {})
            self.assertTrue(sync_init["cloud_sync"]["enabled"])
            self.assertIsNone(sync_init["cloud_sync"]["last_error"])

            # Generate, publish, upload student PDF, and change teacher PIN
            p = self._post(self.admin, "/api/generate", {"subject": "math"})["paper"]
            pid = p["paper_id"]
            self._post(self.admin, "/api/admin/publish", {"paper_id": pid, "publish": True})
            self._post(self.anon, "/api/student/open", {
                "paper_id": pid, "student_id": "STU-99", "student_name": "Riya"
            })
            sample_pdf = b"%PDF-1.4\n%PersistentTestPDF\n%%EOF\n"
            sub = self._post(self.anon, "/api/student/submit", {
                "paper_id": pid,
                "student_id": "STU-99",
                "student_name": "Riya",
                "filename": "riya_sheet.pdf",
                "file_b64": base64.b64encode(sample_pdf).decode("ascii"),
            })
            pdf_url = sub["session"]["pdf_url"]
            self._post(self.admin, "/api/admin/set-pin", {"pin": "5678"})

            # Simulate Render ephemeral disk wipe & container restart
            reset_runtime_data()
            CLOUD_SYNC.reset_cache()
            self.assertEqual(len(self._get_json(self.anon, "/api/student/papers?student_id=STU-99")["papers"]), 0)

            # On Render startup, sync_down restores everything from GitHub private repo
            pull = CLOUD_SYNC.sync_down()
            self.assertIsNone(pull["last_error"])
            self.assertGreaterEqual(pull["downloaded"], 4)

            # Previously logged-in Admin cookie STILL works, paper & student PDF are intact
            papers_after = self._get_json(self.admin, "/api/papers")["papers"]
            self.assertEqual(len(papers_after), 1)
            self.assertEqual(papers_after[0]["paper_id"], pid)
            self.assertTrue(papers_after[0]["is_published"])
            self.assertEqual(self.admin.open(self.base + pdf_url).read(), sample_pdf)
            share_after = self._get_json(self.admin, "/api/admin/share-info")
            self.assertEqual(share_after["teacher_pin"], "5678")
            self.assertEqual(share_after["cloud_sync"]["mode"], "github")
        finally:
            CLOUD_SYNC.reset_cache()
            for k, val in old_env.items():
                if val is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = val
            gh_srv.shutdown()
            gh_srv.server_close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
