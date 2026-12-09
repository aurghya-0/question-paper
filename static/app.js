"use strict";

// ---------- helpers ----------

const BN_DIGITS = "০১২৩৪৫৬৭৮৯";
const bn = (x) => String(x).replace(/[0-9]/g, (d) => BN_DIGITS[d]);
const $ = (id) => document.getElementById(id);

const BOARD_NAMES = {
  WBBSE: "পশ্চিমবঙ্গ মধ্যশিক্ষা পর্ষদ",
  WBCHSE: "পশ্চিমবঙ্গ উচ্চ মাধ্যমিক শিক্ষা সংসদ",
};
const CLASS_NAMES = {
  5: "পঞ্চম", 6: "ষষ্ঠ", 7: "সপ্তম", 8: "অষ্টম", 9: "নবম", 10: "দশম", 11: "একাদশ", 12: "দ্বাদশ",
};
const SEMESTER_NAMES = { 1: "প্রথম", 2: "দ্বিতীয়", 3: "তৃতীয়", 4: "চতুর্থ" };
const MARKS = [20, 25, 40, 50, 70, 90, 100];
const DURATIONS = [30, 45, 60, 90, 120, 150, 180, 195];

function durationLabel(min) {
  const h = Math.floor(min / 60), m = min % 60;
  return [h && `${bn(h)} ঘণ্টা`, m && `${bn(m)} মিনিট`].filter(Boolean).join(" ");
}

function defaultDuration(marks) {
  if (marks <= 20) return 45;
  if (marks <= 25) return 60;
  if (marks <= 40) return 90;
  if (marks <= 50) return 120;
  if (marks <= 70) return 150;
  return 195; // WB board papers: 3 h 15 min for 90-100 marks
}

function chip(name, value, label, { lang } = {}) {
  const l = document.createElement("label");
  l.className = "chip";
  const input = document.createElement("input");
  input.type = "radio";
  input.name = name;
  input.value = value;
  const span = document.createElement("span");
  span.textContent = label;
  if (lang) span.lang = lang;
  l.append(input, span);
  return l;
}

const checked = (name) => document.querySelector(`input[name="${name}"]:checked`)?.value ?? null;
const check = (name, value) => {
  const el = document.querySelector(`input[name="${name}"][value="${value}"]`);
  if (el) el.checked = true;
  return !!el;
};

// ---------- remembered choices (per device) ----------

const STORE = "qp-form-v1";
const saved = (() => { try { return JSON.parse(localStorage.getItem(STORE)) || {}; } catch { return {}; } })();
function remember(patch) {
  Object.assign(saved, patch);
  try { localStorage.setItem(STORE, JSON.stringify(saved)); } catch { /* private mode */ }
}

// ---------- form setup ----------

let meta = null;

function renderClasses() {
  const box = $("classes");
  box.replaceChildren(...meta.classes.map((c) => chip("class", c.class_level, bn(c.class_level))));
}

function renderSubjects(keepSelection) {
  const cls = Number(checked("class"));
  const entry = meta.classes.find((c) => c.class_level === cls);
  const box = $("subjects");
  if (!entry) return;
  const previous = keepSelection ? checked("subject") : null;
  box.replaceChildren(...entry.subjects.map((s) => chip("subject", s.key, s.bn)));
  if (previous) check("subject", previous);
  $("board-name").textContent = `${CLASS_NAMES[cls]} শ্রেণি, ${BOARD_NAMES[entry.board]}`;
  renderSemesters(entry);
}

// ---------- WBCHSE semesters (Classes 11-12) ----------

function classEntry() {
  const cls = Number(checked("class"));
  return meta?.classes.find((c) => c.class_level === cls);
}

