import html
import json
import random
from datetime import datetime
from pathlib import Path
from typing import Any

from engine.cloud_sync import CLOUD_SYNC


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
SAVED_DIR = BASE_DIR / "saved_papers"
HISTORY_FILE = DATA_DIR / "history.json"

AR_OPTIONS = [
    "(a) Both A and R are true and R is the correct explanation of A.",
    "(b) Both A and R are true but R is not the correct explanation of A.",
    "(c) A is true but R is false.",
    "(d) A is false but R is true.",
]


def _load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _save_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


class PaperGenerator:
    """Generates CBSE Class 10 full-length Math (Standard) and Science papers without repeating questions."""

    def __init__(self) -> None:
        self.syllabus = _load_json(DATA_DIR / "syllabus.json")
        self.math_bank = (
            _load_json(DATA_DIR / "math" / "math_mcq.json")
            + _load_json(DATA_DIR / "math" / "math_short.json")
            + _load_json(DATA_DIR / "math" / "math_long_case.json")
        )
        self.science_bank = (
            _load_json(DATA_DIR / "science" / "science_bio.json")
            + _load_json(DATA_DIR / "science" / "science_chem.json")
            + _load_json(DATA_DIR / "science" / "science_phys.json")
        )
        SAVED_DIR.mkdir(parents=True, exist_ok=True)
        (SAVED_DIR / "math").mkdir(parents=True, exist_ok=True)
        (SAVED_DIR / "science").mkdir(parents=True, exist_ok=True)
        self._ensure_history()

    def _ensure_history(self) -> dict[str, Any]:
        if not HISTORY_FILE.exists():
            initial = {
                "used_ids": {"math": [], "science": []},
                "paper_counter": {"math": 0, "science": 0},
            }
            _save_json(HISTORY_FILE, initial)
            return initial
        return _load_json(HISTORY_FILE)

    def _load_history(self) -> dict[str, Any]:
        return self._ensure_history()

    def _save_history(self, history: dict[str, Any]) -> None:
        _save_json(HISTORY_FILE, history)
        CLOUD_SYNC.sync_file(HISTORY_FILE)

    def get_status(self) -> dict[str, Any]:
        history = self._load_history()
        math_used = set(history["used_ids"]["math"])
        sci_used = set(history["used_ids"]["science"])

        math_buckets = self._bucket_stats(self.math_bank, math_used, subject="math")
        sci_buckets = self._bucket_stats(self.science_bank, sci_used, subject="science")

        return {
            "syllabus": self.syllabus,
            "saved_dir": str(SAVED_DIR),
            "math": {
                "total_questions": len(self.math_bank),
                "used_questions": len(math_used),
                "unused_questions": len(self.math_bank) - len(math_used),
                "papers_generated": history["paper_counter"]["math"],
                "full_zero_repeat_papers_left": min(b["papers_left"] for b in math_buckets.values()),
                "buckets": math_buckets,
            },
            "science": {
                "total_questions": len(self.science_bank),
                "used_questions": len(sci_used),
                "unused_questions": len(self.science_bank) - len(sci_used),
                "papers_generated": history["paper_counter"]["science"],
                "full_zero_repeat_papers_left": min(b["papers_left"] for b in sci_buckets.values()),
                "buckets": sci_buckets,
            },
        }

    def _bucket_stats(self, bank: list[dict], used: set[str], subject: str) -> dict[str, dict[str, int]]:
        if subject == "math":
            specs = {
                "mcq": (lambda q: q["type"] == "mcq", 18),
                "ar": (lambda q: q["type"] == "ar", 2),
                "vsa": (lambda q: q["type"] == "vsa", 7),
                "sa": (lambda q: q["type"] == "sa", 8),
                "la": (lambda q: q["type"] == "la", 6),
                "case": (lambda q: q["type"] == "case", 3),
            }
        else:
            specs = {
                "bio_mcq": (lambda q: q["discipline"] == "Biology" and q["type"] == "mcq", 7),
                "bio_ar": (lambda q: q["discipline"] == "Biology" and q["type"] == "ar", 2),
                "bio_vsa": (lambda q: q["discipline"] == "Biology" and q["type"] == "vsa", 4),
                "bio_sa": (lambda q: q["discipline"] == "Biology" and q["type"] == "sa", 3),
                "bio_case": (lambda q: q["discipline"] == "Biology" and q["type"] == "case", 1),
                "bio_la": (lambda q: q["discipline"] == "Biology" and q["type"] == "la", 2),
                "chem_mcq": (lambda q: q["discipline"] == "Chemistry" and q["type"] == "mcq", 7),
                "chem_ar": (lambda q: q["discipline"] == "Chemistry" and q["type"] == "ar", 1),
                "chem_vsa": (lambda q: q["discipline"] == "Chemistry" and q["type"] == "vsa", 2),
                "chem_sa": (lambda q: q["discipline"] == "Chemistry" and q["type"] == "sa", 3),
                "chem_case": (lambda q: q["discipline"] == "Chemistry" and q["type"] == "case", 1),
                "chem_la": (lambda q: q["discipline"] == "Chemistry" and q["type"] == "la", 2),
                "phys_mcq": (lambda q: q["discipline"] == "Physics" and q["type"] == "mcq", 2),
                "phys_ar": (lambda q: q["discipline"] == "Physics" and q["type"] == "ar", 1),
                "phys_vsa": (lambda q: q["discipline"] == "Physics" and q["type"] == "vsa", 3),
                "phys_sa": (lambda q: q["discipline"] == "Physics" and q["type"] == "sa", 4),
                "phys_case": (lambda q: q["discipline"] == "Physics" and q["type"] == "case", 1),
                "phys_la": (lambda q: q["discipline"] == "Physics" and q["type"] == "la", 2),
            }
        stats: dict[str, dict[str, int]] = {}
        for key, (pred, per_paper) in specs.items():
            items = [q for q in bank if pred(q)]
            unused = sum(1 for q in items if q["id"] not in used)
            stats[key] = {
                "total": len(items),
                "unused": unused,
                "per_paper": per_paper,
                "papers_left": unused // per_paper,
            }
        return stats

    def _pick_diverse(
        self,
        candidates: list[dict],
        count: int,
        used_order: list[str],
        already_in_paper: set[str],
    ) -> tuple[list[dict], int]:
        """Selects `count` unique questions prioritising unused ones and spreading across chapters."""
        used_set = set(used_order)
        unused = [q for q in candidates if q["id"] not in used_set and q["id"] not in already_in_paper]
        random.shuffle(unused)

        chosen: list[dict] = []
        chapter_counts: dict[str, int] = {}

        def _take_balanced(pool: list[dict], needed: int) -> list[dict]:
            picked: list[dict] = []
            remaining = list(pool)
            while len(picked) < needed and remaining:
                # Prefer chapters with fewest picks so far for balanced syllabus coverage
                min_ch_count = min(chapter_counts.get(q["chapter"], 0) for q in remaining)
                tier = [q for q in remaining if chapter_counts.get(q["chapter"], 0) == min_ch_count]
                pick = random.choice(tier)
                remaining.remove(pick)
                picked.append(pick)
                already_in_paper.add(pick["id"])
                chapter_counts[pick["chapter"]] = chapter_counts.get(pick["chapter"], 0) + 1
            return picked

        if len(unused) >= count:
            chosen = _take_balanced(unused, count)
            return chosen, 0

        # Take all remaining unused first
        chosen.extend(_take_balanced(unused, len(unused)))
        needed = count - len(chosen)

        # Recycle least-recently-used questions (never repeating inside the same paper)
        rank = {qid: idx for idx, qid in enumerate(used_order)}
        recyclable = [
            q for q in candidates if q["id"] in used_set and q["id"] not in already_in_paper
        ]
        recyclable.sort(key=lambda q: rank.get(q["id"], 0))
        recycled_picks = recyclable[:needed]
        for q in recycled_picks:
            already_in_paper.add(q["id"])
        chosen.extend(recycled_picks)
        return chosen, len(recycled_picks)

    def generate_paper(self, subject: str) -> dict[str, Any]:
        if subject not in ("math", "science"):
            raise ValueError("Subject must be 'math' or 'science'")

        history = self._load_history()
        used_order: list[str] = history["used_ids"][subject]
        history["paper_counter"][subject] += 1
        paper_num = history["paper_counter"][subject]

        now = datetime.now()
        timestamp = now.strftime("%Y%m%d_%H%M%S")
        paper_id = f"{subject}_{paper_num:03d}_{timestamp}"
        already_in_paper: set[str] = set()
        recycled_total = 0

        if subject == "math":
            paper_data, recycled_total = self._build_math_paper(
                paper_id, paper_num, now, used_order, already_in_paper
            )
            prefix = "Math_Standard"
        else:
            paper_data, recycled_total = self._build_science_paper(
                paper_id, paper_num, now, used_order, already_in_paper
            )
            prefix = "Science"

        paper_data["recycled_questions_count"] = recycled_total

        # Update persistent non-repeat history (move used IDs to end for LRU order)
        new_used = [qid for qid in used_order if qid not in already_in_paper]
        new_used.extend(paper_data["question_ids"])
        history["used_ids"][subject] = new_used
        self._save_history(history)

        # Save locally as JSON + standalone printable HTML
        folder = SAVED_DIR / subject
        base_name = f"{prefix}_Paper_{paper_num:03d}_{timestamp}"
        json_path = folder / f"{base_name}.json"
        html_path = folder / f"{base_name}.html"

        paper_data["files"] = {
            "json_path": str(json_path),
            "html_path": str(html_path),
            "html_filename": html_path.name,
        }
        _save_json(json_path, paper_data)
        html_path.write_text(self.render_printable_html(paper_data), encoding="utf-8")
        CLOUD_SYNC.sync_files([json_path, html_path])

        return paper_data

    def _build_math_paper(
        self,
        paper_id: str,
        paper_num: int,
        now: datetime,
        used_order: list[str],
        already_in_paper: set[str],
    ) -> tuple[dict[str, Any], int]:
        recycled = 0
        mcqs, r1 = self._pick_diverse(
            [q for q in self.math_bank if q["type"] == "mcq"], 18, used_order, already_in_paper
        )
        ars, r2 = self._pick_diverse(
            [q for q in self.math_bank if q["type"] == "ar"], 2, used_order, already_in_paper
        )
        vsas, r3 = self._pick_diverse(
            [q for q in self.math_bank if q["type"] == "vsa"], 7, used_order, already_in_paper
        )
        sas, r4 = self._pick_diverse(
            [q for q in self.math_bank if q["type"] == "sa"], 8, used_order, already_in_paper
        )
        las, r5 = self._pick_diverse(
            [q for q in self.math_bank if q["type"] == "la"], 6, used_order, already_in_paper
        )
        cases, r6 = self._pick_diverse(
            [q for q in self.math_bank if q["type"] == "case"], 3, used_order, already_in_paper
        )
        recycled = r1 + r2 + r3 + r4 + r5 + r6

        sec_a = []
        for idx, q in enumerate(mcqs + ars, start=1):
            sec_a.append({"qno": idx, "primary": q, "or_choice": None})

        # Section B: 5 Qs (Q21-Q25), 2 internal choices (Q22, Q24)
        sec_b = [
            {"qno": 21, "primary": vsas[0], "or_choice": None},
            {"qno": 22, "primary": vsas[1], "or_choice": vsas[5]},
            {"qno": 23, "primary": vsas[2], "or_choice": None},
            {"qno": 24, "primary": vsas[3], "or_choice": vsas[6]},
            {"qno": 25, "primary": vsas[4], "or_choice": None},
        ]
        # Section C: 6 Qs (Q26-Q31), 2 internal choices (Q27, Q30)
        sec_c = [
            {"qno": 26, "primary": sas[0], "or_choice": None},
            {"qno": 27, "primary": sas[1], "or_choice": sas[6]},
            {"qno": 28, "primary": sas[2], "or_choice": None},
            {"qno": 29, "primary": sas[3], "or_choice": None},
            {"qno": 30, "primary": sas[4], "or_choice": sas[7]},
            {"qno": 31, "primary": sas[5], "or_choice": None},
        ]
        # Section D: 4 Qs (Q32-Q35), 2 internal choices (Q33, Q35)
        sec_d = [
            {"qno": 32, "primary": las[0], "or_choice": None},
            {"qno": 33, "primary": las[1], "or_choice": las[4]},
            {"qno": 34, "primary": las[2], "or_choice": None},
            {"qno": 35, "primary": las[3], "or_choice": las[5]},
        ]
        # Section E: 3 Case Study Qs (Q36-Q38)
        sec_e = [
            {"qno": 36, "primary": cases[0], "or_choice": None},
            {"qno": 37, "primary": cases[1], "or_choice": None},
            {"qno": 38, "primary": cases[2], "or_choice": None},
        ]

        sections = [
            {
                "title": "Section A",
                "subtitle": "Questions 1 to 20 carry 1 mark each (18 MCQs + 2 Assertion-Reason)",
                "items": sec_a,
            },
            {
                "title": "Section B",
                "subtitle": "Questions 21 to 25 carry 2 marks each (Very Short Answer)",
                "items": sec_b,
            },
            {
                "title": "Section C",
                "subtitle": "Questions 26 to 31 carry 3 marks each (Short Answer)",
                "items": sec_c,
            },
            {
                "title": "Section D",
                "subtitle": "Questions 32 to 35 carry 5 marks each (Long Answer)",
                "items": sec_d,
            },
            {
                "title": "Section E",
                "subtitle": "Questions 36 to 38 carry 4 marks each (Case Study-Based Questions)",
                "items": sec_e,
            },
        ]

        all_ids = [q["id"] for q in (mcqs + ars + vsas + sas + las + cases)]
        return {
            "paper_id": paper_id,
            "paper_number": paper_num,
            "subject": "math",
            "subject_name": "Mathematics (Standard)",
            "subject_code": "041",
            "class": "X",
            "session": "CBSE 2025–26 / 2026–27 Pattern",
            "max_marks": 80,
            "time_allowed": "3 Hours",
            "total_questions": 38,
            "generated_at": now.strftime("%d %b %Y, %I:%M %p"),
            "general_instructions": [
                "This Question Paper has 5 Sections A, B, C, D and E.",
                "Section A has 20 MCQs (Q1–Q18) and 2 Assertion-Reason based questions (Q19–Q20) carrying 1 mark each.",
                "Section B has 5 Very Short Answer (VSA) questions (Q21–Q25) carrying 2 marks each.",
                "Section C has 6 Short Answer (SA) questions (Q26–Q31) carrying 3 marks each.",
                "Section D has 4 Long Answer (LA) questions (Q32–Q35) carrying 5 marks each.",
                "Section E has 3 Case-based integrated units of assessment (Q36–Q38) of 4 marks each with sub-parts of 1, 1 and 2 marks respectively.",
                "All questions are compulsory. However, an internal choice in 2 Qs of 2 marks, 2 Qs of 3 marks, 2 Qs of 5 marks, and in the 2-mark sub-part of Section E has been provided.",
                "Draw neat figures wherever required. Take π = 22/7 wherever required if not stated.",
            ],
            "sections": sections,
            "question_ids": all_ids,
        }, recycled

    def _build_science_paper(
        self,
        paper_id: str,
        paper_num: int,
        now: datetime,
        used_order: list[str],
        already_in_paper: set[str],
    ) -> tuple[dict[str, Any], int]:
        recycled = 0

        def pick_disc(disc: str, qtype: str, count: int) -> list[dict]:
            nonlocal recycled
            pool = [q for q in self.science_bank if q["discipline"] == disc and q["type"] == qtype]
            items, r = self._pick_diverse(pool, count, used_order, already_in_paper)
            recycled += r
            return items

        # Section A: Biology (30 Marks, Q1-Q16)
        bio_mcq = pick_disc("Biology", "mcq", 7)
        bio_ar = pick_disc("Biology", "ar", 2)
        bio_vsa = pick_disc("Biology", "vsa", 4)  # 3 Qs + 1 OR
        bio_sa = pick_disc("Biology", "sa", 3)   # 2 Qs + 1 OR
        bio_cs = pick_disc("Biology", "case", 1)
        bio_la = pick_disc("Biology", "la", 2)   # 1 Q + 1 OR

        sec_bio = []
        for idx, q in enumerate(bio_mcq + bio_ar, start=1):
            sec_bio.append({"qno": idx, "primary": q, "or_choice": None})
        sec_bio.extend([
            {"qno": 10, "primary": bio_vsa[0], "or_choice": None},
            {"qno": 11, "primary": bio_vsa[1], "or_choice": bio_vsa[3]},
            {"qno": 12, "primary": bio_vsa[2], "or_choice": None},
            {"qno": 13, "primary": bio_sa[0], "or_choice": None},
            {"qno": 14, "primary": bio_sa[1], "or_choice": bio_sa[2]},
            {"qno": 15, "primary": bio_cs[0], "or_choice": None},
            {"qno": 16, "primary": bio_la[0], "or_choice": bio_la[1]},
        ])

        # Section B: Chemistry (25 Marks, Q17-Q29)
        chem_mcq = pick_disc("Chemistry", "mcq", 7)
        chem_ar = pick_disc("Chemistry", "ar", 1)
        chem_vsa = pick_disc("Chemistry", "vsa", 2)  # 1 Q + 1 OR
        chem_sa = pick_disc("Chemistry", "sa", 3)   # 2 Qs + 1 OR
        chem_cs = pick_disc("Chemistry", "case", 1)
        chem_la = pick_disc("Chemistry", "la", 2)   # 1 Q + 1 OR

        sec_chem = []
        for idx, q in enumerate(chem_mcq + chem_ar, start=17):
            sec_chem.append({"qno": idx, "primary": q, "or_choice": None})
        sec_chem.extend([
            {"qno": 25, "primary": chem_vsa[0], "or_choice": chem_vsa[1]},
            {"qno": 26, "primary": chem_sa[0], "or_choice": None},
            {"qno": 27, "primary": chem_sa[1], "or_choice": chem_sa[2]},
            {"qno": 28, "primary": chem_cs[0], "or_choice": None},
            {"qno": 29, "primary": chem_la[0], "or_choice": chem_la[1]},
        ])

        # Section C: Physics (25 Marks, Q30-Q39)
        phys_mcq = pick_disc("Physics", "mcq", 2)
        phys_ar = pick_disc("Physics", "ar", 1)
        phys_vsa = pick_disc("Physics", "vsa", 3)  # 2 Qs + 1 OR
        phys_sa = pick_disc("Physics", "sa", 4)   # 3 Qs + 1 OR
        phys_cs = pick_disc("Physics", "case", 1)
        phys_la = pick_disc("Physics", "la", 2)   # 1 Q + 1 OR

        sec_phys = []
        for idx, q in enumerate(phys_mcq + phys_ar, start=30):
            sec_phys.append({"qno": idx, "primary": q, "or_choice": None})
        sec_phys.extend([
            {"qno": 33, "primary": phys_vsa[0], "or_choice": None},
            {"qno": 34, "primary": phys_vsa[1], "or_choice": phys_vsa[2]},
            {"qno": 35, "primary": phys_sa[0], "or_choice": None},
            {"qno": 36, "primary": phys_sa[1], "or_choice": phys_sa[3]},
            {"qno": 37, "primary": phys_sa[2], "or_choice": None},
            {"qno": 38, "primary": phys_cs[0], "or_choice": None},
            {"qno": 39, "primary": phys_la[0], "or_choice": phys_la[1]},
        ])

        sections = [
            {
                "title": "Section A – Biology (30 Marks)",
                "subtitle": "Q1–Q9 (1M each: 7 MCQs + 2 A-R) | Q10–Q12 (2M each) | Q13–Q14 (3M each) | Q15 (4M Case-Based) | Q16 (5M Long Answer)",
                "items": sec_bio,
            },
            {
                "title": "Section B – Chemistry (25 Marks)",
                "subtitle": "Q17–Q24 (1M each: 7 MCQs + 1 A-R) | Q25 (2M) | Q26–Q27 (3M each) | Q28 (4M Case-Based) | Q29 (5M Long Answer)",
                "items": sec_chem,
            },
            {
                "title": "Section C – Physics (25 Marks)",
                "subtitle": "Q30–Q32 (1M each: 2 MCQs + 1 A-R) | Q33–Q34 (2M each) | Q35–Q37 (3M each) | Q38 (4M Case-Based) | Q39 (5M Long Answer)",
                "items": sec_phys,
            },
        ]

        all_ids = list(already_in_paper)
        return {
            "paper_id": paper_id,
            "paper_number": paper_num,
            "subject": "science",
            "subject_name": "Science",
            "subject_code": "086",
            "class": "X",
            "session": "CBSE 2025–26 / 2026–27 Pattern",
            "max_marks": 80,
            "time_allowed": "3 Hours",
            "total_questions": 39,
            "generated_at": now.strftime("%d %b %Y, %I:%M %p"),
            "general_instructions": [
                "This question paper consists of 39 questions in 3 sections. Section A is Biology (30 Marks), Section B is Chemistry (25 Marks) and Section C is Physics (25 Marks).",
                "All questions are compulsory. However, internal choices are provided in selected 2-mark, 3-mark, 4-mark (case-based sub-part), and 5-mark questions. Attempt only one of the choices.",
                "Answer questions strictly under their respective subject-wise section headings.",
                "1-mark questions include Multiple Choice Questions (MCQs) and Assertion-Reasoning (A-R) questions.",
                "Draw neat, labelled diagrams and write balanced chemical equations wherever necessary.",
            ],
            "sections": sections,
            "question_ids": all_ids,
        }, recycled

    def list_saved_papers(self) -> list[dict[str, Any]]:
        papers: list[dict[str, Any]] = []
        for subject in ("math", "science"):
            folder = SAVED_DIR / subject
            if not folder.exists():
                continue
            for json_file in folder.glob("*.json"):
                try:
                    data = _load_json(json_file)
                    papers.append({
                        "paper_id": data["paper_id"],
                        "paper_number": data["paper_number"],
                        "subject": data["subject"],
                        "subject_name": data["subject_name"],
                        "subject_code": data["subject_code"],
                        "max_marks": data["max_marks"],
                        "total_questions": data["total_questions"],
                        "generated_at": data["generated_at"],
                        "recycled_questions_count": data.get("recycled_questions_count", 0),
                        "html_filename": data["files"]["html_filename"],
                        "html_path": data["files"]["html_path"],
                        "json_path": str(json_file),
                    })
                except Exception:
                    continue
        papers.sort(key=lambda p: p["paper_id"].split("_")[-2] + "_" + p["paper_id"].split("_")[-1], reverse=True)
        return papers

    def get_saved_paper(self, paper_id: str) -> dict[str, Any] | None:
        for subject in ("math", "science"):
            folder = SAVED_DIR / subject
            for json_file in folder.glob("*.json"):
                try:
                    data = _load_json(json_file)
                    if data.get("paper_id") == paper_id:
                        return data
                except Exception:
                    continue
        return None

    def reset_history(self, subject: str | None = None) -> dict[str, Any]:
        history = self._load_history()
        if subject in ("math", "science"):
            history["used_ids"][subject] = []
        else:
            history["used_ids"] = {"math": [], "science": []}
        self._save_history(history)
        return self.get_status()

    def render_printable_html(self, paper: dict[str, Any]) -> str:
        """Creates a standalone printable CBSE question paper + answer key HTML file."""
        esc = html.escape
        blocks = []
        answer_blocks = []

        for sec in paper["sections"]:
            blocks.append(f'<div class="section-head"><h2>{esc(sec["title"])}</h2><p>{esc(sec["subtitle"])}</p></div>')
            answer_blocks.append(f'<h3 class="ans-sec">{esc(sec["title"])}</h3>')
            for item in sec["items"]:
                qno = item["qno"]
                q = item["primary"]
                blocks.append(self._render_q_html(qno, q))
                answer_blocks.append(self._render_ans_html(qno, q))
                if item.get("or_choice"):
                    oq = item["or_choice"]
                    blocks.append('<div class="or-divider"><span>OR</span></div>')
                    blocks.append(self._render_q_html(qno, oq, is_or=True))
                    answer_blocks.append(self._render_ans_html(qno, oq, is_or=True))

        instr_html = "".join(f"<li>{esc(line)}</li>" for line in paper["general_instructions"])
        return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>CBSE Class 10 {esc(paper["subject_name"])} – Paper #{paper["paper_number"]:03d}</title>
