const AR_OPTIONS = [
  "(a) Both A and R are true and R is the correct explanation of A.",
  "(b) Both A and R are true but R is not the correct explanation of A.",
  "(c) A is true but R is false.",
  "(d) A is false but R is true.",
];

const stuState = {
  studentId: localStorage.getItem("cbse_student_id") || "STU-01",
  studentName: localStorage.getItem("cbse_student_name") || "Aarav Sharma",
  publishedPapers: [],
  activePaper: null,
  session: null,
  remainingSeconds: 0,
  deadlineMs: null,
  tickTimer: null,
  wasInFullscreen: false,
  suppressStrikes: false,
  lastStrikeClientMs: 0,
};

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function formatHMS(totalSec) {
  const sec = Math.max(0, Math.floor(totalSec || 0));
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  return [h, m, s].map((v) => String(v).padStart(2, "0")).join(":");
}

function showToast(msg) {
  const el = document.getElementById("stu-toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => el.classList.add("hidden"), 4500);
}

async function apiJson(url, options = {}) {
  const res = await fetch(url, options);
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.error || "Request failed");
  }
  return data;
}

function renderPublishedList() {
  const grid = document.getElementById("published-grid");
  if (!stuState.publishedPapers.length) {
    grid.innerHTML = `<p class="empty-hint">No test has been published by the Teacher yet. Please check back or click Refresh.</p>`;
    return;
  }

  grid.innerHTML = stuState.publishedPapers
    .map((p) => {
      const sess = p.session;
      let statusBadge = `<span class="status-pill in_progress" style="background:#f1f5f9;color:#334155;">Not Started (03:05:00)</span>`;
      let btnLabel = "Start Test";

      if (sess) {
        if (sess.status === "submitted") {
          statusBadge = `<span class="status-pill submitted">Submitted</span>`;
          btnLabel = "View Submitted Test";
        } else if (sess.status === "ended_by_teacher") {
          statusBadge = `<span class="status-pill ended_by_teacher">Ended by Teacher</span>`;
          btnLabel = "View Test";
        } else if (sess.status === "expired") {
          statusBadge = `<span class="status-pill expired">Time Up</span>`;
          btnLabel = "View Test";
        } else {
          statusBadge = `<span class="status-pill in_progress">In Progress (${formatHMS(sess.remaining_seconds)})</span>`;
          btnLabel = "Resume Test";
        }
      }

      const isActive = stuState.activePaper && stuState.activePaper.paper_id === p.paper_id;
      const pillClass = p.subject === "math" ? "math-pill" : "sci-pill";

      return `
        <article class="pub-paper-card ${isActive ? "active" : ""}">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
            <span class="code-pill ${pillClass}" style="margin:0;">Code ${esc(p.subject_code)}</span>
            ${statusBadge}
          </div>
          <h3>${esc(p.subject_name)} &ndash; Paper #${String(p.paper_number).padStart(3, "0")}</h3>
          <div class="pub-paper-meta">
            ${p.total_questions} Questions &bull; ${p.max_marks} Marks &bull; Duration: 3 hrs 5 min<br />
            Published: ${esc(p.published_at || "Just now")}
          </div>
          <button class="btn btn-primary" data-open-paper="${esc(p.paper_id)}" type="button">${btnLabel}</button>
        </article>
      `;
    })
    .join("");

  grid.querySelectorAll("[data-open-paper]").forEach((btn) => {
    btn.addEventListener("click", () => openStudentPaper(btn.dataset.openPaper));
  });
}

