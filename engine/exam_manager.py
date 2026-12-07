import base64
import json
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from engine.cloud_sync import CLOUD_SYNC


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
SUBMISSIONS_DIR = BASE_DIR / "submissions"
EXAM_STATE_FILE = DATA_DIR / "exam_state.json"

EXAM_DURATION_SECONDS = 3 * 3600 + 5 * 60  # 3 hours 5 minutes = 11100 seconds
MAX_PDF_BYTES = 25 * 1024 * 1024  # 25 MB


def _load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _save_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def _sanitize_student_question(q: dict[str, Any]) -> dict[str, Any]:
    """Removes all answers, solutions, and reference book/chapter hints for Student UI."""
    cleaned: dict[str, Any] = {
        "id": q["id"],
        "type": q["type"],
        "marks": q["marks"],
    }
    if q["type"] == "mcq":
        cleaned["question"] = q["question"]
        cleaned["options"] = list(q["options"])
    elif q["type"] == "ar":
        cleaned["assertion"] = q["assertion"]
        cleaned["reason"] = q["reason"]
    elif q["type"] == "case":
        cleaned["passage"] = q["passage"]
        cleaned["subquestions"] = [
            {
                "label": sq["label"],
                "marks": sq["marks"],
                "text": sq["text"],
                **({"or_text": sq["or_text"]} if sq.get("or_text") else {}),
            }
            for sq in q["subquestions"]
        ]
    else:
        cleaned["question"] = q["question"]
    return cleaned


def sanitize_paper_for_student(paper: dict[str, Any]) -> dict[str, Any]:
    """Returns a strict student-safe view of a question paper (no answers, no book tags)."""
    sections = []
    for sec in paper["sections"]:
        items = []
        for item in sec["items"]:
            items.append({
                "qno": item["qno"],
                "primary": _sanitize_student_question(item["primary"]),
                "or_choice": _sanitize_student_question(item["or_choice"]) if item.get("or_choice") else None,
            })
        sections.append({
            "title": sec["title"],
            "subtitle": sec["subtitle"],
            "items": items,
        })

    return {
        "paper_id": paper["paper_id"],
        "paper_number": paper["paper_number"],
        "subject": paper["subject"],
        "subject_name": paper["subject_name"],
        "subject_code": paper["subject_code"],
        "class": paper["class"],
        "max_marks": paper["max_marks"],
        "time_allowed": "3 Hours 5 Minutes",
        "total_questions": paper["total_questions"],
        "general_instructions": paper["general_instructions"],
        "sections": sections,
    }