function renderSemesters(entry) {
  const sems = entry?.semesters || [];
  $("semester-box").hidden = sems.length === 0;
  if (!sems.length) { $("semesters").replaceChildren(); return applySemester(); }
  const previous = checked("semester") || saved.semester;
  $("semesters").replaceChildren(
    ...sems.map((s) => chip("semester", s.semester, s.label_bn)),
    chip("semester", "none", "অন্য পরীক্ষা"),
  );
  if (!(previous && check("semester", previous))) check("semester", sems[0].semester);
  applySemester();
}

function currentSemester() {
  const entry = classEntry();
  const value = checked("semester");
  if (!entry?.semesters?.length || !value || value === "none") return null;
  return entry.semesters.find((s) => String(s.semester) === value) || null;
}

function applySemester() {
  const sem = currentSemester();
  const entry = classEntry();
  const hint = $("semester-hint");
  if (entry?.semesters?.length) {
    hint.textContent = !sem
      ? "বিদ্যালয়ের নিজের পরীক্ষা: পূর্ণমান ও সময় নিজে ঠিক করুন।"
      : sem.kind === "mcq"
        ? "শুধু MCQ প্রশ্ন, OMR শিটে উত্তর। সংসদের নিয়ম অনুযায়ী।"
        : "সংক্ষিপ্ত ও রচনাধর্মী প্রশ্ন, MCQ নেই। সংসদের নিয়ম অনুযায়ী।";
  }
  $("custom-marks").hidden = !!sem;
  $("semester-marks").hidden = !sem;
  if (sem) {
    const marks = subjectInfo()?.semester_marks;
    const time = durationLabel(sem.minutes);
    $("semester-marks").replaceChildren();
    if (marks) {
      const strong = document.createElement("strong");
      strong.textContent = `পূর্ণমান ${bn(marks)}, সময় ${time}`;
      $("semester-marks").append(strong, document.createTextNode(" (সংসদের নিয়ম অনুযায়ী)।"));
    } else {
      $("semester-marks").textContent = `সময় ${time}। বিষয় বেছে নিলে পূর্ণমান দেখা যাবে।`;
    }
  }
  $("syllabus-hint").textContent = sem
    ? `${sem.label_bn}ের পাঠ্যক্রমের সব অধ্যায় থেকে প্রশ্ন আসবে।`
    : "পুরো বছরের পাঠ্যক্রমের সব অধ্যায় থেকে প্রশ্ন আসবে, বার্ষিক বা টেস্ট পরীক্ষার মতো।";
}

function subjectInfo() {
  const cls = Number(checked("class"));
  const entry = meta?.classes.find((c) => c.class_level === cls);
  return entry?.subjects.find((s) => s.key === checked("subject"));
}

function renderMarks() {
  $("marks").replaceChildren(...MARKS.map((m) => chip("marks", m, bn(m))));
  $("duration").replaceChildren(...DURATIONS.map((d) => new Option(durationLabel(d), d)));
}

function restore() {
  if (saved.class && check("class", saved.class)) renderSubjects(false);
  if (saved.subject) check("subject", saved.subject);
  check("marks", saved.marks || 40);
  $("duration").value = saved.duration || defaultDuration(Number(checked("marks")));
  if (saved.school) $("school").value = saved.school;
  if (saved.exam) $("exam").value = saved.exam;
  const s = subjectInfo();
  if (s) check("language", s.default_language);
  check("scope", saved.scope || "topic");
  applyScope();
  applySemester();
}

function applyScope() {
  const full = checked("scope") === "syllabus";
  $("topic-box").hidden = full;
  $("syllabus-hint").hidden = !full;
}

document.addEventListener("change", (e) => {
  const t = e.target;
  if (t.name === "class") { renderSubjects(true); remember({ class: t.value }); }
  if (t.name === "subject") {
    const s = subjectInfo();
    if (s) check("language", s.default_language);
    remember({ subject: t.value });
    applySemester();
  }
  if (t.name === "semester") { applySemester(); remember({ semester: t.value }); }
  if (t.name === "marks") {
    $("duration").value = defaultDuration(Number(t.value));
    remember({ marks: t.value, duration: $("duration").value });
  }
  if (t.name === "scope") { applyScope(); remember({ scope: t.value }); }
  if (t.id === "duration") remember({ duration: t.value });
  if (t.id === "school") remember({ school: t.value.trim() });
  if (t.id === "exam") remember({ exam: t.value.trim() });
  hideError();
});