function renderStudentQuestion(qno, q, isOr = false) {
  const prefix = isOr ? `Q${qno} (OR).` : `Q${qno}.`;

  if (q.type === "mcq") {
    const opts = q.options.map((o) => `<div>${esc(o)}</div>`).join("");
    return `
      <div class="q-block">
        <div class="q-top">
          <div class="q-text"><strong>${prefix}</strong> ${esc(q.question)}</div>
          <div class="q-marks">[1]</div>
        </div>
        <div class="opts">${opts}</div>
      </div>
    `;
  }

  if (q.type === "ar") {
    const opts = AR_OPTIONS.map((o) => `<div>${esc(o)}</div>`).join("");
    return `
      <div class="q-block">
        <div class="q-top">
          <div class="q-text"><strong>${prefix}</strong> Assertion&ndash;Reason Question</div>
          <div class="q-marks">[1]</div>
        </div>
        <div class="ar-box">
          <strong>Assertion (A):</strong> ${esc(q.assertion)}<br />
          <strong>Reason (R):</strong> ${esc(q.reason)}
        </div>
        <div class="ar-opts">${opts}</div>
      </div>
    `;
  }

  if (q.type === "case") {
    const subs = q.subquestions
      .map((sq) => {
        const orLine = sq.or_text
          ? `<div style="margin-left:18px;"><strong>OR</strong> ${esc(sq.or_text)}</div>`
          : "";
        return `<div class="subq"><strong>${esc(sq.label)}</strong> ${esc(sq.text)} <em>[${sq.marks}M]</em>${orLine}</div>`;
      })
      .join("");
    return `
      <div class="q-block">
        <div class="q-top">
          <div class="q-text"><strong>${prefix} Case Study:</strong></div>
          <div class="q-marks">[4]</div>
        </div>
        <div class="case-passage">${esc(q.passage)}</div>
        ${subs}
      </div>
    `;
  }

  return `
    <div class="q-block">
      <div class="q-top">
        <div class="q-text"><strong>${prefix}</strong> ${esc(q.question)}</div>
        <div class="q-marks">[${q.marks}]</div>
      </div>
    </div>
  `;
}

function renderStudentPaper(paper) {
  const container = document.getElementById("student-paper-container");
  const headClass = paper.subject === "science" ? "section-head sci-head" : "section-head";
  const sectionsHtml = [];

  for (const sec of paper.sections) {
    sectionsHtml.push(`<div class="${headClass}"><h3>${esc(sec.title)}</h3><p>${esc(sec.subtitle)}</p></div>`);
    for (const item of sec.items) {
      sectionsHtml.push(renderStudentQuestion(item.qno, item.primary, false));
      if (item.or_choice) {
        sectionsHtml.push(`<div class="or-divider"><span>OR</span></div>`);
        sectionsHtml.push(renderStudentQuestion(item.qno, item.or_choice, true));
      }
    }
  }

  const instr = paper.general_instructions.map((l) => `<li>${esc(l)}</li>`).join("");
  container.innerHTML = `
    <div class="board-header">
      <h2>CBSE Class X Examination</h2>
      <div class="sub">${esc(paper.subject_name)} (Subject Code: ${esc(paper.subject_code)}) &bull; Test #${String(paper.paper_number).padStart(3, "0")}</div>
      <div class="meta-row">
        <span>Time Allowed: 3 Hours 5 Minutes</span>
        <span>Candidate: ${esc(stuState.studentName)} (${esc(stuState.studentId)})</span>
        <span>Maximum Marks: ${paper.max_marks}</span>
      </div>
    </div>
    <div class="instructions">
      <h3>General Instructions:</h3>
      <ol>${instr}</ol>
    </div>
    ${sectionsHtml.join("")}
  `;
}

function updateTimerAndStatusUI() {
  const sess = stuState.session;
  if (!sess) return;

  const digitsEl = document.getElementById("timer-digits");
  const pillEl = document.getElementById("stu-status-pill");
  const strikesEl = document.getElementById("stu-strikes-pill");
  const submitBtn = document.getElementById("btn-submit-now");
  const fsBtn = document.getElementById("btn-fullscreen");
  const subBanner = document.getElementById("submitted-banner");
  const expBanner = document.getElementById("expired-banner");

  const strikes = Number(sess.strikes || 0);
  if (strikesEl) {
    strikesEl.textContent = `Strikes: ${strikes}`;
    strikesEl.className = strikes === 0 ? "strike-pill zero" : strikes < 3 ? "strike-pill warn" : "strike-pill high";
  }

  digitsEl.textContent = formatHMS(stuState.remainingSeconds);
  digitsEl.classList.remove("warn", "danger");

  if (sess.status === "submitted") {
    pillEl.textContent = "Submitted";
    pillEl.className = "status-pill submitted";
    submitBtn.disabled = true;
    submitBtn.textContent = "Submitted";
    if (fsBtn) fsBtn.classList.add("hidden");
    subBanner.classList.remove("hidden");
    expBanner.classList.add("hidden");
    document.getElementById("submitted-details").textContent =
      `File: ${sess.pdf_original_name || sess.pdf_filename} | Submitted at: ${sess.submitted_at} | Total Strikes: ${strikes}`;
    return;
  }

  if (fsBtn) fsBtn.classList.remove("hidden");

  if (sess.status === "ended_by_teacher") {
    digitsEl.classList.add("danger");
    pillEl.textContent = "Ended by Teacher";
    pillEl.className = "status-pill ended_by_teacher";
    submitBtn.disabled = true;
    submitBtn.textContent = "Ended by Teacher";
    if (fsBtn) fsBtn.classList.add("hidden");
    subBanner.classList.add("hidden");
    expBanner.innerHTML = `<strong>Test Ended by Teacher</strong> &mdash; Your teacher has stopped this exam session. Ask your teacher if a timer reset is needed.`;
    expBanner.classList.remove("hidden");
    return;
  }

  if (stuState.remainingSeconds <= 0 || sess.status === "expired") {
    stuState.remainingSeconds = 0;
    digitsEl.textContent = "00:00:00";
    digitsEl.classList.add("danger");
    pillEl.textContent = "Time Up";
    pillEl.className = "status-pill expired";
    submitBtn.disabled = true;
    submitBtn.textContent = "Time Over";
    subBanner.classList.add("hidden");
    expBanner.innerHTML = `<strong>Time Over (00:00:00)</strong> &mdash; Your 3 hours 5 minutes timer has ended. Ask your teacher to reset your timer if you need more time to submit.`;
    expBanner.classList.remove("hidden");
    return;
  }

  if (stuState.remainingSeconds <= 300) {
    digitsEl.classList.add("danger");
  } else if (stuState.remainingSeconds <= 900) {
    digitsEl.classList.add("warn");
  }

  pillEl.textContent = "In Progress";
  pillEl.className = "status-pill in_progress";
  submitBtn.disabled = false;
  submitBtn.textContent = "Submit Now";
  subBanner.classList.add("hidden");
  expBanner.classList.add("hidden");
}

