const AR_OPTIONS = [
  "(a) Both A and R are true and R is the correct explanation of A.",
  "(b) Both A and R are true but R is not the correct explanation of A.",
  "(c) A is true but R is false.",
  "(d) A is false but R is true.",
];

const state = {
  status: null,
  papers: [],
  sessions: [],
  filter: "all",
  activePaper: null,
  showAnswers: false,
  showSources: true,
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
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => el.classList.add("hidden"), 4500);
}

async function apiJson(url, options = {}) {
  const res = await fetch(url, options);
  if (res.status === 401) {
    window.location.reload();
    throw new Error("Teacher login required");
  }
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.error || "Request failed");
  }
  return data;
}

function renderStats(status) {
  state.status = status;
  document.getElementById("saved-dir-path").textContent = status.saved_dir;

  document.getElementById("math-total").textContent = status.math.total_questions;
  document.getElementById("math-unused").textContent = status.math.unused_questions;
  document.getElementById("math-count").textContent = status.math.papers_generated;
  document.getElementById("math-left").textContent = status.math.full_zero_repeat_papers_left;

  document.getElementById("sci-total").textContent = status.science.total_questions;
  document.getElementById("sci-unused").textContent = status.science.unused_questions;
  document.getElementById("sci-count").textContent = status.science.papers_generated;
  document.getElementById("sci-left").textContent = status.science.full_zero_repeat_papers_left;
}

function renderSavedList() {
  const container = document.getElementById("saved-list");
  const filtered = state.papers.filter(
    (p) => state.filter === "all" || p.subject === state.filter
  );

  if (!filtered.length) {
    container.innerHTML = `<p class="empty-hint">No saved papers in this view yet.</p>`;
    return;
  }

  container.innerHTML = filtered
    .map((p) => {
      const isActive = state.activePaper && state.activePaper.paper_id === p.paper_id;
      const badge = p.subject === "math" ? "Math (Std)" : "Science";
      const pubTag = p.is_published
        ? `<span class="mini-pill pub">Published</span>`
        : `<span class="mini-pill draft">Draft</span>`;
      return `
        <button class="saved-item ${isActive ? "active" : ""}" data-paper-id="${esc(p.paper_id)}" type="button">
          <div class="saved-item-top">
            <span>${esc(badge)} &bull; #${String(p.paper_number).padStart(3, "0")}</span>
            ${pubTag}
          </div>
          <div class="saved-item-meta">${esc(p.generated_at)} &bull; ${p.max_marks}M &bull; ${p.total_questions} Qs</div>
        </button>
      `;
    })
    .join("");

  container.querySelectorAll(".saved-item").forEach((btn) => {
    btn.addEventListener("click", () => loadPaper(btn.dataset.paperId));
  });
}