class ExamManager:
    """Manages teacher publishing, 3h 5m student exam timers, timer resets, and PDF answer uploads."""

    def __init__(self) -> None:
        SUBMISSIONS_DIR.mkdir(parents=True, exist_ok=True)
        self._ensure_state()

    def _ensure_state(self) -> dict[str, Any]:
        if not EXAM_STATE_FILE.exists():
            state = {"published": {}, "sessions": {}}
            _save_json(EXAM_STATE_FILE, state)
            return state
        return _load_json(EXAM_STATE_FILE)

    def _load_state(self) -> dict[str, Any]:
        return self._ensure_state()

    def _save_state(self, state: dict[str, Any]) -> None:
        _save_json(EXAM_STATE_FILE, state)
        CLOUD_SYNC.sync_file(EXAM_STATE_FILE)

    def is_published(self, paper_id: str) -> bool:
        state = self._load_state()
        entry = state["published"].get(paper_id)
        return bool(entry and entry.get("is_published"))

    def get_published_map(self) -> dict[str, dict[str, Any]]:
        return self._load_state()["published"]

    def set_publish(self, paper_id: str, publish: bool) -> dict[str, Any]:
        state = self._load_state()
        now_str = datetime.now().strftime("%d %b %Y, %I:%M %p")
        was_published = bool(state["published"].get(paper_id, {}).get("is_published", False))
        if publish:
            if not was_published:
                # Fresh publish / re-publish starts clean: students see "Start Test" and timer stays stopped until opened
                state["sessions"] = {
                    k: v for k, v in state["sessions"].items() if v.get("paper_id") != paper_id
                }
            state["published"][paper_id] = {
                "paper_id": paper_id,
                "is_published": True,
                "published_at": now_str,
            }
        else:
            if paper_id in state["published"]:
                state["published"][paper_id]["is_published"] = False
                state["published"][paper_id]["unpublished_at"] = now_str
            # Clear active/old sessions for this paper so re-publishing later is a fresh attempt
            state["sessions"] = {
                k: v for k, v in state["sessions"].items() if v.get("paper_id") != paper_id
            }
        self._save_state(state)
        return state["published"].get(paper_id, {"paper_id": paper_id, "is_published": False})

    def _session_key(self, paper_id: str, student_id: str) -> str:
        clean_sid = re.sub(r"[^A-Za-z0-9_-]", "_", student_id.strip() or "STU-01")
        return f"{paper_id}__{clean_sid}"

    @staticmethod
    def _format_duration(seconds: int) -> str:
        s = max(0, int(seconds))
        h = s // 3600
        m = (s % 3600) // 60
        sec = s % 60
        return f"{h:02d}h {m:02d}m {sec:02d}s"

    def _compute_session_view(self, sess: dict[str, Any]) -> dict[str, Any]:
        now = time.time()
        duration = int(sess.get("duration_seconds", EXAM_DURATION_SECONDS))
        status = sess.get("status", "in_progress")

        if status in ("submitted", "ended_by_teacher"):
            remaining = int(sess.get("remaining_at_submit", 0))
            time_taken = int(sess.get("time_taken_seconds", max(0, duration - remaining)))
        else:
            started_at = sess.get("started_at")
            if started_at is None:
                remaining = duration
                time_taken = 0
            else:
                elapsed = max(0.0, now - float(started_at))
                remaining = max(0, int(round(duration - elapsed)))
                time_taken = min(duration, max(0, int(round(elapsed))))
                if remaining == 0 and status == "in_progress":
                    status = "expired"

        return {
            **sess,
            "status": status,
            "remaining_seconds": remaining,
            "duration_seconds": duration,
            "time_taken_seconds": time_taken,
            "time_taken_str": self._format_duration(time_taken),
            "strikes": int(sess.get("strikes", 0)),
            "strike_logs": list(sess.get("strike_logs", [])),
        }

    def start_or_get_session(
        self, paper_id: str, student_id: str = "STU-01", student_name: str = "Candidate"
    ) -> dict[str, Any]:
        state = self._load_state()
        pub = state["published"].get(paper_id)
        if not pub or not pub.get("is_published"):
            raise ValueError("This paper is not published by the teacher yet.")

        clean_sid = re.sub(r"[^A-Za-z0-9_-]", "_", student_id.strip() or "STU-01")
        key = self._session_key(paper_id, clean_sid)
        sess = state["sessions"].get(key)

        if not sess:
            now = time.time()
            sess = {
                "session_key": key,
                "paper_id": paper_id,
                "student_id": clean_sid,
                "student_name": (student_name or "Candidate").strip()[:60],
                "started_at": now,
                "started_at_str": datetime.now().strftime("%d %b %Y, %I:%M:%S %p"),
                "duration_seconds": EXAM_DURATION_SECONDS,
                "status": "in_progress",
                "submitted_at": None,
                "pdf_filename": None,
                "pdf_url": None,
                "reset_count": 0,
                "strikes": 0,
                "strike_logs": [],
            }
            state["sessions"][key] = sess
            self._save_state(state)
        elif sess.get("started_at") is None and sess.get("status") != "submitted":
            sess["started_at"] = time.time()
            sess["started_at_str"] = datetime.now().strftime("%d %b %Y, %I:%M:%S %p")
            state["sessions"][key] = sess
            self._save_state(state)

        view = self._compute_session_view(sess)
        if view["status"] == "expired" and sess["status"] != "expired":
            sess["status"] = "expired"
            state["sessions"][key] = sess
            self._save_state(state)
        return view

    def get_session_status(self, paper_id: str, student_id: str = "STU-01") -> dict[str, Any] | None:
        state = self._load_state()
        key = self._session_key(paper_id, student_id)
        sess = state["sessions"].get(key)
        if not sess:
            return None
        view = self._compute_session_view(sess)
        if view["status"] == "expired" and sess["status"] != "expired":
            sess["status"] = "expired"
            state["sessions"][key] = sess
            self._save_state(state)
        return view

    def list_sessions(self, paper_id: str | None = None) -> list[dict[str, Any]]:
        state = self._load_state()
        results = []
        changed = False
        for key, sess in state["sessions"].items():
            if paper_id and sess["paper_id"] != paper_id:
                continue
            view = self._compute_session_view(sess)
            if view["status"] == "expired" and sess["status"] != "expired":
                sess["status"] = "expired"
                changed = True
            results.append(view)
        if changed:
            self._save_state(state)
        results.sort(key=lambda s: s.get("started_at") or 0, reverse=True)
        return results

    def reset_timer(
        self, paper_id: str, student_id: str | None = None, allow_resubmit: bool = True
    ) -> list[dict[str, Any]]:
        """Teacher resets the 3h 5m timer for a student session (or all sessions on that paper)."""
        state = self._load_state()
        now = time.time()
        now_str = datetime.now().strftime("%d %b %Y, %I:%M:%S %p")
        updated = []

        for key, sess in state["sessions"].items():
            if sess["paper_id"] != paper_id:
                continue
            if student_id and sess["student_id"] != re.sub(r"[^A-Za-z0-9_-]", "_", student_id):
                continue
            if sess["status"] == "submitted" and not allow_resubmit:
                continue
            sess["started_at"] = now
            sess["started_at_str"] = now_str
            sess["duration_seconds"] = EXAM_DURATION_SECONDS
            sess["status"] = "in_progress"
            sess["reset_count"] = int(sess.get("reset_count", 0)) + 1
            sess["last_reset_at"] = now_str
            if allow_resubmit:
                sess["submitted_at"] = None
                sess["remaining_at_submit"] = None
            state["sessions"][key] = sess
            updated.append(self._compute_session_view(sess))

        self._save_state(state)
        return updated

    def force_end_session(self, paper_id: str, student_id: str | None = None) -> list[dict[str, Any]]:
        """Teacher immediately ends/locks an active student exam session."""
        state = self._load_state()
        now_str = datetime.now().strftime("%d %b %Y, %I:%M:%S %p")
        updated = []
        for key, sess in state["sessions"].items():
            if sess["paper_id"] != paper_id:
                continue
            if student_id and sess["student_id"] != re.sub(r"[^A-Za-z0-9_-]", "_", student_id):
                continue
            view = self._compute_session_view(sess)
            if view["status"] == "submitted":
                continue
            sess["status"] = "ended_by_teacher"
            sess["ended_at"] = now_str
            sess["remaining_at_submit"] = view["remaining_seconds"]
            sess["time_taken_seconds"] = view["time_taken_seconds"]
            state["sessions"][key] = sess
            updated.append(self._compute_session_view(sess))
        self._save_state(state)
        return updated

    def record_strike(
        self, paper_id: str, student_id: str = "STU-01", reason: str = "Left fullscreen / switched window"
    ) -> dict[str, Any]:
        """Increments student's strike counter (+1) during an active exam session."""
        state = self._load_state()
        key = self._session_key(paper_id, student_id)
        sess = state["sessions"].get(key)
        if not sess:
            raise ValueError("Exam session not found.")

        view = self._compute_session_view(sess)
        if view["status"] != "in_progress":
            return view

        now = time.time()
        last_strike_at = float(sess.get("last_strike_epoch", 0.0))
        if now - last_strike_at < 1.5:
            return view

        new_count = int(sess.get("strikes", 0)) + 1
        logs = list(sess.get("strike_logs", []))
        logs.append({
            "strike": new_count,
            "reason": (reason or "Left fullscreen / switched window").strip()[:120],
            "timestamp": datetime.now().strftime("%d %b %Y, %I:%M:%S %p"),
        })
        sess["strikes"] = new_count
        sess["strike_logs"] = logs
        sess["last_strike_epoch"] = now
        state["sessions"][key] = sess
        self._save_state(state)
        return self._compute_session_view(sess)

    def reset_strikes(self, paper_id: str, student_id: str | None = None) -> list[dict[str, Any]]:
        """Teacher clears recorded strikes for a student session (or all sessions on that paper)."""
        state = self._load_state()
        updated = []
        for key, sess in state["sessions"].items():
            if sess["paper_id"] != paper_id:
                continue
            if student_id and sess["student_id"] != re.sub(r"[^A-Za-z0-9_-]", "_", student_id):
                continue
            sess["strikes"] = 0
            sess["strike_logs"] = []
            sess["last_strike_epoch"] = 0.0
            state["sessions"][key] = sess
            updated.append(self._compute_session_view(sess))
        self._save_state(state)
        return updated

    def force_end_session(self, paper_id: str, student_id: str | None = None) -> list[dict[str, Any]]:
        """Teacher immediately ends/locks an active student exam session."""
        state = self._load_state()
        now_str = datetime.now().strftime("%d %b %Y, %I:%M:%S %p")
        updated = []
        for key, sess in state["sessions"].items():
            if sess["paper_id"] != paper_id:
                continue
            if student_id and sess["student_id"] != re.sub(r"[^A-Za-z0-9_-]", "_", student_id):
                continue
            view = self._compute_session_view(sess)
            if view["status"] == "submitted":
                continue
            sess["status"] = "ended_by_teacher"
            sess["ended_at"] = now_str
            sess["remaining_at_submit"] = view["remaining_seconds"]
            sess["time_taken_seconds"] = view["time_taken_seconds"]
            state["sessions"][key] = sess
            updated.append(self._compute_session_view(sess))
        self._save_state(state)
        return updated

    def submit_answer_pdf(
        self,
        paper_id: str,
        student_id: str,
        student_name: str,
        filename: str,
        file_b64: str,
    ) -> dict[str, Any]:
        state = self._load_state()
        pub = state["published"].get(paper_id)
        if not pub or not pub.get("is_published"):
            raise ValueError("Paper is not currently published.")

        clean_sid = re.sub(r"[^A-Za-z0-9_-]", "_", student_id.strip() or "STU-01")
        key = self._session_key(paper_id, clean_sid)
        sess = state["sessions"].get(key)
        if not sess:
            sess = self.start_or_get_session(paper_id, clean_sid, student_name)
            state = self._load_state()
            sess = state["sessions"][key]

        view = self._compute_session_view(sess)
        if view["status"] == "submitted":
            raise ValueError("Answer sheet has already been submitted for this session.")
        if view["status"] == "ended_by_teacher":
            raise ValueError("This test was ended by your teacher. Ask your teacher to reset the timer to submit.")
        if view["status"] == "expired" or view["remaining_seconds"] <= 0:
            raise ValueError("Exam timer has expired. Ask your teacher to reset the timer to submit.")

        if not filename.lower().endswith(".pdf"):
            raise ValueError("Only PDF (.pdf) files are allowed.")

        # Strip data URL prefix if present
        if "," in file_b64 and file_b64.startswith("data:"):
            file_b64 = file_b64.split(",", 1)[1]

        try:
            raw_bytes = base64.b64decode(file_b64, validate=True)
        except Exception as exc:
            raise ValueError("Invalid PDF file encoding.") from exc

        if len(raw_bytes) == 0:
            raise ValueError("Uploaded PDF file is empty.")
        if len(raw_bytes) > MAX_PDF_BYTES:
            raise ValueError("PDF file exceeds maximum allowed size of 25 MB.")
        if not raw_bytes.startswith(b"%PDF"):
            raise ValueError("Uploaded file is not a valid PDF document.")

        safe_orig = re.sub(r"[^A-Za-z0-9._-]", "_", Path(filename).name)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest_dir = SUBMISSIONS_DIR / paper_id
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_name = f"{clean_sid}_{ts}_{safe_orig}"
        dest_path = dest_dir / dest_name
        dest_path.write_bytes(raw_bytes)
        CLOUD_SYNC.sync_file(dest_path)

        sess["student_name"] = (student_name or sess.get("student_name") or "Candidate").strip()[:60]
        sess["status"] = "submitted"
        sess["submitted_at"] = datetime.now().strftime("%d %b %Y, %I:%M:%S %p")
        sess["remaining_at_submit"] = view["remaining_seconds"]
        sess["time_taken_seconds"] = max(0, int(sess.get("duration_seconds", EXAM_DURATION_SECONDS)) - int(view["remaining_seconds"]))
        sess["pdf_filename"] = dest_name
        sess["pdf_original_name"] = Path(filename).name
        sess["pdf_size_bytes"] = len(raw_bytes)
        sess["pdf_path"] = str(dest_path)
        sess["pdf_url"] = f"/submissions/{paper_id}/{dest_name}"
        state["sessions"][key] = sess
        self._save_state(state)

        return self._compute_session_view(sess)