function syncDeadlineFromRemaining(remSec) {
  stuState.remainingSeconds = Math.max(0, Math.floor(remSec || 0));
  stuState.deadlineMs = Date.now() + stuState.remainingSeconds * 1000;
}

function startLocalCountdown() {
  clearInterval(stuState.tickTimer);
  stuState.tickTimer = setInterval(() => {
    if (!stuState.session || stuState.session.status === "submitted") return;
    if (stuState.deadlineMs !== null) {
      stuState.remainingSeconds = Math.max(0, Math.round((stuState.deadlineMs - Date.now()) / 1000));
    }
    updateTimerAndStatusUI();
  }, 1000);
}

function isExamActive() {
  return Boolean(
    stuState.activePaper &&
    stuState.session &&
    stuState.session.status === "in_progress" &&
    !document.getElementById("exam-area").classList.contains("hidden")
  );
}

// Native Android APK bridge hooks
window.isExamCurrentlyActive = isExamActive;
window.recordAndroidProctoringStrike = (reason) => {
  recordProctoringStrike(reason || "Minimized / Switched App");
};
window.onAndroidBackPressed = () => {
  if (isExamActive()) {
    recordProctoringStrike("Pressed Back Button");
    return "stay";
  }
  return "allow";
};

async function enterExamFullscreen() {
  if (!document.documentElement.requestFullscreen) return;
  try {
    if (!document.fullscreenElement) {
      await document.documentElement.requestFullscreen();
    }
    stuState.wasInFullscreen = true;
  } catch {
    // Browser may block fullscreen if not triggered by direct gesture or restricted iframe
  }
}

async function exitExamFullscreen() {
  stuState.wasInFullscreen = false;
  if (document.fullscreenElement && document.exitFullscreen) {
    try {
      await document.exitFullscreen();
    } catch {
      // ignore
    }
  }
}

async function recordProctoringStrike(reason) {
  if (!isExamActive() || stuState.suppressStrikes) return;
  const now = Date.now();
  if (now - stuState.lastStrikeClientMs < 2000) return;
  stuState.lastStrikeClientMs = now;

  try {
    const res = await apiJson("/api/student/strike", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        paper_id: stuState.activePaper.paper_id,
        student_id: stuState.studentId,
        reason,
      }),
    });
    stuState.session = res.session;
    updateTimerAndStatusUI();

    const dlg = document.getElementById("strike-dialog");
    document.getElementById("strike-dialog-msg").textContent =
      `Strike +1 Recorded: ${reason}. Stay in fullscreen and do not switch windows or press Back.`;
    document.getElementById("strike-dialog-count").textContent = String(res.session.strikes || 1);
    if (!dlg.open) {
      dlg.showModal();
    }
    await loadPublishedPapers();
  } catch {
    // ignore transient error
  }
}