function renderSessionsTable() {
  const wrap = document.getElementById("sessions-container");
  if (!state.sessions.length) {
    wrap.innerHTML = `<p class="empty-hint">No student has opened a published paper yet. Publish a paper and open <code>/student</code> to test.</p>`;
    return;
  }

  const paperMap = Object.fromEntries(state.papers.map((p) => [p.paper_id, p]));
  const rows = state.sessions
    .map((s) => {
      const p = paperMap[s.paper_id];
      const paperTitle = p
        ? `${p.subject === "math" ? "Math (Std)" : "Science"} #${String(p.paper_number).padStart(3, "0")}`
        : s.paper_id;
      const statusLabel =
        s.status === "submitted"
          ? "Submitted"
          : s.status === "ended_by_teacher"
          ? "Ended by Teacher"
          : s.status === "expired"
          ? "Time Up"
          : "In Progress";
      const timerTxt = s.status === "submitted" || s.status === "ended_by_teacher" ? "Stopped" : formatHMS(s.remaining_seconds);
      const strikes = Number(s.strikes || 0);
      const strikeCls = strikes === 0 ? "zero" : strikes < 3 ? "warn" : "high";
      const logs = Array.isArray(s.strike_logs) ? s.strike_logs : [];
      const lastLog = logs.length ? logs[logs.length - 1] : null;
      const strikeDetail = lastLog
        ? `<div style="font-size:11px;color:#64748b;margin-top:2px;">Last: ${esc(lastLog.reason)} (${esc(lastLog.timestamp)})</div>`
        : "";
      const startedTxt = s.started_at_str || "—";
      const submittedTxt = s.submitted_at || "Not submitted yet";
      const timeTakenTxt = s.time_taken_str || formatHMS(s.time_taken_seconds || 0);
      const pdfCell = s.pdf_url
        ? `<a class="btn btn-ghost" style="padding:4px 10px;font-size:12px;" href="${esc(s.pdf_url)}" target="_blank" rel="noopener">View PDF (${esc(s.pdf_original_name || "answer.pdf")})</a>`
        : `<span style="color:#64748b;">Not uploaded</span>`;
      return `
        <tr>
          <td><strong>${esc(s.student_name)}</strong><br><span style="color:#64748b;font-size:11.5px;">ID: ${esc(s.student_id)}</span></td>
          <td>${esc(paperTitle)}</td>
          <td><span class="status-pill ${esc(s.status)}">${statusLabel}</span></td>
          <td>
            <div style="font-size:12px;"><strong>Start:</strong> ${esc(startedTxt)}</div>
            <div style="font-size:12px;"><strong>Submit:</strong> ${esc(submittedTxt)}</div>
            <div style="font-size:12px;color:#1d4ed8;"><strong>Time Taken:</strong> ${esc(timeTakenTxt)}</div>
            <div style="font-size:11.5px;color:#64748b;">Left: <code>${timerTxt}</code>${s.reset_count ? ` (Reset ×${s.reset_count})` : ""}</div>
          </td>
          <td><span class="strike-pill ${strikeCls}">${strikes} Strike${strikes === 1 ? "" : "s"}</span>${strikeDetail}</td>
          <td>${pdfCell}</td>
          <td>
            <div style="display:flex;gap:6px;flex-wrap:wrap;">
              <button class="btn btn-primary" style="padding:5px 10px;font-size:12px;" data-view-report="${esc(s.session_key)}" type="button">
                View Report
              </button>
              <button class="btn btn-warn" style="padding:5px 10px;font-size:12px;" data-reset-session="${esc(s.paper_id)}" data-student-id="${esc(s.student_id)}" type="button">
                Reset Timer
              </button>
              <button class="btn btn-ghost" style="padding:5px 10px;font-size:12px;" data-clear-strikes="${esc(s.paper_id)}" data-student-id="${esc(s.student_id)}" type="button">
                Clear Strikes
              </button>
              ${s.status === "in_progress" ? `<button class="btn btn-ghost" style="padding:5px 10px;font-size:12px;color:#b91c1c;border-color:#fca5a5;" data-end-session="${esc(s.paper_id)}" data-student-id="${esc(s.student_id)}" type="button">End Test</button>` : ""}
            </div>
          </td>
        </tr>
      `;
    })
    .join("");

  wrap.innerHTML = `
    <table class="sessions-table">
      <thead>
        <tr>
          <th>Student</th>
          <th>Published Paper</th>
          <th>Status</th>
          <th>Timing &amp; Duration</th>
          <th>Strikes</th>
          <th>Answer Sheet PDF</th>
          <th>Teacher Action</th>
        </tr>
      </thead>
      <tbody>${rows}</tbody>
    </table>
  `;

  wrap.querySelectorAll("[data-view-report]").forEach((btn) => {
    btn.addEventListener("click", () => openStudentReport(btn.dataset.viewReport));
  });
  wrap.querySelectorAll("[data-reset-session]").forEach((btn) => {
    btn.addEventListener("click", () =>
      resetStudentTimer(btn.dataset.resetSession, btn.dataset.studentId)
    );
  });
  wrap.querySelectorAll("[data-clear-strikes]").forEach((btn) => {
    btn.addEventListener("click", () =>
      clearStudentStrikes(btn.dataset.clearStrikes, btn.dataset.studentId)
    );
  });
  wrap.querySelectorAll("[data-end-session]").forEach((btn) => {
    btn.addEventListener("click", () =>
      endStudentSession(btn.dataset.endSession, btn.dataset.studentId)
    );
  });
}