// ---------- errors ----------

function showError(message, detail) {
  const box = $("error");
  const p = document.createElement("p");
  p.textContent = message;
  box.replaceChildren(p);
  if (detail) {
    const d = document.createElement("p");
    d.className = "detail";
    d.lang = "en";
    d.textContent = detail;
    box.append(d);
  }
  box.hidden = false;
  box.scrollIntoView({ block: "center", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
}

function hideError() { $("error").hidden = true; }

// ---------- submit ----------

function buildRequest() {
  const missing = [];
  if (!checked("class")) missing.push("শ্রেণি বেছে নিন।");
  if (!checked("subject")) missing.push("বিষয় বেছে নিন।");
  const scope = checked("scope");
  const topic = $("topic").value.trim();
  if (scope === "topic" && topic.length < 2) missing.push("অধ্যায়ের নাম লিখুন, অথবা সম্পূর্ণ পাঠ্যক্রম বেছে নিন।");
  if (missing.length) {
    showError(missing.join(" "));
    return null;
  }
  return {
    class_level: Number(checked("class")),
    subject: checked("subject"),
    scope,
    topic: scope === "topic" ? topic : null,
    semester: currentSemester()?.semester ?? null,
    full_marks: Number(checked("marks")),       // ignored by the server for semester papers
    duration_minutes: Number($("duration").value),
    language: checked("language"),
    school_name: $("school").value.trim() || null,
    exam_name: $("exam").value.trim() || null,
    notes: $("notes").value.trim() || null,
    include_answer_key: $("key").checked,
  };
}

// The paper is written in the background on the server; we poll its status. The running job is kept in
// localStorage so a reload (or a phone killing the tab) picks it up again.

const JOB_KEY = "qp-job-v1";
const POLL_MS = 3000;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let timer = null;

function setWorking(on, startedAt = Date.now(), marks = Number(checked("marks"))) {
  $("form").hidden = on;
  document.querySelector(".lede").hidden = on;
  $("working").hidden = !on;
  $("submit").disabled = on;
  clearInterval(timer);
  if (on) {
    const tick = () => { $("elapsed").textContent = bn(Math.max(0, Math.round((Date.now() - startedAt) / 1000))); };
    tick();
    $("estimate").textContent = marks > 50 ? "দুই-তিন মিনিট" : "এক মিনিটের মতো";
    timer = setInterval(tick, 1000);
    window.scrollTo({ top: 0 });
  }
}

async function call(url, options = {}) {
  const res = await fetch(url, { credentials: "same-origin", ...options });
  const data = await res.json().catch(() => null);
  return { res, data };
}

function showRequestError(res, data) {
  const detail = typeof data?.detail === "string" ? data.detail : null;
  if (res.status === 429 && detail) return showError(detail);
  if (res.status === 422) {
    const list = Array.isArray(data?.detail) ? data.detail.map((d) => d.msg).join("; ") : null;
    return showError("কিছু তথ্য ঠিক নেই। শ্রেণি, বিষয় আর পূর্ণমান আবার দেখে নিন।", list);
  }
  showError("প্রশ্নপত্র তৈরি করা যায়নি। একটু পরে আবার চেষ্টা করুন।", detail);
}

const saveJob = (job) => { try { localStorage.setItem(JOB_KEY, JSON.stringify(job)); } catch { /* ignore */ } };
const clearJob = () => { try { localStorage.removeItem(JOB_KEY); } catch { /* ignore */ } };
const loadJob = () => { try { return JSON.parse(localStorage.getItem(JOB_KEY)); } catch { return null; } };

$("form").addEventListener("submit", async (e) => {
  e.preventDefault();
  hideError();
  const body = buildRequest();
  if (!body) return;

  setWorking(true);
  let res, data;
  try {
    ({ res, data } = await call("/api/papers", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }));
  } catch {
    setWorking(false);
    return showError("সার্ভারে পৌঁছানো যায়নি। ইন্টারনেট সংযোগ দেখে আবার চেষ্টা করুন।");
  }
  if (res.status === 401) { setWorking(false); return showSignIn(); }
  if (res.status !== 202 || !data?.job_id) { setWorking(false); return showRequestError(res, data); }

  const job = { id: data.job_id, started: Date.now(), marks: body.full_marks };
  saveJob(job);
  pollJob(job);
});

async function pollJob(job) {
  setWorking(true, job.started, job.marks);
  let networkErrors = 0;
  for (;;) {
    await sleep(POLL_MS);
    let res, data;
    try {
      ({ res, data } = await call(`/api/papers/${job.id}`));
      networkErrors = 0;
    } catch {
      if (++networkErrors < 20) continue;  // about a minute of no connection: give up
      setWorking(false);
      return showError("সার্ভারের সঙ্গে যোগাযোগ বিচ্ছিন্ন হয়েছে। পাতাটি আবার খুললে প্রশ্নপত্রটি পাওয়া যাবে।");
    }
    if (res.status === 401) { clearJob(); setWorking(false); return showSignIn(); }
    if (!res.ok) { clearJob(); setWorking(false); return showRequestError(res, data); }
    if (data.status === "pending") continue;

    clearJob();
    setWorking(false);
    if (data.status === "done") return showResult(data);
    return showError("প্রশ্নপত্র তৈরি করা যায়নি। একটু পরে আবার চেষ্টা করুন।", data.error);
  }
}

// ---------- sign-in ----------

function showSignIn() {
  for (const id of ["form", "working", "result", "who"]) $(id).hidden = true;
  document.querySelector(".lede").hidden = true;
  $("signin").hidden = false;
  $("signin-error").hidden = true;
  $("code").value = "";
  $("code").focus();
}

function showApp(name) {
  $("signin").hidden = true;
  $("form").hidden = false;
  document.querySelector(".lede").hidden = false;
  $("who").hidden = !name;
  if (name) $("who-name").textContent = name;
}

$("signin-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const code = $("code").value.trim();
  const err = $("signin-error");
  if (!code) { err.textContent = "প্রবেশ কোডটি লিখুন।"; err.hidden = false; return; }
  $("signin-button").disabled = true;
  try {
    const { res, data } = await call("/api/session", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code }),
    });
    if (res.ok) return showApp(data?.name);
    err.textContent = typeof data?.detail === "string" ? data.detail : "প্রবেশ করা যায়নি। আবার চেষ্টা করুন।";
    err.hidden = false;
  } catch {
    err.textContent = "সার্ভারে পৌঁছানো যায়নি। ইন্টারনেট সংযোগ দেখে আবার চেষ্টা করুন।";
    err.hidden = false;
  } finally {
    $("signin-button").disabled = false;
  }
});

