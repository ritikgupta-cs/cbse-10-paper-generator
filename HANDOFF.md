# Project Handoff: CBSE Class 10 Question Paper Generator, Exam Portal & Android APK

**Project Root:** `C:\Users\ritik\.gemini\antigravity\scratch\cbse-10-paper-generator`  
**Git Branch:** `main` (ready to publish via GitHub Desktop or `git push`)  
**Tech Stack:** Pure Python 3.13 stdlib HTTP server (`http.server`) + Vanilla HTML/CSS/JS + PWA + Kotlin/Jetpack Compose Android WebView APK + Portable Cloudflare Quick Tunnel (`cloudflared.exe`)

---

## 1. Core Capabilities Implemented

### A. CBSE Class 10 Non-Repeating Paper Generator
- **Subjects & Blueprint (Latest Rationalized CBSE 2025–26 / 2026–27 Pattern):**
  - **Mathematics (Standard – Code `041`):** `38` questions, `80` marks, `3 Hours`
    - Section A: `20 × 1M` (18 MCQs + 2 Assertion-Reason) = `20M`
    - Section B: `5 × 2M` (2 internal `OR` choices) = `10M`
    - Section C: `6 × 3M` (2 internal `OR` choices) = `18M`
    - Section D: `4 × 5M` (2 internal `OR` choices) = `20M`
    - Section E: `3 × 4M` Case Studies (`1+1+2` with internal `OR` in 2M subpart) = `12M`
    - Bank size: **`228` curated questions** (`5` full papers with zero repeats).
  - **Science (Code `086`):** `39` questions, `80` marks, `3 Hours`
    - Section A – Biology (`Q1–Q16`): `30M` (7 MCQs, 2 A-R, 3×2M, 2×3M, 1×4M Case, 1×5M LA)
    - Section B – Chemistry (`Q17–Q29`): `25M` (7 MCQs, 1 A-R, 1×2M, 2×3M, 1×4M Case, 1×5M LA)
    - Section C – Physics (`Q30–Q39`): `25M` (2 MCQs, 1 A-R, 2×2M, 3×3M, 1×4M Case, 1×5M LA)
    - Bank size: **`255` curated questions** (`5` full papers with zero repeats).
- **Deleted Syllabus Topics Excluded:** Euclid's Division Lemma, Polynomial Division Algorithm, Cross-Multiplication, Constructions, Area of Triangle (Coordinate Geo), Complementary Angle Trig Identities, Frustum, Ogive, Periodic Classification, Sources of Energy, Sustainable Management, Evolution, Electric Motor/Generator/EMI.
- **Persistence:** Generated papers are auto-saved locally under `saved_papers/math/` and `saved_papers/science/` as both standalone printable `.html` (with Answer Key toggle & Print/PDF styling) and `.json`. Used question IDs are tracked in `data/history.json`.

### B. Separate Teacher/Admin & Student Portals
- **Teacher / Admin Panel (`/` or `/admin`):**
  - **PIN Authentication (`engine/auth.py`):** Protected by `HttpOnly` session cookie `cbse_admin_session`. Default PIN is `2026` (stored in `data/config.json`, changeable via UI `/api/admin/set-pin`). Unauthenticated access to `/admin`, `/demo`, `/saved/*`, `/submissions/*`, and `/api/admin/*` returns `login.html` or `401 Unauthorized`.
  - **Publish / Unpublish:** Students only see papers explicitly marked published.
  - **Live Student Monitor & Full Report (`static/app.js`):** Polls every `3s` showing `Started At`, `Submitted At`, `Time Taken` (`time_taken_str`), `Time Left`, `Strikes` count + violation log, `View Report` modal, `View PDF` link, `Reset Timer (3h 05m)`, `Clear Strikes`, and `End Test` (immediately locks active session as `ended_by_teacher`).
  - **Split-Screen Demo (`/demo`):** Side-by-side Teacher (`/admin`) and Student (`/student`) iframes for quick demonstrations.