async function openStudentPaper(paperId) {
  try {
    const res = await apiJson("/api/student/open", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        paper_id: paperId,
        student_id: stuState.studentId,
        student_name: stuState.studentName,
      }),
    });
    stuState.activePaper = res.paper;
    stuState.session = res.session;
    syncDeadlineFromRemaining(res.session.remaining_seconds);

    document.getElementById("exam-title").textContent =
      `${res.paper.subject_name} (Code ${res.paper.subject_code}) – Test #${String(res.paper.paper_number).padStart(3, "0")}`;
    document.getElementById("exam-submeta").textContent =
      `${res.paper.total_questions} Questions • ${res.paper.max_marks} Marks • Candidate: ${stuState.studentName} (${stuState.studentId})`;

    document.getElementById("exam-area").classList.remove("hidden");
    renderStudentPaper(res.paper);
    updateTimerAndStatusUI();
    startLocalCountdown();

    if (res.session.status === "in_progress") {
      try {
        history.pushState({ examActive: true, paperId }, "");
      } catch {
        // ignore
      }
      await enterExamFullscreen();
    }

    await loadPublishedPapers();
  } catch (err) {
    showToast(`Cannot open paper: ${err.message}`);
  }
}

async function syncActiveSession() {
  if (!stuState.activePaper) return;
  try {
    const res = await apiJson(
      `/api/student/session?paper_id=${encodeURIComponent(stuState.activePaper.paper_id)}&student_id=${encodeURIComponent(stuState.studentId)}`
    );
    if (!res.is_published || !res.session) {
      showToast(
        !res.is_published
          ? "Teacher has unpublished this paper."
          : "Test reset — click Start Test when ready."
      );
      clearInterval(stuState.tickTimer);
      stuState.deadlineMs = null;
      stuState.activePaper = null;
      stuState.session = null;
      stuState.suppressStrikes = true;
      await exitExamFullscreen();
      document.getElementById("exam-area").classList.add("hidden");
      setTimeout(() => { stuState.suppressStrikes = false; }, 300);
      await loadPublishedPapers();
      return;
    }
    const prevReset = stuState.session?.reset_count ?? 0;
    stuState.session = res.session;
    syncDeadlineFromRemaining(res.session.remaining_seconds);
    if ((res.session.reset_count ?? 0) > prevReset) {
      showToast("Teacher reset your timer to 03:05:00!");
      await loadPublishedPapers();
    }
    updateTimerAndStatusUI();
  } catch {
    // ignore transient poll error
  }
}

async function loadPublishedPapers() {
  const data = await apiJson(
    `/api/student/papers?student_id=${encodeURIComponent(stuState.studentId)}`
  );
  stuState.publishedPapers = data.papers;
  renderPublishedList();
}

function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(new Error("Failed to read PDF file."));
    reader.readAsDataURL(file);
  });
}

async function handlePdfSubmit(e) {
  e.preventDefault();
  const fileInput = document.getElementById("inp-pdf-file");
  const errEl = document.getElementById("upload-error");
  const confirmBtn = document.getElementById("btn-confirm-upload");
  errEl.classList.add("hidden");

  const file = fileInput.files[0];
  if (!file) {
    errEl.textContent = "Please choose a PDF file to upload.";
    errEl.classList.remove("hidden");
    return;
  }
  if (!file.name.toLowerCase().endsWith(".pdf")) {
    errEl.textContent = "Only .pdf files are accepted.";
    errEl.classList.remove("hidden");
    return;
  }

  confirmBtn.disabled = true;
  confirmBtn.textContent = "Uploading...";
  try {
    const b64 = await fileToBase64(file);
    const res = await apiJson("/api/student/submit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        paper_id: stuState.activePaper.paper_id,
        student_id: stuState.studentId,
        student_name: stuState.studentName,
        filename: file.name,
        file_b64: b64,
      }),
    });
    stuState.session = res.session;
    syncDeadlineFromRemaining(res.session.remaining_seconds);
    updateTimerAndStatusUI();
    document.getElementById("upload-dialog").close();
    setTimeout(() => { stuState.suppressStrikes = false; }, 400);
    await exitExamFullscreen();
    fileInput.value = "";
    document.getElementById("selected-pdf-info").textContent = "";
    await loadPublishedPapers();
    showToast("Answer Sheet PDF uploaded! Status: Submitted.");
  } catch (err) {
    errEl.textContent = err.message;
    errEl.classList.remove("hidden");
  } finally {
    confirmBtn.disabled = false;
    confirmBtn.textContent = "Upload & Submit Answer Sheet";
  }
}