$("sign-out").addEventListener("click", async () => {
  await call("/api/session", { method: "DELETE" }).catch(() => null);
  clearJob();
  showSignIn();
});

// ---------- result ----------

function showResult(data) {
  const p = data.paper;
  const subj = subjectInfo();
  const questions = p.sections.reduce((n, s) => n + s.questions.length, 0);
  $("result-meta").textContent =
    `${CLASS_NAMES[p.class_level]} শ্রেণি${p.semester ? `, ${SEMESTER_NAMES[p.semester]} সেমিস্টার` : ""}, ` +
    `${subj ? subj.bn : p.subject} (${p.topic})। ` +
    `পূর্ণমান ${bn(p.full_marks)}, সময় ${durationLabel(p.duration_minutes)}, ${bn(questions)}টি প্রশ্ন।`;

  const cost = data.cost;
  $("result-cost").hidden = !cost;
  if (cost) {
    $("result-cost").textContent =
      `আনুমানিক API খরচ: প্রায় ₹${bn(cost.inr.toFixed(2))} (US$${cost.usd.toFixed(3)})` +
      (cost.api_calls > 1 ? `, সংশোধনসহ ${bn(cost.api_calls)} বার অনুরোধ।` : "।");
  }

  $("dl-paper").href = data.paper_url;
  $("dl-key").hidden = !data.key_url;
  if (data.key_url) $("dl-key").href = data.key_url;

  renderPreview(p);
  $("form").hidden = true;
  document.querySelector(".lede").hidden = true;
  $("result").hidden = false;
  $("result").focus({ preventScroll: true });
  window.scrollTo({ top: 0 });
}