- **Student Exam Portal (`/student`):**
  - Server-side sanitization (`sanitize_paper_for_student` in `engine/exam_manager.py`) strips all `answer`, `solution`, `or_answer`, `source`, and `chapter` metadata before sending JSON to students.
  - **3 Hours 5 Minutes (`11100s`) Server-Backed Timer:** Stored via `started_at` epoch in `data/exam_state.json`. Switching windows/minimizing/refreshing does **not** pause or disturb the timer; `visibilitychange` and `focus` listeners resync immediately on return.
  - **Fullscreen & Proctoring Strikes (`static/student.js`):** Opening a test requests fullscreen and pushes browser history state. Exiting fullscreen (`Esc`), minimizing/switching tabs (`visibilitychange`), losing window focus (`blur`), or pressing Back (`popstate`) triggers **Strike +1** (`POST /api/student/strike`) with a `2s` client / `1.5s` server cooldown so simultaneous events don't double-count. False strikes are suppressed while the PDF upload dialog is open.
  - **Answer Sheet PDF Upload (`Submit Now`):** Accepts `.pdf` up to `25 MB`, validates `%PDF` header, saves under `submissions/<paper_id>/`, and marks session `Submitted`.
- **Installable Student PWA:** `/manifest.webmanifest`, `/sw.js`, `/static/icon.svg` make `/student` installable as a standalone web app.

### C. Android Mobile App (`android-student-app/`)
- **Compiled APK:** `dist/cbse-student-exam.apk` (also served at `GET /download/cbse-student-exam.apk`).
- **Dual-Mode (`MainActivity.kt`):**
  - First screen accepts any base URL (`https://...trycloudflare.com` or `http://<LAN-IP>:8765`, persisted in `SharedPreferences`).
  - **Open Student Exam Portal (`/student`):** Immersive fullscreen, native Android PDF picker (`WebChromeClient.onShowFileChooser`), Back button trap (`window.onAndroidBackPressed`), and app-minimize strike reporting (`window.recordAndroidProctoringStrike` in `onStop`).
  - **Teacher / Admin Access (`/admin`):** PIN-protected Teacher dashboard on mobile, PDF download/view handler (`setDownloadListener` + `shouldOverrideUrlLoading`), and no proctoring strikes when Teacher switches apps.

### D. 100% Free Remote Internet Access (`engine/tunnel.py`)
- Uses portable `bin/cloudflared.exe` (`cloudflared tunnel --no-autoupdate --url http://127.0.0.1:8765`) — zero paid plans or Cloudflare accounts needed.
- Can be started automatically via `python app.py --remote` (`start_app.bat` includes `--remote`) or toggled from the Admin UI (`Start Free Remote Internet Link`).

---

## 2. Directory Map

```text
cbse-10-paper-generator/
├── app.py                        # HTTP server (0.0.0.0:8765), auth middleware, API routes
├── start_app.bat                 # Windows launcher (runs python app.py --remote)
├── create_desktop_shortcut.ps1   # Creates Windows Desktop .lnk shortcut
├── .gitignore                    # Excludes bin/, dist/*.apk, runtime data, Gradle build cache
├── README.md                     # Quick-start documentation
├── HANDOFF.md                    # This handoff document
├── engine/
│   ├── __init__.py
│   ├── auth.py                   # Teacher PIN config (data/config.json), session tokens, LAN IP
│   ├── paper_generator.py        # Non-repeating unit-balanced CBSE generator + HTML renderer
│   ├── exam_manager.py           # Publish state, 11100s timer, strikes, PDF upload, reports
│   └── tunnel.py                 # Free Cloudflare Quick Tunnel subprocess manager
├── data/
│   ├── syllabus.json             # CBSE 2025-26/2026-27 blueprint & reference books metadata
│   ├── math/                     # math_mcq.json, math_short.json, math_long_case.json (228 Qs)
│   └── science/                  # science_bio.json, science_chem.json, science_phys.json (255 Qs)
│   # Runtime generated (gitignored): config.json, history.json, exam_state.json
├── static/
│   ├── index.html, app.js        # Teacher / Admin UI
│   ├── login.html                # Teacher PIN login screen
│   ├── student.html, student.js  # Student Exam Portal + PWA + proctoring hooks
│   ├── demo.html                 # Split-screen Admin + Student demo
│   ├── styles.css                # Shared responsive + print CSS
│   ├── manifest.webmanifest, sw.js, icon.svg
├── android-student-app/          # Gradle 9.1 / AGP 9.0.1 / Kotlin Compose Android project
│   └── app/src/main/kotlin/com/cbse10/studentexam/MainActivity.kt
├── tests/
│   └── test_all.py               # Automated integration suite (4 test cases)
├── screenshots/                  # Verified UI screenshots (01..07)
├── bin/                          # (gitignored) cloudflared.exe
├── dist/                         # (gitignored) cbse-student-exam.apk
├── saved_papers/                 # (gitignored) generated HTML + JSON papers
└── submissions/                  # (gitignored) uploaded student PDFs
```