function openStudentReport(sessionKey) {
  const s = state.sessions.find((item) => item.session_key === sessionKey);
  if (!s) return;
  const p = state.papers.find((item) => item.paper_id === s.paper_id);
  const paperTitle = p
    ? `${p.subject_name} (Code ${p.subject_code}) – Paper #${String(p.paper_number).padStart(3, "0")}`
    : s.paper_id;
  const logs = Array.isArray(s.strike_logs) ? s.strike_logs : [];
  const logHtml = logs.length
    ? `<ol style="margin:6px 0;padding-left:20px;">${logs
        .map((l) => `<li><strong>Strike #${l.strike}:</strong> ${esc(l.reason)} <span style="color:#64748b;">(${esc(l.timestamp)})</span></li>`)
        .join("")}</ol>`
    : `<p style="color:#065f46;margin:4px 0;">Zero proctoring strikes recorded.</p>`;

  const pdfHtml = s.pdf_url
    ? `<a class="btn btn-primary" href="${esc(s.pdf_url)}" target="_blank" rel="noopener">Open Answer Sheet PDF (${esc(s.pdf_original_name || "answer.pdf")})</a>`
    : `<span style="color:#64748b;">Answer Sheet PDF not submitted yet.</span>`;

  document.getElementById("report-body").innerHTML = `
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;padding:14px;margin-bottom:14px;">
      <div><span style="font-size:11.5px;color:#64748b;display:block;">Student Name &amp; ID</span><strong>${esc(s.student_name)} (${esc(s.student_id)})</strong></div>
      <div><span style="font-size:11.5px;color:#64748b;display:block;">Question Paper</span><strong>${esc(paperTitle)}</strong></div>
      <div><span style="font-size:11.5px;color:#64748b;display:block;">Test Started At</span><strong>${esc(s.started_at_str || "—")}</strong></div>
      <div><span style="font-size:11.5px;color:#64748b;display:block;">Test Submitted At</span><strong>${esc(s.submitted_at || "Not Submitted")}</strong></div>
      <div><span style="font-size:11.5px;color:#64748b;display:block;">Total Time Taken</span><strong style="color:#1d4ed8;">${esc(s.time_taken_str || "00h 00m 00s")}</strong></div>
      <div><span style="font-size:11.5px;color:#64748b;display:block;">Total Strikes</span><strong>${Number(s.strikes || 0)}</strong></div>
    </div>
    <h4 style="margin:0 0 6px;">Proctoring Strike History</h4>
    ${logHtml}
    <div style="margin-top:16px;padding-top:12px;border-top:1px solid #e2e8f0;">
      ${pdfHtml}
    </div>
  `;
  document.getElementById("report-dialog").showModal();
}

function renderQuestionBlock(qno, q, isOr = false) {
  const prefix = isOr ? `Q${qno} (OR).` : `Q${qno}.`;
  const src = `<span class="src-tag">[${esc(q.chapter)} &bull; ${esc(q.source)}]</span>`;

  if (q.type === "mcq") {
    const opts = q.options.map((o) => `<div>${esc(o)}</div>`).join("");
    return `
      <div class="q-block">
        <div class="q-top">
          <div class="q-text"><strong>${prefix}</strong> ${esc(q.question)} ${src}</div>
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
          <div class="q-text"><strong>${prefix}</strong> Assertion–Reason Question ${src}</div>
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
          <div class="q-text"><strong>${prefix} Case Study:</strong> ${src}</div>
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
        <div class="q-text"><strong>${prefix}</strong> ${esc(q.question)} ${src}</div>
        <div class="q-marks">[${q.marks}]</div>
      </div>
    </div>
  `;
}

function renderAnswerItem(qno, q, isOr = false) {
  const prefix = isOr ? `Q${qno} (OR)` : `Q${qno}`;
  if (q.type === "mcq" || q.type === "ar") {
    return `<div class="ans-item"><strong>${prefix}:</strong> ${esc(q.answer)}<br><em>Explanation:</em> ${esc(q.solution)}</div>`;
  }
  if (q.type === "case") {
    const parts = q.subquestions
      .map((sq) => {
        const orAns = sq.or_answer ? ` <strong>[OR:</strong> ${esc(sq.or_answer)}<strong>]</strong>` : "";
        return `${esc(sq.label)} ${esc(sq.answer)}${orAns}`;
      })
      .join(" | ");
    return `<div class="ans-item"><strong>${prefix}:</strong> ${parts}</div>`;
  }
  return `<div class="ans-item"><strong>${prefix}:</strong> ${esc(q.answer)}</div>`;
}

function updatePublishControls(paper) {
  const pubBadge = document.getElementById("publish-state-badge");
  const pubBtn = document.getElementById("btn-publish-toggle");
  const resetBtn = document.getElementById("btn-reset-paper-timer");

  if (paper.is_published) {
    pubBadge.textContent = "Published to Students";
    pubBadge.className = "pub-badge live";
    pubBtn.textContent = "Unpublish";
    pubBtn.classList.add("published");
    resetBtn.classList.remove("hidden");
  } else {
    pubBadge.textContent = "Draft (Hidden from Students)";
    pubBadge.className = "pub-badge draft";
    pubBtn.textContent = "Publish to Students";
    pubBtn.classList.remove("published");
    resetBtn.classList.add("hidden");
  }
}

function renderPaper(paper) {
  state.activePaper = paper;
  const toolbar = document.getElementById("viewer-toolbar");
  const container = document.getElementById("paper-container");
  toolbar.classList.remove("hidden");

  document.getElementById("active-file-badge").textContent = `Saved: ${paper.files.html_filename}`;
  document.getElementById("btn-open-html").href = `/saved/${encodeURIComponent(paper.subject)}/${encodeURIComponent(paper.files.html_filename)}`;
  updatePublishControls(paper);

  const warnEl = document.getElementById("recycle-warning");
  if (paper.recycled_questions_count > 0) {
    warnEl.textContent = `${paper.recycled_questions_count} slot(s) cycled from oldest papers`;
    warnEl.classList.remove("hidden");
  } else {
    warnEl.classList.add("hidden");
  }

  const headClass = paper.subject === "science" ? "section-head sci-head" : "section-head";
  const sectionsHtml = [];
  const answersHtml = [];

  for (const sec of paper.sections) {
    sectionsHtml.push(`<div class="${headClass}"><h3>${esc(sec.title)}</h3><p>${esc(sec.subtitle)}</p></div>`);
    answersHtml.push(`<h3 class="ans-sec">${esc(sec.title)}</h3>`);
    for (const item of sec.items) {
      sectionsHtml.push(renderQuestionBlock(item.qno, item.primary, false));
      answersHtml.push(renderAnswerItem(item.qno, item.primary, false));
      if (item.or_choice) {
        sectionsHtml.push(`<div class="or-divider"><span>OR</span></div>`);
        sectionsHtml.push(renderQuestionBlock(item.qno, item.or_choice, true));
        answersHtml.push(renderAnswerItem(item.qno, item.or_choice, true));
      }
    }
  }

  const instr = paper.general_instructions.map((l) => `<li>${esc(l)}</li>`).join("");
  container.classList.toggle("hide-sources", !state.showSources);

  container.innerHTML = `
    <div class="board-header">
      <h2>CBSE Class X Mock Board Examination</h2>
      <div class="sub">${esc(paper.subject_name)} (Subject Code: ${esc(paper.subject_code)}) &bull; Paper #${String(paper.paper_number).padStart(3, "0")}</div>
      <div class="meta-row">
        <span>Time Allowed: ${esc(paper.time_allowed)}</span>
        <span>Generated: ${esc(paper.generated_at)}</span>
        <span>Maximum Marks: ${paper.max_marks}</span>
      </div>
    </div>
    <div class="instructions">
      <h3>General Instructions:</h3>
      <ol>${instr}</ol>
    </div>
    ${sectionsHtml.join("")}
    <div id="answer-key-section" class="answer-key ${state.showAnswers ? "" : "hidden"}">
      <h2>Marking Scheme &amp; Detailed Solutions</h2>
      ${answersHtml.join("")}
    </div>
  `;

  renderSavedList();
}

async function refreshSessionsAndPapers() {
  const [papersRes, sessRes] = await Promise.all([
    apiJson("/api/papers"),
    apiJson("/api/admin/sessions"),
  ]);
  state.papers = papersRes.papers;
  state.sessions = sessRes.sessions;
  renderSavedList();
  renderSessionsTable();
}

async function generatePaper(subject) {
  const btn = document.getElementById(subject === "math" ? "btn-gen-math" : "btn-gen-science");
  const original = btn.textContent;
  btn.disabled = true;
  btn.textContent = "Generating Unique CBSE Paper...";
  try {
    const res = await apiJson("/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ subject }),
    });
    renderStats(res.status);
    await refreshSessionsAndPapers();
    state.showAnswers = false;
    document.getElementById("btn-toggle-answers").textContent = "Show Answer Key & Solutions";
    renderPaper(res.paper);
    showToast(`Generated & saved locally: ${res.paper.files.html_filename}. Click "Publish to Students" when ready.`);
  } catch (err) {
    showToast(`Error: ${err.message}`);
  } finally {
    btn.disabled = false;
    btn.textContent = original;
  }
}

async function loadPaper(paperId) {
  try {
    const paper = await apiJson(`/api/paper?id=${encodeURIComponent(paperId)}`);
    renderPaper(paper);
  } catch (err) {
    showToast(`Could not load paper: ${err.message}`);
  }
}

async function togglePublishActivePaper() {
  if (!state.activePaper) return;
  const nextState = !state.activePaper.is_published;
  try {
    const res = await apiJson("/api/admin/publish", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ paper_id: state.activePaper.paper_id, publish: nextState }),
    });
    state.activePaper.is_published = Boolean(res.publish.is_published);
    state.papers = res.papers;
    updatePublishControls(state.activePaper);
    await refreshSessionsAndPapers();
    showToast(
      nextState
        ? "Paper PUBLISHED! Now visible on the Student Portal (/student)."
        : "Paper unpublished and hidden from Student Portal."
    );
  } catch (err) {
    showToast(`Publish error: ${err.message}`);
  }
}

async function resetStudentTimer(paperId, studentId = null) {
  try {
    const res = await apiJson("/api/admin/reset-timer", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ paper_id: paperId, student_id: studentId, allow_resubmit: true }),
    });
    state.sessions = res.sessions;
    state.papers = res.papers;
    renderSessionsTable();
    const count = res.updated_sessions.length;
    showToast(
      count > 0
        ? `Timer reset to 03:05:00 for ${count} student session(s).`
        : "No active student session yet for this paper — timer will start fresh at 03:05:00 when student opens it."
    );
  } catch (err) {
    showToast(`Reset timer error: ${err.message}`);
  }
}

async function clearStudentStrikes(paperId, studentId = null) {
  try {
    const res = await apiJson("/api/admin/reset-strikes", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ paper_id: paperId, student_id: studentId }),
    });
    state.sessions = res.sessions;
    state.papers = res.papers;
    renderSessionsTable();
    showToast("Student strikes cleared to 0.");
  } catch (err) {
    showToast(`Clear strikes error: ${err.message}`);
  }
}

async function endStudentSession(paperId, studentId = null) {
  if (!confirm("End this student's active test right now? They will not be able to submit unless you reset their timer.")) {
    return;
  }
  try {
    const res = await apiJson("/api/admin/end-session", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ paper_id: paperId, student_id: studentId }),
    });
    state.sessions = res.sessions;
    state.papers = res.papers;
    renderSessionsTable();
    showToast("Student test ended & locked by Teacher.");
  } catch (err) {
    showToast(`End test error: ${err.message}`);
  }
}

async function resetPool(subject) {
  const label = subject === "math" ? "Mathematics (Standard)" : "Science";
  if (!confirm(`Reset the used-questions tracker for ${label}? Previously generated saved files will remain on disk.`)) {
    return;
  }
  const res = await apiJson("/api/reset-history", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ subject }),
  });
  renderStats(res.status);
  showToast(`${label} question pool reset. Fresh cycle ready!`);
}

function renderSyllabusModal() {
  if (!state.status) return;
  const syl = state.status.syllabus;
  const renderSubj = (s) => `
    <div class="syl-card">
      <h3>${esc(s.name)} (Code ${esc(s.code)})</h3>
      <p><strong>Pattern:</strong> ${s.total_questions} Qs | ${s.max_marks} Marks | ${esc(s.duration)}</p>
      <h4>Embedded Reference Books</h4>
      <ul>${s.reference_books.map((b) => `<li>${esc(b)}</li>`).join("")}</ul>
      <h4>Latest CBSE Units &amp; Chapters</h4>
      <ul>${s.units.map((u) => `<li><strong>Unit ${esc(u.unit)} (${u.marks}M):</strong> ${esc(u.name)} &mdash; ${esc(u.chapters.join(", "))}</li>`).join("")}</ul>
      <h4>Excluded Deleted Topics</h4>
      <ul>${s.excluded_deleted_topics.map((d) => `<li>${esc(d)}</li>`).join("")}</ul>
    </div>
  `;
  document.getElementById("syllabus-body").innerHTML = `
    <p><strong>Session:</strong> ${esc(syl.session)}</p>
    <div class="syl-grid">
      ${renderSubj(syl.subjects.math)}
      ${renderSubj(syl.subjects.science)}
    </div>
  `;
}

function renderShareInfo(info) {
  state.shareInfo = info;
  const urlEl = document.getElementById("lan-student-url");
  const urlLabelEl = document.getElementById("student-url-label");
  const pinEl = document.getElementById("pin-display");
  const apkBtn = document.getElementById("btn-download-apk");
  const remoteRow = document.getElementById("remote-url-row");
  const remoteStu = document.getElementById("remote-student-url");
  const remoteAdm = document.getElementById("remote-admin-url");
  const tunnelBtn = document.getElementById("btn-tunnel-toggle");
  const syncRow = document.getElementById("cloud-sync-row");
  const syncBtn = document.getElementById("btn-cloud-sync");

  const isLocalHost =
    window.location.hostname === "127.0.0.1" || window.location.hostname === "localhost";
  const isCloudHost = Boolean(info.is_render) || !isLocalHost;

  if (urlLabelEl) {
    urlLabelEl.textContent = isCloudHost ? "Live Student Link:" : "Same Wi-Fi Link:";
  }
  if (urlEl) {
    urlEl.textContent = isCloudHost ? `${window.location.origin}/student` : info.lan_student_url;
  }
  if (pinEl) pinEl.textContent = info.teacher_pin;
  if (apkBtn) {
    apkBtn.classList.toggle("hidden", !info.apk_available);
  }
  if (tunnelBtn) {
    tunnelBtn.classList.toggle("hidden", Boolean(info.is_render));
  }
  if (info.remote_student_url) {
    if (remoteRow) remoteRow.classList.remove("hidden");
    if (remoteStu) remoteStu.textContent = info.remote_student_url;
    if (remoteAdm) remoteAdm.textContent = info.remote_admin_url;
    if (tunnelBtn) tunnelBtn.textContent = "Stop Remote Internet Link";
  } else {
    if (remoteRow) remoteRow.classList.add("hidden");
    if (tunnelBtn) tunnelBtn.textContent = "Start Free Remote Internet Link";
  }

  const cloud = info.cloud_sync;
  if (syncBtn) {
    syncBtn.classList.toggle("hidden", !(cloud && cloud.enabled));
  }
  if (syncRow && cloud) {
    if (cloud.enabled && !cloud.last_error) {
      const ts = cloud.last_sync_at ? ` &bull; Last sync: ${esc(cloud.last_sync_at)}` : "";
      syncRow.innerHTML = `<span class="mini-pill pub">Cloud Sync Active</span> Permanent GitHub storage (<code>${esc(cloud.repo)}</code>) &bull; ${cloud.synced_files_count} files synced${ts}`;
    } else if (cloud.enabled && cloud.last_error) {
      syncRow.innerHTML = `<span class="mini-pill warn">Cloud Sync Error</span> ${esc(cloud.last_error)}`;
    } else if (cloud.is_render) {
      syncRow.innerHTML = `<span class="mini-pill warn">Temporary Render Disk</span> Uploads reset when Render sleeps! Set <code>PERSIST_GITHUB_REPO</code> &amp; <code>PERSIST_GITHUB_TOKEN</code> in Render Environment Variables to fix permanently.`;
    } else {
      syncRow.innerHTML = `<span class="mini-pill draft">Local Disk Storage</span> Saved directly on this PC.`;
    }
  }
}

async function init() {
  const [status, papersRes, sessRes, shareRes] = await Promise.all([
    apiJson("/api/status"),
    apiJson("/api/papers"),
    apiJson("/api/admin/sessions"),
    apiJson("/api/admin/share-info"),
  ]);
  renderStats(status);
  renderShareInfo(shareRes);
  state.papers = papersRes.papers;
  state.sessions = sessRes.sessions;
  renderSavedList();
  renderSessionsTable();

  document.getElementById("btn-tunnel-toggle").addEventListener("click", async (e) => {
    const btn = e.target;
    const isRunning = Boolean(state.shareInfo?.remote_student_url);
    btn.disabled = true;
    btn.textContent = isRunning ? "Stopping..." : "Starting Free Cloudflare Link...";
    try {
      const endpoint = isRunning ? "/api/admin/tunnel/stop" : "/api/admin/tunnel/start";
      const res = await apiJson(endpoint, { method: "POST" });
      renderShareInfo(res.share_info);
      showToast(
        res.share_info.remote_student_url
          ? `Live Free Remote Link Ready: ${res.share_info.remote_student_url}`
          : res.tunnel?.error
          ? `Tunnel error: ${res.tunnel.error}`
          : "Remote internet tunnel stopped."
      );
    } catch (err) {
      showToast(`Tunnel error: ${err.message}`);
    } finally {
      btn.disabled = false;
      renderShareInfo(state.shareInfo);
    }
  });

  document.getElementById("btn-copy-student-link").addEventListener("click", async () => {
    const isLocalHost =
      window.location.hostname === "127.0.0.1" || window.location.hostname === "localhost";
    const link =
      state.shareInfo?.remote_student_url ||
      (!isLocalHost || state.shareInfo?.is_render
        ? `${window.location.origin}/student`
        : state.shareInfo?.lan_student_url) ||
      `${window.location.origin}/student`;
    try {
      await navigator.clipboard.writeText(link);
      showToast(`Copied Student Link: ${link}`);
    } catch {
      prompt("Copy this Student Exam Link:", link);
    }
  });

  const syncBtn = document.getElementById("btn-cloud-sync");
  if (syncBtn) {
    syncBtn.addEventListener("click", async () => {
      syncBtn.disabled = true;
      syncBtn.textContent = "Syncing...";
      try {
        const res = await apiJson("/api/admin/cloud-sync", { method: "POST" });
        renderStats(res.status);
        renderShareInfo(res.share_info);
        state.papers = res.papers;
        state.sessions = res.sessions;
        renderSavedList();
        renderSessionsTable();
        showToast(
          res.cloud_sync?.last_error
            ? `Cloud sync warning: ${res.cloud_sync.last_error}`
            : `Cloud sync complete (${res.cloud_sync?.synced_files_count || 0} files synced).`
        );
      } catch (err) {
        showToast(`Cloud sync error: ${err.message}`);
      } finally {
        syncBtn.disabled = false;
        syncBtn.textContent = "Sync Cloud Now";
      }
    });
  }

  document.getElementById("btn-change-pin").addEventListener("click", async () => {
    const newPin = prompt("Enter new Teacher Access PIN (4–20 characters):", state.shareInfo?.teacher_pin || "2026");
    if (!newPin) return;
    try {
      const res = await apiJson("/api/admin/set-pin", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pin: newPin }),
      });
      renderShareInfo(res.share_info);
      showToast(`Teacher PIN updated to ${res.teacher_pin}`);
    } catch (err) {
      showToast(`Error: ${err.message}`);
    }
  });

  document.getElementById("btn-logout").addEventListener("click", async () => {
    await fetch("/api/admin/logout", { method: "POST" });
    window.location.reload();
  });

  document.getElementById("btn-gen-math").addEventListener("click", () => generatePaper("math"));
  document.getElementById("btn-gen-science").addEventListener("click", () => generatePaper("science"));
  document.getElementById("btn-publish-toggle").addEventListener("click", togglePublishActivePaper);
  document.getElementById("btn-reset-paper-timer").addEventListener("click", () => {
    if (state.activePaper) resetStudentTimer(state.activePaper.paper_id, null);
  });
  document.getElementById("btn-refresh-sessions").addEventListener("click", refreshSessionsAndPapers);

  document.querySelectorAll("[data-reset]").forEach((btn) => {
    btn.addEventListener("click", () => resetPool(btn.dataset.reset));
  });

  document.querySelectorAll(".filter-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".filter-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.filter = btn.dataset.filter;
      renderSavedList();
    });
  });

  document.getElementById("btn-toggle-answers").addEventListener("click", (e) => {
    state.showAnswers = !state.showAnswers;
    const sec = document.getElementById("answer-key-section");
    if (sec) sec.classList.toggle("hidden", !state.showAnswers);
    e.target.textContent = state.showAnswers ? "Hide Answer Key & Solutions" : "Show Answer Key & Solutions";
  });

  document.getElementById("btn-toggle-sources").addEventListener("click", (e) => {
    state.showSources = !state.showSources;
    document.getElementById("paper-container").classList.toggle("hide-sources", !state.showSources);
    e.target.textContent = state.showSources ? "Hide Book Tags" : "Show Book Tags";
  });

  document.getElementById("btn-print").addEventListener("click", () => window.print());

  document.getElementById("btn-open-folder").addEventListener("click", async () => {
    try {
      const res = await apiJson("/api/open-folder", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      });
      showToast(`Opened local folder: ${res.opened}`);
    } catch (err) {
      showToast(`Folder path: ${state.status?.saved_dir || "saved_papers/"}`);
    }
  });

  const dialog = document.getElementById("syllabus-dialog");
  document.getElementById("btn-syllabus").addEventListener("click", () => {
    renderSyllabusModal();
    dialog.showModal();
  });
  document.getElementById("btn-close-syllabus").addEventListener("click", () => dialog.close());
  const reportDlg = document.getElementById("report-dialog");
  document.getElementById("btn-close-report").addEventListener("click", () => reportDlg.close());

  // Live poll every 3 seconds so Admin sees student start, timer, strikes & PDF submissions + tunnel URL
  setInterval(() => {
    refreshSessionsAndPapers().catch(() => {});
    if (!state.shareInfo?.remote_student_url) {
      apiJson("/api/admin/share-info").then(renderShareInfo).catch(() => {});
    }
  }, 3000);
}

init().catch((err) => showToast(`Initialization error: ${err.message}`));