function renderPreview(p) {
  const isBn = p.language === "bn";
  const num = (x) => (isBn ? bn(x) : String(x));
  const OPT = isBn ? ["ক", "খ", "গ", "ঘ"] : ["a", "b", "c", "d"];
  const frag = document.createDocumentFragment();

  for (const s of p.sections) {
    const sec = document.createElement("section");
    sec.className = "pv-section";
    sec.lang = p.language;
    const h = document.createElement("h3");
    h.textContent = s.title;
    sec.append(h);
    if (s.attempt) {
      const note = document.createElement("p");
      note.className = "pv-note";
      note.textContent = isBn ? `যে-কোনো ${bn(s.attempt)}টি প্রশ্নের উত্তর দিতে হবে।` : `Answer any ${s.attempt}.`;
      sec.append(note);
    }
    for (const q of s.questions) {
      sec.append(questionRow(q, num, OPT, true));
      if (q.or_question) {
        const or = document.createElement("div");
        or.className = "pv-q";
        const label = document.createElement("span");
        label.className = "pv-or";
        label.textContent = isBn ? "অথবা" : "OR";
        or.append(document.createElement("span"), label);
        sec.append(or, questionRow(q.or_question, num, OPT, false));
      }
    }
    frag.append(sec);
  }
  $("preview").replaceChildren(frag);
}

function questionRow(q, num, OPT, showNumber) {
  const row = document.createElement("div");
  row.className = "pv-q";
  const n = document.createElement("span");
  n.className = "n";
  n.textContent = showNumber ? num(q.number) : "";
  const body = document.createElement("div");
  body.textContent = q.text;
  if (q.math) {
    const m = document.createElement("div");
    m.className = "opts";
    m.textContent = q.math;
    body.append(m);
  }
  if (q.options) {
    const o = document.createElement("div");
    o.className = "opts";
    o.textContent = q.options.map((x, i) => `(${OPT[i]}) ${x}`).join("   ");
    body.append(o);
  }
  const m = document.createElement("span");
  m.className = "m";
  m.textContent = num(q.marks);
  row.append(n, body, m);
  return row;
}

$("again").addEventListener("click", () => {
  $("result").hidden = true;
  $("form").hidden = false;
  document.querySelector(".lede").hidden = false;
  $("topic").focus();
  window.scrollTo({ top: 0 });
});

// ---------- boot ----------

(async function init() {
  renderMarks();
  try {
    const r = await fetch("/api/meta");
    meta = await r.json();
  } catch {
    showError("সার্ভার থেকে শ্রেণি ও বিষয়ের তালিকা আনা যায়নি। পাতাটি আবার খুলুন।");
    return;
  }
  renderClasses();
  restore();

  let session = { auth_required: false, signed_in: true, name: null };
  try { ({ data: session } = await call("/api/session")); } catch { /* treat as signed in; API calls will say otherwise */ }
  if (session?.auth_required && !session.signed_in) return showSignIn();
  showApp(session?.name);

  const job = loadJob();
  if (job && Date.now() - job.started < 15 * 60 * 1000) pollJob(job);
  else clearJob();
})();