---

## 3. Key API Endpoints

### Public / Student Endpoints
- `GET /student` — Student Portal UI
- `GET /download/cbse-student-exam.apk` (`GET` & `HEAD`) — Downloads compiled Android APK
- `GET /api/student/papers?student_id=...` — Lists published papers + session status
- `POST /api/student/open` — Starts/resumes `11100s` timer, returns sanitized paper + session
- `GET /api/student/session?paper_id=...&student_id=...` — Polls timer, reset count, publish & teacher-end status
- `POST /api/student/strike` — Records proctoring strike (`+1`, `1.5s` server debounce)
- `POST /api/student/submit` — Accepts JSON `{paper_id, student_id, student_name, filename, file_b64}` (`%PDF` validated)

### Teacher / Admin Endpoints (Requires `cbse_admin_session` cookie)
- `POST /api/admin/login` (`{pin}`) & `POST /api/admin/logout`
- `GET /api/status`, `GET /api/papers`, `GET /api/paper?id=...`, `GET /api/admin/sessions`, `GET /api/admin/share-info`
- `POST /api/generate` (`{subject: "math" | "science"}`)
- `POST /api/admin/publish` (`{paper_id, publish}`)
- `POST /api/admin/reset-timer` (`{paper_id, student_id, allow_resubmit}`)
- `POST /api/admin/reset-strikes` (`{paper_id, student_id}`)
- `POST /api/admin/end-session` (`{paper_id, student_id}`)
- `POST /api/admin/set-pin` (`{pin}`)
- `POST /api/admin/tunnel/start` & `POST /api/admin/tunnel/stop`

---

## 4. Common Commands (When Continuing Elsewhere)

- **Run Server (Local + Free Remote Tunnel):**
  ```bash
  python app.py --remote
  ```
- **Run Automated Tests:**
  ```bash
  python -m unittest discover -s tests -v
  ```
- **Rebuild Android APK (requires JDK 17+/23 + Android SDK platform-36 & build-tools 36.0.0):**
  ```powershell
  cd android-student-app
  .\gradlew.bat assembleDebug --no-daemon
  Copy-Item -Force .\app\build\outputs\apk\debug\app-debug.apk ..\dist\cbse-student-exam.apk
  ```
- **Publish Repo to GitHub:**
  - Open **GitHub Desktop** → `File -> Add local repository` → select project root → `Publish repository` (attach `dist/cbse-student-exam.apk` to GitHub Releases if distributing publicly).

---

## 5. Important Notes & Future Continuation Ideas

1. **Free Quick Tunnel URLs Rotate:** `trycloudflare.com` Quick Tunnel URLs change on every restart. If you later buy/use a free Cloudflare account + custom domain, you can switch to a **Named Tunnel** for a permanent URL.
2. **If Moving to Another Machine:** `bin/cloudflared.exe` and `dist/cbse-student-exam.apk` are `.gitignore`d. On a new PC, either download `cloudflared` from Cloudflare GitHub Releases into `bin/cloudflared.exe` (or install in PATH) and run `.\gradlew.bat assembleDebug` inside `android-student-app/`.
3. **Good Next Features to Build:**
   - Expand `data/math/` and `data/science/` JSON banks beyond 5 zero-repeat full papers (or add parametric numerical generators).
   - Auto-grade Section A (MCQs & Assertion-Reason) inside the Student Portal before PDF upload for subjective sections.
   - Generate a scannable **QR Code** in the Admin Share panel so students/teachers can scan the URL into the Android app instead of pasting.
   - Sign a release APK (`assembleRelease` with keystore) for Play Store / cleaner Android installs.