<style>
  body {{ font-family: "Segoe UI", Arial, sans-serif; color: #111827; background: #f8fafc; margin: 0; padding: 24px; line-height: 1.55; }}
  .toolbar {{ max-width: 860px; margin: 0 auto 18px; display: flex; gap: 10px; justify-content: flex-end; }}
  .btn {{ border: 1px solid #cbd5e1; background: #fff; color: #0f172a; padding: 8px 14px; border-radius: 8px; cursor: pointer; font-weight: 600; font-size: 13px; }}
  .btn-primary {{ background: #1d4ed8; color: #fff; border-color: #1d4ed8; }}
  .sheet {{ max-width: 860px; margin: 0 auto; background: #fff; padding: 36px 42px; border: 1px solid #cbd5e1; box-shadow: 0 4px 20px rgba(15,23,42,0.06); }}
  .board-header {{ text-align: center; border-bottom: 2px solid #0f172a; padding-bottom: 12px; margin-bottom: 14px; }}
  .board-header h1 {{ margin: 0 0 4px; font-size: 18px; letter-spacing: 0.4px; text-transform: uppercase; }}
  .board-header .sub {{ font-size: 14px; font-weight: 600; color: #334155; }}
  .meta-row {{ display: flex; justify-content: space-between; font-weight: 700; font-size: 14px; margin-top: 10px; }}
  .instructions {{ background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; padding: 12px 18px; margin-bottom: 20px; font-size: 13px; }}
  .instructions h3 {{ margin: 0 0 6px; font-size: 13px; text-transform: uppercase; }}
  .instructions ol {{ margin: 0; padding-left: 18px; }}
  .section-head {{ background: #eff6ff; border-left: 4px solid #1d4ed8; padding: 8px 12px; margin: 22px 0 12px; }}
  .section-head h2 {{ margin: 0; font-size: 15px; color: #1e3a8a; }}
  .section-head p {{ margin: 2px 0 0; font-size: 12px; color: #475569; }}
  .q-block {{ margin-bottom: 14px; page-break-inside: avoid; }}
  .q-top {{ display: flex; justify-content: space-between; gap: 12px; align-items: baseline; }}
  .q-text {{ font-size: 14px; flex: 1; }}
  .q-marks {{ font-weight: 700; font-size: 12px; color: #334155; white-space: nowrap; }}
  .opts {{ display: grid; grid-template-columns: 1fr 1fr; gap: 4px 18px; margin: 6px 0 0 24px; font-size: 13.5px; }}
  .ar-box {{ margin: 4px 0 6px 24px; font-size: 13.5px; }}
  .ar-opts {{ margin: 4px 0 0 24px; font-size: 12.5px; color: #334155; }}
  .case-passage {{ background: #f8fafc; border-left: 3px solid #64748b; padding: 8px 12px; margin: 6px 0 8px 24px; font-size: 13.5px; }}
  .subq {{ margin: 4px 0 4px 28px; font-size: 13.5px; }}
  .or-divider {{ text-align: center; margin: 8px 0; font-weight: 700; font-size: 12px; color: #475569; letter-spacing: 1px; }}
  .src-tag {{ font-size: 11px; color: #64748b; margin-left: 6px; }}
  .answer-key {{ margin-top: 32px; border-top: 2px dashed #94a3b8; padding-top: 20px; page-break-before: always; }}
  .answer-key.hidden {{ display: none; }}
  .ans-sec {{ margin: 16px 0 8px; color: #1e3a8a; font-size: 14px; border-bottom: 1px solid #e2e8f0; padding-bottom: 4px; }}
  .ans-item {{ font-size: 13px; margin-bottom: 8px; }}
  @media print {{
    body {{ background: #fff; padding: 0; }}
    .toolbar {{ display: none; }}
    .sheet {{ border: none; box-shadow: none; padding: 12px 18px; max-width: 100%; }}
  }}
</style>
</head>
<body>
  <div class="toolbar">
    <button class="btn" onclick="document.getElementById('ans-key').classList.toggle('hidden')">Toggle Answer Key &amp; Solutions</button>
    <button class="btn btn-primary" onclick="window.print()">Print / Save as PDF</button>
  </div>
  <div class="sheet">
    <div class="board-header">
      <h1>CBSE Class X Mock Board Examination</h1>
      <div class="sub">{esc(paper["subject_name"])} (Subject Code: {esc(paper["subject_code"])}) &bull; Paper #{paper["paper_number"]:03d}</div>
      <div class="meta-row">
        <span>Time Allowed: {esc(paper["time_allowed"])}</span>
        <span>Generated: {esc(paper["generated_at"])}</span>
        <span>Maximum Marks: {paper["max_marks"]}</span>
      </div>
    </div>
    <div class="instructions">
      <h3>General Instructions:</h3>
      <ol>{instr_html}</ol>
    </div>
    {"".join(blocks)}
    <div id="ans-key" class="answer-key">
      <h2>Marking Scheme &amp; Detailed Solutions</h2>
      {"".join(answer_blocks)}
    </div>
  </div>
</body>
</html>"""

    def _render_q_html(self, qno: int, q: dict[str, Any], is_or: bool = False) -> str:
        esc = html.escape
        prefix = f"Q{qno} (OR)." if is_or else f"Q{qno}."
        src = f'<span class="src-tag">[{esc(q["chapter"])} &bull; {esc(q["source"])}]</span>'
        if q["type"] == "mcq":
            opts = "".join(f"<div>{esc(o)}</div>" for o in q["options"])
            return (
                f'<div class="q-block">'
                f'<div class="q-top"><div class="q-text"><strong>{prefix}</strong> {esc(q["question"])} {src}</div>'
                f'<div class="q-marks">[1]</div></div>'
                f'<div class="opts">{opts}</div>'
                f'</div>'
            )
        if q["type"] == "ar":
            opts = "<br>".join(esc(o) for o in AR_OPTIONS)
            return (
                f'<div class="q-block">'
                f'<div class="q-top"><div class="q-text"><strong>{prefix}</strong> Assertion–Reason Question {src}</div>'
                f'<div class="q-marks">[1]</div></div>'
                f'<div class="ar-box"><strong>Assertion (A):</strong> {esc(q["assertion"])}<br>'
                f'<strong>Reason (R):</strong> {esc(q["reason"])}</div>'
                f'<div class="ar-opts">{opts}</div>'
                f'</div>'
            )
        if q["type"] == "case":
            subs = []
            for sq in q["subquestions"]:
                line = f'<div class="subq"><strong>{esc(sq["label"])}</strong> {esc(sq["text"])} <em>[{sq["marks"]}M]</em>'
                if sq.get("or_text"):
                    line += f'<br><span style="margin-left:18px;font-weight:600;">OR</span> {esc(sq["or_text"])}'
                line += "</div>"
                subs.append(line)
            return (
                f'<div class="q-block">'
                f'<div class="q-top"><div class="q-text"><strong>{prefix} Case Study:</strong> {src}</div>'
                f'<div class="q-marks">[4]</div></div>'
                f'<div class="case-passage">{esc(q["passage"])}</div>'
                f'{"".join(subs)}'
                f'</div>'
            )
        return (
            f'<div class="q-block">'
            f'<div class="q-top"><div class="q-text"><strong>{prefix}</strong> {esc(q["question"])} {src}</div>'
            f'<div class="q-marks">[{q["marks"]}]</div></div>'
            f'</div>'
        )

    def _render_ans_html(self, qno: int, q: dict[str, Any], is_or: bool = False) -> str:
        esc = html.escape
        prefix = f"Q{qno} (OR)" if is_or else f"Q{qno}"
        if q["type"] in ("mcq", "ar"):
            return f'<div class="ans-item"><strong>{prefix}:</strong> {esc(q["answer"])}<br><em>Explanation:</em> {esc(q["solution"])}</div>'
        if q["type"] == "case":
            parts = []
            for sq in q["subquestions"]:
                txt = f'{esc(sq["label"])} {esc(sq["answer"])}'
                if sq.get("or_answer"):
                    txt += f' <strong>[OR:</strong> {esc(sq["or_answer"])}<strong>]</strong>'
                parts.append(txt)
            return f'<div class="ans-item"><strong>{prefix}:</strong> {" | ".join(parts)}</div>'
        return f'<div class="ans-item"><strong>{prefix}:</strong> {esc(q["answer"])}</div>'