async function init() {
  const idInput = document.getElementById("inp-student-id");
  const nameInput = document.getElementById("inp-student-name");
  idInput.value = stuState.studentId;
  nameInput.value = stuState.studentName;

  document.getElementById("btn-apply-student").addEventListener("click", async () => {
    stuState.studentId = idInput.value.trim() || "STU-01";
    stuState.studentName = nameInput.value.trim() || "Candidate";
    localStorage.setItem("cbse_student_id", stuState.studentId);
    localStorage.setItem("cbse_student_name", stuState.studentName);
    stuState.activePaper = null;
    stuState.session = null;
    document.getElementById("exam-area").classList.add("hidden");
    await loadPublishedPapers();
    showToast(`Loaded tests for ${stuState.studentName} (${stuState.studentId})`);
  });

  document.getElementById("btn-refresh-published").addEventListener("click", loadPublishedPapers);

  // PWA Service Worker & Install App Prompt
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }
  let deferredInstallPrompt = null;
  const installBtn = document.getElementById("btn-install-app");
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    deferredInstallPrompt = e;
    if (installBtn) installBtn.classList.remove("hidden");
  });
  if (installBtn) {
    installBtn.addEventListener("click", async () => {
      if (!deferredInstallPrompt) return;
      deferredInstallPrompt.prompt();
      await deferredInstallPrompt.userChoice;
      deferredInstallPrompt = null;
      installBtn.classList.add("hidden");
    });
  }

  document.getElementById("btn-back-list").addEventListener("click", async () => {
    stuState.suppressStrikes = true;
    await exitExamFullscreen();
    document.getElementById("exam-area").classList.add("hidden");
    setTimeout(() => { stuState.suppressStrikes = false; }, 300);
    loadPublishedPapers();
  });

  document.getElementById("btn-fullscreen").addEventListener("click", () => {
    enterExamFullscreen();
  });

  document.getElementById("btn-reenter-fullscreen").addEventListener("click", async () => {
    document.getElementById("strike-dialog").close();
    await enterExamFullscreen();
  });

  const uploadDialog = document.getElementById("upload-dialog");
  document.getElementById("btn-submit-now").addEventListener("click", () => {
    stuState.suppressStrikes = true;
    document.getElementById("upload-error").classList.add("hidden");
    uploadDialog.showModal();
  });
  const closeUpload = () => {
    uploadDialog.close();
    setTimeout(() => { stuState.suppressStrikes = false; }, 400);
    if (isExamActive()) enterExamFullscreen();
  };
  document.getElementById("btn-close-upload").addEventListener("click", closeUpload);
  document.getElementById("btn-cancel-upload").addEventListener("click", closeUpload);

  document.getElementById("inp-pdf-file").addEventListener("change", (e) => {
    const f = e.target.files[0];
    document.getElementById("selected-pdf-info").textContent = f
      ? `Selected: ${f.name} (${(f.size / 1024).toFixed(1)} KB)`
      : "";
  });

  document.getElementById("upload-form").addEventListener("submit", handlePdfSubmit);

  await loadPublishedPapers();

  // Auto-poll every 3s for newly published tests, teacher timer resets, and force-end
  setInterval(() => {
    loadPublishedPapers().catch(() => {});
    syncActiveSession().catch(() => {});
  }, 3000);

  // Fullscreen exit detection
  document.addEventListener("fullscreenchange", () => {
    if (document.fullscreenElement) {
      stuState.wasInFullscreen = true;
      return;
    }
    if (stuState.wasInFullscreen && isExamActive() && !stuState.suppressStrikes) {
      stuState.wasInFullscreen = false;
      recordProctoringStrike("Exited Fullscreen");
    }
  });

  // Tab switch / minimize detection + instant timer resync on return
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      recordProctoringStrike("Minimized or Switched Tab");
    } else {
      syncActiveSession().catch(() => {});
    }
  });

  // Window switch / focus loss detection
  window.addEventListener("blur", () => {
    recordProctoringStrike("Switched Window / Lost Focus");
  });

  window.addEventListener("focus", () => {
    syncActiveSession().catch(() => {});
  });

  // Browser Back button detection
  window.addEventListener("popstate", () => {
    if (isExamActive()) {
      try {
        history.pushState({ examActive: true }, "");
      } catch {
        // ignore
      }
      recordProctoringStrike("Pressed Back Button");
    }
  });
}

init().catch((err) => showToast(`Error: ${err.message}`));
