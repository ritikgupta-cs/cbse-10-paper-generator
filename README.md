# CBSE Class 10 Question Paper Generator & Exam Portal

A zero-dependency Python + Web + Android Student APK system for **CBSE Class 10 Mathematics (Standard – Code 041)** and **Science (Code 086)** following the latest rationalized CBSE 2025–26 / 2026–27 exam blueprint.

## Features

- **Pre-Loaded Rationalized Question Bank (483 Curated Questions):**
  - **Mathematics Standard (041):** 228 questions across all 7 units (38 Qs, 80 Marks, Sections A–E with internal choices & case studies).
  - **Science (086):** 255 questions across Biology (30M), Chemistry (25M), and Physics (25M) (39 Qs, 80 Marks).
  - Sources include NCERT, NCERT Exemplar, RD Sharma, RS Aggarwal, Lakhmir Singh & Manjit Kaur, Oswaal, Educart, and CBSE PYQs (with deleted syllabus topics excluded).
- **Non-Repeating Paper Engine:** Tracks used questions in `data/history.json` so every click produces a unique full-length paper, saved locally as printable HTML + JSON under `saved_papers/`.
- **Separate Teacher/Admin & Student Portals:**
  - **Teacher Panel (`/admin`):** PIN-protected (`Default PIN: 2026`), publish/unpublish tests, start free remote internet access via Cloudflare Quick Tunnel, monitor live student timers & proctoring strikes, reset timers, force-end tests, view full reports (`Start`, `Submit`, `Time Taken`, `Strikes`), and view uploaded Answer Sheet PDFs.
  - **Student Portal (`/student`):** Shows only teacher-published tests (no book references or answer keys), auto-starts a server-synced **3 Hours 5 Minutes (`03:05:00`)** timer, enforces fullscreen with **Strike +1** detection on Back/Minimize/Tab-Switch/Fullscreen-Exit, and accepts Answer Sheet `.pdf` uploads via **Submit Now**.
  - **Split-Screen Demo (`/demo`):** View Admin and Student interfaces side by side.
- **Android Student APK (`android-student-app/`):** Native Kotlin/Compose WebView wrapper supporting remote URL connection, immersive fullscreen, Back/minimize strike reporting, and native Android PDF file upload.

## Quick Start (Windows / Python 3.10+)

```bash
python app.py --remote
```

- **Teacher Admin:** `http://127.0.0.1:8765/admin` (Default PIN: `2026`)
- **Student Portal:** `http://127.0.0.1:8765/student` (or share the generated LAN / `trycloudflare.com` `/student` URL)

> **Free Remote Tunnel:** Place `cloudflared.exe` inside `bin/cloudflared.exe` (or install `cloudflared` in PATH) to enable 1-click free remote access without any paid plan.

## Run Automated Tests

```bash
python -m unittest discover -s tests -v
```
