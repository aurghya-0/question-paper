"use strict";

// ---------- helpers ----------

const BN_DIGITS = "০১২৩৪৫৬৭৮৯";
const bn = (x) => String(x).replace(/[0-9]/g, (d) => BN_DIGITS[d]);
const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};

// Inline math between $ signs (see app/prompts.py): a matrix or determinant is drawn as a small grid of its
// entries; any other math is shown as written. An odd number of $ means plain text.
function rich(s) {
  const text = String(s ?? "");
  const bits = text.split("$");
  if (bits.length % 2 === 0) return [text];
  return bits.map((b, i) => (i % 2 === 0 ? b : mathNode(b))).filter((b) => b !== "");
}

function mathNode(src) {
  const m = src.trim().match(/^mat\((?:\s*delim:\s*"([^"]*)"\s*,)?([\s\S]*)\)$/);
  const clean = (t) => t.trim().replace(/"/g, "");
  if (!m) return el("span", { className: "imath", textContent: clean(src) });
  const rows = m[2].split(";").map((r) => r.split(",").map(clean));
  const grid = el("span", { className: m[1] === "|" ? "imat det" : "imat" },
    ...rows.flat().map((c) => el("span", { textContent: c })));
  grid.style.gridTemplateColumns = `repeat(${Math.max(...rows.map((r) => r.length))}, auto)`;
  return grid;
}

const BOARD_NAMES = {
  WBBSE: "পশ্চিমবঙ্গ মধ্যশিক্ষা পর্ষদ",
  WBCHSE: "পশ্চিমবঙ্গ উচ্চ মাধ্যমিক শিক্ষা সংসদ",
};
const CLASS_NAMES = {
  5: "পঞ্চম", 6: "ষষ্ঠ", 7: "সপ্তম", 8: "অষ্টম", 9: "নবম", 10: "দশম", 11: "একাদশ", 12: "দ্বাদশ",
};
const SEMESTER_NAMES = { 1: "প্রথম", 2: "দ্বিতীয়", 3: "তৃতীয়", 4: "চতুর্থ" };
const SECTION_LETTERS = ["ক", "খ", "গ", "ঘ", "ঙ"];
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
  const span = el("span", { textContent: label });
  if (lang) span.lang = lang;
  return el("label", { className: "chip" }, el("input", { type: "radio", name, value }), span);
}

const checked = (name) => document.querySelector(`input[name="${name}"]:checked`)?.value ?? null;
const check = (name, value) => {
  const input = document.querySelector(`input[name="${name}"][value="${value}"]`);
  if (input) input.checked = true;
  return !!input;
};

// ---------- remembered choices (per device) ----------

const STORE = "qp-form-v1";
const saved = (() => { try { return JSON.parse(localStorage.getItem(STORE)) || {}; } catch { return {}; } })();
function remember(patch) {
  Object.assign(saved, patch);
  try { localStorage.setItem(STORE, JSON.stringify(saved)); } catch { /* private mode */ }
}

// ---------- form state ----------

let meta = null;

const classEntry = () => meta?.classes.find((c) => c.class_level === Number(checked("class")));
const subjectInfo = () => classEntry()?.subjects.find((s) => s.key === checked("subject"));

function currentSemester() {
  const entry = classEntry();
  const value = checked("semester");
  if (!entry?.semesters?.length || !value || value === "none") return null;
  return entry.semesters.find((s) => String(s.semester) === value) || null;
}

/** Full marks of the paper: the Council's for a semester paper, else the teacher's choice. */
function fullMarks() {
  return currentSemester() ? subjectInfo()?.semester_marks ?? null : Number(checked("marks"));
}

function minutes() {
  const sem = currentSemester();
  return sem ? sem.minutes : Number($("duration").value);
}

// ---------- step 1: class and subject ----------

function renderClasses() {
  $("classes").replaceChildren(...meta.classes.map((c) => chip("class", c.class_level, bn(c.class_level))));
}

function renderSubjects() {
  const entry = classEntry();
  if (!entry) return;
  const previous = checked("subject") || saved.subject;
  $("subjects").replaceChildren(...entry.subjects.map((s) => chip("subject", s.key, s.bn)));
  if (previous) check("subject", previous);
  $("board-name").textContent = `${CLASS_NAMES[entry.class_level]} শ্রেণি, ${BOARD_NAMES[entry.board]}।` +
    (checked("subject") ? "" : " এবার বিষয় বেছে নিন।");
  renderSemesters(entry);
}

// ---------- step 2: exam, marks and breakdown ----------

function renderSemesters(entry) {
  const sems = entry?.semesters || [];
  $("semester-box").hidden = sems.length === 0;
  if (!sems.length) { $("semesters").replaceChildren(); return; }
  const previous = checked("semester") || saved.semester;
  $("semesters").replaceChildren(
    ...sems.map((s) => chip("semester", s.semester, s.label_bn)),
    chip("semester", "none", "নিজের পরীক্ষা"),
  );
  if (!(previous && check("semester", previous))) check("semester", sems[0].semester);
}

function renderMarks() {
  $("marks").replaceChildren(...MARKS.map((m) => chip("marks", m, bn(m))));
  $("duration").replaceChildren(...DURATIONS.map((d) => new Option(durationLabel(d), d)));
}

function applyExam() {
  const entry = classEntry();
  const sem = currentSemester();
  if (entry?.semesters?.length) {
    $("semester-hint").textContent = !sem
      ? "বিদ্যালয়ের নিজের পরীক্ষা: পূর্ণমান, সময় আর বিভাজন আপনি ঠিক করবেন।"
      : sem.kind === "mcq"
        ? "সংসদের নিয়মে শুধু MCQ, উত্তর OMR শিটে।"
        : "সংসদের নিয়মে সংক্ষিপ্ত ও রচনাধর্মী প্রশ্ন, MCQ নেই।";
  }
  $("custom-marks").hidden = !!sem;
  $("semester-marks").hidden = !sem;
  if (sem) {
    const marks = subjectInfo()?.semester_marks;
    $("semester-marks").replaceChildren(
      marks
        ? el("strong", { textContent: `পূর্ণমান ${bn(marks)}, সময় ${durationLabel(sem.minutes)}` })
        : el("span", { textContent: `সময় ${durationLabel(sem.minutes)}।` }),
      marks ? " (সংসদের নিয়ম অনুযায়ী, বিষয়ভেদে ৩৫ বা ৪০)।" : " বিষয় বেছে নিলে পূর্ণমান দেখা যাবে।",
    );
  }
  $("syllabus-hint").textContent = sem
    ? `${sem.label_bn}ের পাঠ্যক্রমের সব অধ্যায় থেকে প্রশ্ন আসবে।`
    : "পুরো বছরের পাঠ্যক্রমের সব অধ্যায় থেকে প্রশ্ন আসবে, বার্ষিক বা টেস্ট পরীক্ষার মতো।";
  refreshScheme();
  loadChapters();
}

// ----- the marks breakdown ("নম্বর বিভাজন") -----

const scheme = {
  sections: [],      // [{kind, marks_each, count, extra, or_questions}]
  custom: false,     // edited by the teacher
  editing: false,
  forKey: null,      // which class/marks/semester the sections belong to
  kinds: [],         // [{key, label_bn}] from the server
  limits: { max_sections: 5, max_questions: 80 },
  request: 0,
};

const MIXED_LABEL = "মিশ্র (একাধিক ধরন)";
const kindLabel = (key) => (key === "mixed" ? "মিশ্র" : scheme.kinds.find((k) => k.key === key)?.label_bn || key);
const SHORT_KIND_LABEL = { mcq: "MCQ", very_short: "অতি সংক্ষিপ্ত", short: "সংক্ষিপ্ত", long: "রচনাধর্মী" };

/** The question type at position q (1-based) of a section: a mixed section's parts come in order. */
function kindAt(s, q) {
  if (s.kind !== "mixed") return s.kind;
  let n = 0;
  for (const part of s.parts) { n += part.count; if (q <= n) return part.kind; }
  return s.parts[s.parts.length - 1].kind;
}
const schemeTotal = () => scheme.sections.reduce((n, s) => n + s.marks_each * s.count, 0);
const schemeQuestions = () => scheme.sections.reduce((n, s) => n + s.count + s.extra, 0);

function schemeKey() {
  const marks = fullMarks();
  return checked("class") && marks ? `${checked("class")}|${marks}|${currentSemester()?.semester ?? "-"}` : null;
}

async function refreshScheme() {
  const key = schemeKey();
  $("scheme").hidden = !key;
  if (!key) return updateSummary();
  if (key === scheme.forKey) return renderScheme();

  const mine = saved.scheme?.key === key ? saved.scheme.sections : null;
  const context = (k) => { const [cls, , sem] = (k || "").split("|"); return `${cls}|${sem}`; };
  if (scheme.custom && !mine && context(scheme.forKey) === context(key)) {
    return renderScheme();   // only full marks changed: keep the teacher's breakdown and show the mismatch
  }
  const ticket = ++scheme.request;
  const sem = currentSemester();
  const params = new URLSearchParams({ class_level: checked("class"), full_marks: String(fullMarks()) });
  if (sem) { params.set("semester", sem.semester); params.set("subject", checked("subject") || ""); }
  let data;
  try {
    ({ data } = await call(`/api/blueprint?${params}`));
  } catch { return; }
  if (ticket !== scheme.request || !data?.sections) return;  // a newer request has started
  scheme.kinds = data.kinds;
  scheme.limits = data.limits;
  scheme.sections = mine ? structuredClone(mine) : data.sections;
  scheme.custom = !!mine;
  scheme.forKey = key;
  renderScheme();
}

function sectionSummary(s) {
  if (s.kind === "mixed") return s.parts.map((p) => `${SHORT_KIND_LABEL[p.kind]} ${bn(p.count)}টি`).join(" + ");
  let text = kindLabel(s.kind);
  if (s.extra) text += `, ${bn(s.count + s.extra)}টির মধ্যে যে-কোনো ${bn(s.count)}টি`;
  if (s.or_questions) text += `, ${bn(s.or_questions)}টিতে অথবা`;
  const split = (s.splits || []).reduce((n, sp) => n + sp.count, 0);
  if (split) text += `, ${bn(split)}টি ভাগ করা`;
  return text;
}

// ----- split questions: a question in (ক), (খ)… parts, e.g. 5 = 2 + 3 -----

const SPLITTABLE = new Set(["short", "long"]);
const PART_LABELS_BN = ["ক", "খ", "গ", "ঘ"];

/** Ways to split `marks` into 2-3 parts of at least 1 mark, smallest parts first (5 -> 1+4, 2+3, 1+1+3, 1+2+2). */
function splitPatterns(marks) {
  const out = [];
  for (let a = 1; a <= marks - a; a++) out.push([a, marks - a]);
  for (let a = 1; a <= marks; a++) {
    for (let b = a; a + b + b <= marks; b++) out.push([a, b, marks - a - b]);
  }
  return out.slice(0, 12);
}

const patternLabel = (marks) => (marks.length ? marks.map(bn).join(" + ") : "যে-কোনো ভাগ");

/** Drop splits that no longer fit after the section's type or marks changed. Returns true if anything changed. */
function tidySplits(s) {
  if (!s.splits) return false;
  const before = JSON.stringify(s.splits);
  if (!SPLITTABLE.has(s.kind) || s.marks_each < 2) delete s.splits;
  else {
    s.splits = s.splits.filter((sp) => !sp.marks.length || sp.marks.reduce((a, b) => a + b, 0) === s.marks_each);
    if (!s.splits.length) delete s.splits;
  }
  return JSON.stringify(s.splits) !== before;
}

/** The part marks of each question in a section, in order ([] = whole), as the generator will be asked. */
function splitLayout(s) {
  const out = [];
  for (const sp of s.splits || []) {
    const marks = sp.marks.length ? sp.marks : [Math.floor(s.marks_each / 2), Math.ceil(s.marks_each / 2)];
    for (let k = 0; k < sp.count; k++) out.push(marks);
  }
  return out;
}

function renderScheme() {
  const list = $("scheme-list");
  list.replaceChildren(...scheme.sections.map((s, i) => (scheme.editing ? editRow(s, i) : readRow(s, i))));
  list.classList.toggle("editing", scheme.editing);
  $("scheme-edit").textContent = scheme.editing ? "বদলানো শেষ" : "বিভাজন বদলান";
  $("scheme-edit").setAttribute("aria-expanded", String(scheme.editing));
  $("scheme-add").hidden = !scheme.editing || scheme.sections.length >= scheme.limits.max_sections;
  $("scheme-reset").hidden = !scheme.custom;
  $("scheme-state").textContent = scheme.custom ? "আপনার বিভাজন" : "সাধারণ বিভাজন";
  updateTotal();
}

function readRow(s, i) {
  return el("li", { className: "scheme-row" },
    el("span", { className: "scheme-title", textContent: `বিভাগ - ${SECTION_LETTERS[i]}` }),
    el("span", { className: "scheme-desc", textContent: sectionSummary(s) }),
    el("span", { className: "scheme-calc", textContent: `${bn(s.marks_each)} × ${bn(s.count)} = ${bn(s.marks_each * s.count)}` }),
  );
}

function stepper(label, value, min, max, onChange) {
  const id = `st-${Math.random().toString(36).slice(2, 8)}`;
  const input = el("input", { type: "number", id, min, max, value, inputMode: "numeric" });
  const set = (v) => {
    const n = Math.max(min, Math.min(max, Number.isFinite(v) ? v : min));
    input.value = n;
    onChange(n);
  };
  const minus = el("button", { type: "button", className: "step-btn", textContent: "−" });
  const plus = el("button", { type: "button", className: "step-btn", textContent: "+" });
  minus.setAttribute("aria-label", `${label} কমান`);
  plus.setAttribute("aria-label", `${label} বাড়ান`);
  minus.addEventListener("click", () => set(Number(input.value) - 1));
  plus.addEventListener("click", () => set(Number(input.value) + 1));
  input.addEventListener("change", () => set(Math.round(Number(input.value))));
  const box = el("div", { className: "stepper" },
    el("label", { htmlFor: id, textContent: label }),
    el("div", { className: "stepper-controls" }, minus, input, plus),
  );
  box.setValue = (v) => { input.value = v; };
  return box;
}

function editRow(s, i) {
  const calc = el("span", { className: "scheme-calc" });
  const showCalc = () => { calc.textContent = `${bn(s.marks_each)} × ${bn(s.count)} = ${bn(s.marks_each * s.count)}`; };
  const changed = () => {
    scheme.custom = true;
    showCalc();
    updateTotal();
    saveScheme();
    $("scheme-reset").hidden = false;
    $("scheme-state").textContent = "আপনার বিভাজন";
  };

  const kindSelect = el("select", { className: "scheme-kind" },
    ...scheme.kinds.map((k) => new Option(k.label_bn, k.key, false, k.key === s.kind)),
    new Option(MIXED_LABEL, "mixed", false, s.kind === "mixed"));
  kindSelect.setAttribute("aria-label", `বিভাগ - ${SECTION_LETTERS[i]}: প্রশ্নের ধরন`);
  kindSelect.addEventListener("change", () => {
    const next = kindSelect.value;
    if (next === "mixed") {
      // Start from what the section was: e.g. 1-mark MCQs become MCQs + very short answers.
      const first = s.kind === "very_short" ? "very_short" : "mcq";
      const second = first === "mcq" ? "very_short" : "mcq";
      const a = Math.max(1, Math.ceil(s.count / 2));
      s.parts = [{ kind: first, count: a }, { kind: second, count: Math.max(1, s.count - a) }];
      s.count = a + s.parts[1].count;
      s.extra = 0;
      s.or_questions = 0;
    } else {
      delete s.parts;
    }
    s.kind = next;
    tidySplits(s);
    changed();
    renderScheme();   // the row's controls change shape
    $("scheme-list").querySelectorAll(".scheme-kind")[i]?.focus();
  });

  const remove = el("button", { type: "button", className: "link scheme-remove", textContent: "বাদ দিন" });
  remove.setAttribute("aria-label", `বিভাগ - ${SECTION_LETTERS[i]} বাদ দিন`);
  remove.hidden = scheme.sections.length <= 1;
  remove.addEventListener("click", () => {
    scheme.sections.splice(i, 1);
    scheme.custom = true;
    saveScheme();
    renderScheme();
  });

  if (s.kind === "mixed") {
    const countParts = () => { s.count = s.parts.reduce((n, p) => n + p.count, 0); };
    const partRows = s.parts.map((part, j) => {
      const used = new Set(s.parts.map((p) => p.kind));
      const select = el("select", { className: "part-kind" },
        ...scheme.kinds.filter((k) => k.key === part.kind || !used.has(k.key))
          .map((k) => new Option(k.label_bn, k.key, false, k.key === part.kind)));
      select.setAttribute("aria-label", `বিভাগ - ${SECTION_LETTERS[i]}, অংশ ${bn(j + 1)}: প্রশ্নের ধরন`);
      select.addEventListener("change", () => { part.kind = select.value; changed(); renderScheme(); });
      const drop = el("button", { type: "button", className: "link scheme-remove", textContent: "বাদ দিন" });
      drop.setAttribute("aria-label", `বিভাগ - ${SECTION_LETTERS[i]}, অংশ ${bn(j + 1)} বাদ দিন`);
      drop.hidden = s.parts.length <= 2;
      drop.addEventListener("click", () => { s.parts.splice(j, 1); countParts(); changed(); renderScheme(); });
      return el("div", { className: "part-row" },
        el("div", { className: "part-head" }, select, drop),
        stepper("কয়টি প্রশ্ন", part.count, 1, 60, (v) => { part.count = v; countParts(); changed(); }));
    });
    const free = scheme.kinds.filter((k) => !s.parts.some((p) => p.kind === k.key));
    const addPart = el("button", { type: "button", className: "link part-add", textContent: "+ আরেক ধরন যোগ করুন" });
    addPart.hidden = s.parts.length >= 4 || !free.length;
    addPart.addEventListener("click", () => {
      s.parts.push({ kind: free[0].key, count: 1 });
      countParts();
      changed();
      renderScheme();
    });
    showCalc();
    return el("li", { className: "scheme-row scheme-row-edit" },
      el("div", { className: "scheme-edit-head" },
        el("span", { className: "scheme-title", textContent: `বিভাগ - ${SECTION_LETTERS[i]}` }), calc, remove),
      kindSelect,
      el("div", { className: "stepper-grid" },
        stepper("প্রতি প্রশ্নে নম্বর", s.marks_each, 1, 20, (v) => { s.marks_each = v; changed(); })),
      el("p", { className: "hint part-hint", textContent: "একই নম্বরের বিভিন্ন ধরনের প্রশ্ন একটি বিভাগে, এই ক্রমে। সব প্রশ্নই গোনা হবে।" }),
      el("div", { className: "parts" }, ...partRows, addPart),
    );
  }

  const orStepper = stepper("অথবা-সহ প্রশ্ন", s.or_questions, 0, s.count + s.extra, (v) => { s.or_questions = v; changed(); });
  const clampOr = () => {
    if (s.or_questions > s.count + s.extra) { s.or_questions = s.count + s.extra; orStepper.setValue(s.or_questions); }
    orStepper.querySelector("input").max = s.count + s.extra;
  };


  showCalc();
  return el("li", { className: "scheme-row scheme-row-edit" },
    el("div", { className: "scheme-edit-head" },
      el("span", { className: "scheme-title", textContent: `বিভাগ - ${SECTION_LETTERS[i]}` }), calc, remove),
    kindSelect,
    el("div", { className: "stepper-grid" },
      stepper("প্রতি প্রশ্নে নম্বর", s.marks_each, 1, 20, (v) => {
        s.marks_each = v;
        changed();
        if (tidySplits(s)) { saveScheme(); renderScheme(); }
      }),
      stepper("গোনা হবে কয়টি প্রশ্ন", s.count, 1, 60, (v) => { s.count = v; clampOr(); changed(); }),
      stepper("বাড়তি প্রশ্ন (যে-কোনো)", s.extra, 0, 10, (v) => { s.extra = v; clampOr(); changed(); }),
      orStepper,
    ),
    splitEditor(s, i, changed),
  );
}

/** "ভাগ করা প্রশ্ন": how many questions of a short/long section are split, and how (e.g. ২টি প্রশ্ন ১ + ২ + ২). */
function splitEditor(s, i, changed) {
  const box = el("div", { className: "splits" });
  if (!SPLITTABLE.has(s.kind) || s.marks_each < 2) return box;
  const room = () => s.count + s.extra;
  const used = () => (s.splits || []).reduce((n, sp) => n + sp.count, 0);
  const rows = (s.splits || []).map((sp, j) => {
    const select = el("select", { className: "split-pattern" },
      new Option("যে-কোনো ভাগ (প্রশ্ন অনুযায়ী)", "", false, !sp.marks.length),
      ...splitPatterns(s.marks_each).map((m) => new Option(patternLabel(m), m.join(","), false, m.join(",") === sp.marks.join(","))));
    select.setAttribute("aria-label", `বিভাগ - ${SECTION_LETTERS[i]}: কীভাবে ভাগ হবে`);
    select.addEventListener("change", () => {
      sp.marks = select.value ? select.value.split(",").map(Number) : [];
      changed();
    });
    const drop = el("button", { type: "button", className: "link scheme-remove", textContent: "বাদ দিন" });
    drop.setAttribute("aria-label", `বিভাগ - ${SECTION_LETTERS[i]}: এই ভাগ বাদ দিন`);
    drop.addEventListener("click", () => {
      s.splits.splice(j, 1);
      if (!s.splits.length) delete s.splits;
      changed();
      renderScheme();
    });
    return el("div", { className: "part-row" },
      el("div", { className: "part-head" }, select, drop),
      stepper("কয়টি প্রশ্ন", sp.count, 1, room(), (v) => {
        sp.count = Math.min(v, room() - (used() - sp.count));
        changed();
      }));
  });
  const add = el("button", { type: "button", className: "link part-add", textContent: "+ ভাগ করা প্রশ্ন যোগ করুন" });
  add.hidden = used() >= room() || (s.splits || []).length >= 4;
  add.addEventListener("click", () => {
    // The most even split: 4 -> 2+2, 5 -> 1+2+2, 6 -> 2+2+2.
    const want = s.marks_each >= 5 ? 3 : 2;
    const spread = (m) => Math.max(...m) - Math.min(...m);
    const first = splitPatterns(s.marks_each).filter((m) => m.length === want)
      .sort((a, b) => spread(a) - spread(b))[0] || [];
    (s.splits ||= []).push({ marks: first, count: 1 });
    changed();
    renderScheme();
  });
  box.append(
    el("p", { className: "hint part-hint", textContent: `একটি প্রশ্নকে (ক), (খ)… অংশে ভাগ করুন, যেমন ${bn(5)} = ${bn(2)} + ${bn(3)}।` }),
    ...rows, add);
  return box;
}

function updateTotal() {
  const full = fullMarks();
  const total = schemeTotal();
  const out = $("scheme-total");
  const questions = schemeQuestions();
  let status = "ok";
  let text = `মোট ${bn(total)}`;
  if (full) {
    text += ` / পূর্ণমান ${bn(full)}`;
    if (total < full) { status = "bad"; text += `। আরও ${bn(full - total)} নম্বর দরকার।`; }
    else if (total > full) { status = "bad"; text += `। ${bn(total - full)} নম্বর বেশি হয়েছে।`; }
    else text += "। ঠিক আছে।";
  }
  if (questions > scheme.limits.max_questions) {
    status = "bad";
    text += ` প্রশ্ন বেশি হয়েছে (${bn(questions)}টি, সর্বোচ্চ ${bn(scheme.limits.max_questions)}টি)।`;
  }
  out.textContent = text;
  out.dataset.status = status;
  updateSummary();
}

function schemeProblem() {
  if (!scheme.custom) return null;
  const full = fullMarks();
  if (full && schemeTotal() !== full) return "নম্বর বিভাজনের মোট পূর্ণমানের সমান নয়।";
  if (schemeQuestions() > scheme.limits.max_questions) return "নম্বর বিভাজনে প্রশ্ন বেশি হয়েছে।";
  return null;
}

function saveScheme() {
  remember({ scheme: scheme.custom ? { key: scheme.forKey, sections: scheme.sections } : null });
}

$("scheme-edit").addEventListener("click", () => {
  scheme.editing = !scheme.editing;
  renderScheme();
  if (scheme.editing) $("scheme-list").querySelector("select")?.focus();
});

$("scheme-add").addEventListener("click", () => {
  if (scheme.sections.length >= scheme.limits.max_sections) return;
  scheme.sections.push({ kind: "short", marks_each: 2, count: 1, extra: 0, or_questions: 0 });
  scheme.custom = true;
  saveScheme();
  renderScheme();
  const selects = $("scheme-list").querySelectorAll("select");
  selects[selects.length - 1]?.focus();
});

$("scheme-reset").addEventListener("click", () => {
  scheme.custom = false;
  scheme.editing = false;
  scheme.forKey = null;
  remember({ scheme: null });
  refreshScheme();
});

// ---------- step 3 and the summary bar ----------

function applyScope() {
  const full = checked("scope") === "syllabus";
  $("topic-box").hidden = full;
  $("syllabus-box").hidden = !full;
  updateSummary();
}

// ----- chapter lists (/api/syllabus): a picker for one paper's chapters, and the list a full-syllabus paper covers -----

const BASIS_HINTS = {
  official: "সংসদের পাঠ্যক্রম অনুযায়ী অধ্যায়। এক বা একাধিক বেছে নিন, অথবা নিচে নিজে লিখুন।",
  textbook: "পাঠ্যবই অনুযায়ী অধ্যায়। এক বা একাধিক বেছে নিন, অথবা নিচে নিজে লিখুন।",
  topics: "পাঠ্যক্রমের মূল বিষয় (পাঠ্যবইয়ের অধ্যায়ের হুবহু নাম নয়)। বেছে নিন, অথবা নিচে অধ্যায়ের নাম লিখুন।",
};
let chapterTicket = 0;

const topicParts = () => $("topic").value.split(/[,،]/).map((s) => s.trim()).filter(Boolean);

async function loadChapters() {
  const entry = classEntry();
  const subject = subjectInfo();
  const ticket = ++chapterTicket;
  const clear = () => {
    $("chapter-picker").hidden = true;
    $("chapter-chips").replaceChildren();
    $("syllabus-list").hidden = true;
  };
  if (!entry || !subject) return clear();
  const params = new URLSearchParams({ class_level: entry.class_level, subject: subject.key });
  const sem = currentSemester();
  if (sem) params.set("semester", sem.semester);
  let data;
  try {
    const r = await call(`/api/syllabus?${params}`);
    if (!r.res.ok) return clear();
    data = r.data;
  } catch { return clear(); }
  if (ticket !== chapterTicket) return;   // the class or subject changed meanwhile
  if (!data.chapters.length) return clear();

  $("chapter-basis").textContent = (data.book ? `${data.book}: ` : "") + BASIS_HINTS[data.basis];
  $("chapter-chips").replaceChildren(...data.chapters.map((name) =>
    el("label", { className: "chip chapter-chip" },
      el("input", { type: "checkbox", name: "chapter", value: name }), el("span", { textContent: name }))));
  $("chapter-picker").hidden = false;
  $("topic-label").textContent = "অধ্যায়ের নাম (বাছাই করলে নিজে থেকে লেখা হবে)";
  syncChapterChips();

  $("syllabus-list-summary").textContent = `${bn(data.chapters.length)}টি ${data.basis === "topics" ? "বিষয়" : "অধ্যায়"} দেখুন`;
  $("syllabus-list-items").replaceChildren(...data.chapters.map((name) => el("li", { textContent: name })));
  $("syllabus-list").hidden = false;
}

/** Tick the chips whose names are in the topic box (the teacher may have typed or edited it). */
function syncChapterChips() {
  const parts = new Set(topicParts());
  for (const input of document.querySelectorAll('#chapter-chips input')) input.checked = parts.has(input.value);
}

function onChapterPicked() {
  const listed = new Set([...document.querySelectorAll('#chapter-chips input')].map((i) => i.value));
  const picked = [...document.querySelectorAll('#chapter-chips input:checked')].map((i) => i.value);
  const typed = topicParts().filter((p) => !listed.has(p));   // keep anything the teacher wrote themself
  $("topic").value = [...picked, ...typed].join(", ");
  updateProgress();
  updateSummary();
}

function updateProgress() {
  const ready = !!(classEntry() && subjectInfo());
  for (const id of ["step-exam", "step-source", "optional"]) {
    $(id).classList.toggle("locked", !ready);
    $(id).inert = !ready;
  }
  $("locked-hint").hidden = ready;
  const entry = classEntry();
  if (entry) {
    $("board-name").textContent = `${CLASS_NAMES[entry.class_level]} শ্রেণি, ${BOARD_NAMES[entry.board]}।` +
      (ready ? "" : " এবার বিষয় বেছে নিন।");
  }
  const topicOk = checked("scope") === "syllabus" || $("topic").value.trim().length >= 2;
  $("step-class").classList.toggle("done", ready);
  $("step-exam").classList.toggle("done", ready && !!fullMarks() && !schemeProblem());
  $("step-source").classList.toggle("done", ready && topicOk);
  renderPaperPreview();
}

function updateSummary() {
  updateProgress();
  const entry = classEntry();
  const subject = subjectInfo();
  const sem = currentSemester();
  const out = $("summary");
  out.dataset.status = "todo";
  if (!entry) { out.textContent = "শ্রেণি বেছে নিন।"; return; }
  if (!subject) { out.textContent = `${CLASS_NAMES[entry.class_level]} শ্রেণি। এবার বিষয় বেছে নিন।`; return; }
  const head = `${CLASS_NAMES[entry.class_level]} শ্রেণি, ${subject.bn}${sem ? `, ${sem.label_bn}` : ""}।`;
  const problem = schemeProblem();
  if (problem) { out.dataset.status = "bad"; out.textContent = `${head} ${problem}`; return; }
  const questions = schemeQuestions();
  const full = fullMarks();
  out.dataset.status = "ok";
  out.textContent = `${head} ${questions ? `${bn(questions)}টি প্রশ্ন, ` : ""}পূর্ণমান ${bn(full)}, সময় ${durationLabel(minutes())}।`;
}

function updateOptionalNote() {
  const bits = [$("school").value.trim(), $("exam").value.trim()].filter(Boolean);
  if (checked("language") === "en") bits.push("English");
  if (!$("key").checked) bits.push("উত্তরসংকেত ছাড়া");
  if (checked("font") === "serif") bits.push("সেরিফ ফন্ট");
  if (checked("page") && checked("page") !== "a4") bits.push(`${checked("page").toUpperCase()} কাগজ`);
  $("optional-note").textContent = bits.length ? bits.join(", ") : "বিদ্যালয়, পরীক্ষার নাম, ভাষা";
}

$("topic").addEventListener("input", () => { updateProgress(); syncChapterChips(); });

// ---------- restore and react ----------

function restore() {
  if (saved.class && check("class", saved.class)) renderSubjects();
  check("marks", saved.marks || 40);
  $("duration").value = saved.duration || defaultDuration(Number(checked("marks")));
  if (saved.school) $("school").value = saved.school;
  if (saved.exam) $("exam").value = saved.exam;
  const s = subjectInfo();
  if (s) check("language", s.default_language);
  check("scope", saved.scope || "topic");
  check("font", saved.font || (s?.default_language === "en" ? "serif" : "sans"));
  check("page", saved.page || "a4");
  applyScope();
  applyExam();
  updateOptionalNote();
}

document.addEventListener("change", (e) => {
  const t = e.target;
  if (t.closest("#scheme-list") || t.closest("#bank")) return;  // the breakdown editor and the bank handle their own
  if (t.name === "class") { renderSubjects(); remember({ class: t.value }); applyExam(); }
  if (t.name === "subject") {
    const s = subjectInfo();
    if (s) check("language", s.default_language);
    if (s && !saved.font) check("font", s.default_language === "en" ? "serif" : "sans");
    remember({ subject: t.value });
    applyExam();
  }
  if (t.name === "semester") { remember({ semester: t.value }); applyExam(); }
  if (t.name === "marks") {
    $("duration").value = defaultDuration(Number(t.value));
    remember({ marks: t.value, duration: $("duration").value });
    applyExam();
  }
  if (t.name === "scope") { applyScope(); remember({ scope: t.value }); }
  if (t.name === "chapter") onChapterPicked();
  if (t.id === "duration") { remember({ duration: t.value }); updateSummary(); }
  if (t.id === "school") remember({ school: t.value.trim() });
  if (t.id === "exam") remember({ exam: t.value.trim() });
  if (t.name === "font") { remember({ font: t.value }); renderPaperPreview(); }
  if (t.name === "page") { remember({ page: t.value }); renderPaperPreview(); }
  if (["school", "exam", "key"].includes(t.id) || ["language", "font", "page"].includes(t.name)) updateOptionalNote();
  hideError();
});

// ---------- errors ----------

function showError(message, detail) {
  const box = $("error");
  box.replaceChildren(el("p", { textContent: message }));
  if (detail) box.append(el("p", { className: "detail", lang: "en", textContent: detail }));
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
  const problem = schemeProblem();
  if (problem) missing.push(`${problem} বিভাজন মিলিয়ে নিন, অথবা "আগের মতো করুন" টিপুন।`);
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
    full_marks: Number(checked("marks")),       // the server uses the Council's marks for semester papers
    duration_minutes: Number($("duration").value),
    blueprint: scheme.custom ? scheme.sections : null,
    language: checked("language"),
    school_name: $("school").value.trim() || null,
    exam_name: $("exam").value.trim() || null,
    notes: $("notes").value.trim() || null,
    include_answer_key: $("key").checked,
    font: checked("font"),
    page_size: checked("page") || "a4",
  };
}

// The paper is written in the background on the server; we poll its status. The running job is kept in
// localStorage so a reload (or a phone killing the tab) picks it up again.

const JOB_KEY = "qp-job-v1";
const POLL_MS = 3000;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let timer = null;

function setWorking(on, startedAt = Date.now(), marks = fullMarks() || 40, what = null) {
  showView(on ? "working" : "form");
  if (on) $("working-what").textContent = what || $("summary").textContent;
  renderPaperPreview();
  $("submit").disabled = on;
  clearInterval(timer);
  if (on) {
    const tick = () => { $("elapsed").textContent = bn(Math.max(0, Math.round((Date.now() - startedAt) / 1000))); };
    tick();
    $("estimate").textContent = marks > 50 ? "দুই-তিন মিনিট" : "এক-দেড় মিনিট";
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
    return showError("কিছু তথ্য ঠিক নেই। শ্রেণি, বিষয়, পূর্ণমান আর বিভাজন আবার দেখে নিন।", list);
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
  if (res.status === 401 || res.status === 403) { setWorking(false); handleAuthStatus(res); return; }
  if (res.status !== 202 || !data?.job_id) { setWorking(false); return showRequestError(res, data); }

  const job = { id: data.job_id, started: Date.now(), marks: fullMarks() || body.full_marks,
                what: $("summary").textContent };
  saveJob(job);
  pollJob(job);
});

async function pollJob(job) {
  setWorking(true, job.started, job.marks, job.what);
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
    if (res.status === 401 || res.status === 403) { clearJob(); setWorking(false); handleAuthStatus(res); return; }
    if (!res.ok) { clearJob(); setWorking(false); return showRequestError(res, data); }
    if (data.status === "pending") continue;

    clearJob();
    setWorking(false);
    if (data.status === "done") return showResult(data);
    return showError("প্রশ্নপত্র তৈরি করা যায়নি। একটু পরে আবার চেষ্টা করুন।", data.error);
  }
}

// ---------- views and accounts ----------

const VIEWS = ["signin", "password-view", "admin", "history", "bank", "form", "working", "result"];
let me = null;            // the signed-in user ({id, name, mobile, role, must_change_password}) or null
let authRequired = true;  // from /api/session

let formView = "form";     // which of form / working / result the "নতুন প্রশ্নপত্র" tab returns to

const TAB_FOR_VIEW = {
  form: "tab-new", working: "tab-new", result: "tab-new", history: "open-history", bank: "open-bank", admin: "open-admin",
};

function showView(id) {
  for (const v of VIEWS) $(v).hidden = v !== id;
  const onForm = ["form", "working", "result"].includes(id);
  if (onForm) formView = id;
  $("shell").classList.toggle("with-paper", onForm);
  document.querySelector(".lede").hidden = id !== "form";
  const forcedPassword = id === "password-view" && me?.must_change_password;
  $("tabs").hidden = id === "signin" || forcedPassword;
  $("account").hidden = !me || id === "signin";
  $("account").open = false;
  $("open-admin").hidden = !me || me.role !== "admin";
  for (const tabId of ["tab-new", "open-history", "open-bank", "open-admin"]) {
    const active = TAB_FOR_VIEW[id] === tabId;
    $(tabId).classList.toggle("active", active);
    if (active) $(tabId).setAttribute("aria-current", "page"); else $(tabId).removeAttribute("aria-current");
  }
  if (!onForm) window.scrollTo({ top: 0 });
  if (onForm) renderPaperPreview();
}

function setMe(user) {
  me = user || null;
  if (!me) return;
  $("who-name").textContent = me.name;
  $("who-mobile").textContent = bn(me.mobile);
  $("who-initial").textContent = [...me.name.trim()][0] || "?";
}

function showSignIn() {
  setMe(null);
  showView("signin");
  $("signin-error").hidden = true;
  $("password").value = "";
  $("mobile").focus();
}

function showApp() {
  if (me?.must_change_password) return showPasswordForm(true);
  showView("form");
}

function showMessage(box, text) {
  box.textContent = text;
  box.hidden = !text;
}

/** For any API call: 401 means signed out, 403 with must-change means a temporary password is in use. */
function handleAuthStatus(res) {
  if (res.status === 401) { showSignIn(); return true; }
  if (res.status === 403 && me) { me.must_change_password = true; showPasswordForm(true); return true; }
  return false;
}

$("signin-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const mobile = $("mobile").value.trim();
  const password = $("password").value;
  const err = $("signin-error");
  if (!mobile || !password) return showMessage(err, "মোবাইল নম্বর আর পাসওয়ার্ড দুটোই লিখুন।");
  $("signin-button").disabled = true;
  try {
    const { res, data } = await call("/api/session", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mobile, password }),
    });
    if (res.ok) { setMe(data?.user); $("password").value = ""; return showApp(); }
    showMessage(err, typeof data?.detail === "string" ? data.detail : "প্রবেশ করা যায়নি। আবার চেষ্টা করুন।");
  } catch {
    showMessage(err, "সার্ভারে পৌঁছানো যায়নি। ইন্টারনেট সংযোগ দেখে আবার চেষ্টা করুন।");
  } finally {
    $("signin-button").disabled = false;
  }
});

$("sign-out").addEventListener("click", async () => {
  await call("/api/session", { method: "DELETE" }).catch(() => null);
  clearJob();
  showSignIn();
});

// ----- own password -----

function showPasswordForm(forced) {
  showView("password-view");
  $("password-intro").textContent = forced
    ? "প্রশাসকের দেওয়া অস্থায়ী পাসওয়ার্ড দিয়ে প্রবেশ করেছেন। এবার নিজের একটি পাসওয়ার্ড ঠিক করুন (অন্তত ৮ অক্ষর)।"
    : "অন্তত ৮ অক্ষরের একটি পাসওয়ার্ড দিন, যা শুধু আপনি জানেন। অন্য ফোনে প্রবেশ করা থাকলে সেখান থেকে বেরিয়ে যাবে।";
  $("current-label").textContent = forced ? "অস্থায়ী পাসওয়ার্ড" : "বর্তমান পাসওয়ার্ড";
  $("password-cancel").hidden = forced;
  $("password-username").value = me?.mobile || "";
  for (const id of ["current-password", "new-password", "repeat-password"]) $(id).value = "";
  $("password-error").hidden = true;
  $("current-password").focus();
}

$("open-password").addEventListener("click", () => showPasswordForm(false));
$("password-cancel").addEventListener("click", showApp);

$("password-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const err = $("password-error");
  const current = $("current-password").value;
  const next = $("new-password").value;
  if (!current || !next) return showMessage(err, "দুটি ঘরই পূরণ করুন।");
  if (next.length < 8) return showMessage(err, "নতুন পাসওয়ার্ড অন্তত ৮ অক্ষরের হতে হবে।");
  if (next !== $("repeat-password").value) return showMessage(err, "দুবার লেখা নতুন পাসওয়ার্ড মেলেনি।");
  $("password-button").disabled = true;
  try {
    const { res, data } = await call("/api/account/password", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ current_password: current, new_password: next }),
    });
    if (res.status === 401) return showSignIn();
    if (!res.ok) return showMessage(err, typeof data?.detail === "string" ? data.detail : "পাসওয়ার্ড বদলানো যায়নি।");
    setMe(data.user);
    showView("form");
  } catch {
    showMessage(err, "সার্ভারে পৌঁছানো যায়নি। ইন্টারনেট সংযোগ দেখে আবার চেষ্টা করুন।");
  } finally {
    $("password-button").disabled = false;
  }
});

// ----- admin: teachers' accounts -----

const fmtDate = (ts) => ts ? new Date(ts * 1000).toLocaleDateString("bn-IN", { day: "numeric", month: "short", year: "numeric" }) : null;
const rupees = (x) => `₹${bn(Math.round(x))}`;

async function openAdmin() {
  showView("admin");
  $("temp-box").hidden = true;
  await loadUsers();
}

async function loadUsers() {
  const err = $("admin-error");
  err.hidden = true;
  let res, data;
  try { ({ res, data } = await call("/api/admin/users")); } catch {
    return showMessage(err, "সার্ভারে পৌঁছানো যায়নি।");
  }
  if (handleAuthStatus(res)) return;
  if (!res.ok) return showMessage(err, data?.detail || "তালিকা আনা যায়নি।");
  const users = data.users;
  const active = users.filter((u) => u.active).length;
  const month = users.reduce((n, u) => n + u.cost_inr_30d, 0);
  $("admin-summary").textContent =
    `${bn(active)}টি সক্রিয় অ্যাকাউন্ট। গত ৩০ দিনে মোট আনুমানিক API খরচ ${rupees(month)}।`;
  $("user-list").replaceChildren(...users.map((u) => userCard(u, data.me)));
}

function userCard(u, myId) {
  const isMe = u.id === myId;
  const badges = [u.role === "admin" ? "প্রশাসক" : "শিক্ষক"];
  if (!u.active) badges.push("বন্ধ");
  if (u.must_change_password && u.active) badges.push("অস্থায়ী পাসওয়ার্ড");
  if (isMe) badges.push("আপনি");

  const usage = u.papers
    ? `গত ৩০ দিনে ${bn(u.papers_30d)}টি প্রশ্নপত্র, ${rupees(u.cost_inr_30d)}। মোট ${bn(u.papers)}টি, ${rupees(u.cost_inr)}।`
    : "এখনও কোনো প্রশ্নপত্র তৈরি করেননি।";
  const seen = fmtDate(u.last_login) ? `শেষ প্রবেশ ${fmtDate(u.last_login)}।` : "এখনও প্রবেশ করেননি।";

  const actions = el("div", { className: "user-actions" });
  const action = (label, fn) => {
    const b = el("button", { type: "button", className: "link", textContent: label });
    b.setAttribute("aria-label", `${u.name}: ${label}`);
    b.addEventListener("click", fn);
    actions.append(b);
  };
  action("পাসওয়ার্ড রিসেট", () => resetPassword(u));
  if (!isMe) {
    action(u.active ? "বন্ধ করুন" : "চালু করুন", () => updateUser(u, { active: !u.active }));
    action(u.role === "admin" ? "শিক্ষক করুন" : "প্রশাসক করুন",
      () => updateUser(u, { role: u.role === "admin" ? "teacher" : "admin" }));
  }

  return el("li", { className: `user-card${u.active ? "" : " inactive"}` },
    el("div", { className: "user-top" },
      el("strong", { textContent: u.name }),
      el("span", { className: "user-mobile", textContent: bn(u.mobile) })),
    el("p", { className: "user-badges", textContent: badges.join(", ") }),
    el("p", { className: "user-usage", textContent: `${usage} ${seen}` }),
    actions,
  );
}

function showTemp(text, password) {
  $("temp-text").textContent = text;
  $("temp-password").textContent = password;
  $("temp-box").hidden = false;
  $("temp-box").scrollIntoView({ block: "center" });
}

$("temp-copy").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText($("temp-password").textContent);
    $("temp-copy").textContent = "কপি হয়েছে";
    setTimeout(() => { $("temp-copy").textContent = "কপি করুন"; }, 2000);
  } catch { /* clipboard unavailable: the password is on screen to read out */ }
});

async function resetPassword(u) {
  if (!confirm(`${u.name}-এর পাসওয়ার্ড রিসেট করবেন? তাঁর সব ফোন থেকে প্রবেশ বাতিল হবে।`)) return;
  const { res, data } = await call(`/api/admin/users/${u.id}/reset-password`, { method: "POST" });
  if (handleAuthStatus(res)) return;
  if (!res.ok) return showMessage($("admin-error"), data?.detail || "রিসেট করা যায়নি।");
  if (u.id === me?.id) { setMe(data.user); }
  showTemp(`${u.name}-এর নতুন অস্থায়ী পাসওয়ার্ড:`, data.temporary_password);
  loadUsers();
}

async function updateUser(u, patch) {
  if (patch.active === false && !confirm(`${u.name}-এর অ্যাকাউন্ট বন্ধ করবেন? তিনি আর প্রবেশ করতে পারবেন না।`)) return;
  const { res, data } = await call(`/api/admin/users/${u.id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  });
  if (handleAuthStatus(res)) return;
  if (!res.ok) return showMessage($("admin-error"), data?.detail || "বদলানো যায়নি।");
  loadUsers();
}

$("add-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const err = $("add-error");
  const name = $("add-name").value.trim();
  const mobile = $("add-mobile").value.trim();
  if (!name || !mobile) return showMessage(err, "নাম আর মোবাইল নম্বর দুটোই লিখুন।");
  $("add-button").disabled = true;
  try {
    const { res, data } = await call("/api/admin/users", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, mobile, role: checked("add-role") }),
    });
    if (handleAuthStatus(res)) return;
    if (!res.ok) return showMessage(err, typeof data?.detail === "string" ? data.detail : "অ্যাকাউন্ট খোলা যায়নি।");
    err.hidden = true;
    $("add-name").value = "";
    $("add-mobile").value = "";
    $("admin-add").open = false;
    showTemp(`${data.user.name}-এর (${bn(data.user.mobile)}) অ্যাকাউন্ট খোলা হয়েছে। অস্থায়ী পাসওয়ার্ড:`,
      data.temporary_password);
    loadUsers();
  } finally {
    $("add-button").disabled = false;
  }
});

$("open-admin").addEventListener("click", openAdmin);

// ----- "আমার প্রশ্নপত্র": earlier papers -----

const paperPages = { offset: 0, pageSize: 20 };

function subjectName(classLevel, key) {
  const entry = meta?.classes.find((c) => c.class_level === classLevel);
  return entry?.subjects.find((s) => s.key === key)?.bn || key;
}

async function openHistory() {
  showView("history");
  paperPages.offset = 0;
  $("paper-list").replaceChildren();
  await loadPapers();
}

async function loadPapers() {
  const err = $("history-error");
  err.hidden = true;
  let res, data;
  try {
    ({ res, data } = await call(`/api/papers?limit=${paperPages.pageSize}&offset=${paperPages.offset}`));
  } catch { return showMessage(err, "সার্ভারে পৌঁছানো যায়নি।"); }
  if (handleAuthStatus(res)) return;
  if (!res.ok) return showMessage(err, "তালিকা আনা যায়নি।");
  paperPages.offset += data.papers.length;
  $("history-start").hidden = data.total > 0;
  $("history-note").textContent = !data.total
    ? "এখনও কোনো প্রশ্নপত্র তৈরি করেননি।"
    : `মোট ${bn(data.total)}টি প্রশ্নপত্র, নতুনগুলি আগে।` +
      (data.storage ? "" : " সার্ভারে দীর্ঘমেয়াদি সংরক্ষণ চালু নেই, তাই প্রতিটি প্রশ্নপত্র তৈরির পর ২৪ ঘণ্টা খোলা যায়।");
  $("paper-list").append(...data.papers.map(paperCard));
  $("history-more").hidden = paperPages.offset >= data.total;
}

function paperCard(p) {
  const title = `${CLASS_NAMES[p.class_level]} শ্রেণি, ${subjectName(p.class_level, p.subject)}` +
    (p.semester ? `, ${SEMESTER_NAMES[p.semester]} সেমিস্টার` : "");
  const facts = [`পূর্ণমান ${bn(p.full_marks)}`];
  if (p.question_count) facts.push(`${bn(p.question_count)}টি প্রশ্ন`);
  facts.push(fmtDate(p.created_at));

  const actions = el("div", { className: "user-actions" });
  const card = el("li", { className: `user-card paper-card${p.available ? "" : " inactive"}` },
    el("strong", { textContent: title }),
    el("p", { className: "paper-topic", textContent: p.topic || "" }),
    el("p", { className: "user-usage", textContent: facts.join(", ") + "।" }),
    actions,
  );
  const add = (node) => actions.append(node);
  if (p.available) {
    const open = el("button", { type: "button", className: "link", textContent: "খুলুন" });
    open.addEventListener("click", () => reopen(p.job_id));
    add(open);
    add(el("a", { className: "link", href: `/api/papers/${p.job_id}/paper.pdf`, target: "_blank", rel: "noopener",
      textContent: "প্রশ্নপত্র (PDF)" }));
    if (p.has_key) {
      add(el("a", { className: "link", href: `/api/papers/${p.job_id}/key.pdf`, target: "_blank", rel: "noopener",
        textContent: "উত্তরসংকেত (PDF)" }));
    }
  } else {
    add(el("span", { className: "paper-gone", textContent: "ফাইলগুলি আর নেই।" }));
  }
  const del = el("button", { type: "button", className: "link paper-delete", textContent: "মুছুন" });
  del.setAttribute("aria-label", `${title}: মুছুন`);
  del.addEventListener("click", async () => {
    if (!confirm(`${title} প্রশ্নপত্রটি মুছে ফেলবেন? এটি আর ফেরত আনা যাবে না।`)) return;
    const { res, data } = await call(`/api/papers/${p.job_id}`, { method: "DELETE" });
    if (handleAuthStatus(res)) return;
    if (!res.ok) return showMessage($("history-error"), data?.detail || "মোছা যায়নি।");
    card.remove();
    paperPages.offset = Math.max(0, paperPages.offset - 1);
  });
  add(del);
  return card;
}

async function reopen(jobId) {
  let res, data;
  try { ({ res, data } = await call(`/api/papers/${jobId}`)); } catch {
    return showMessage($("history-error"), "সার্ভারে পৌঁছানো যায়নি।");
  }
  if (handleAuthStatus(res)) return;
  if (!res.ok || data.status !== "done") {
    return showMessage($("history-error"), data?.detail || "প্রশ্নপত্রটি খোলা যায়নি।");
  }
  showResult(data);
}

$("open-history").addEventListener("click", openHistory);
$("tab-new").addEventListener("click", () => showView(formView));
$("history-start").addEventListener("click", () => showView("form"));
document.addEventListener("click", (e) => {   // close the account menu when tapping elsewhere
  if ($("account").open && !$("account").contains(e.target)) $("account").open = false;
});
$("result-history").addEventListener("click", openHistory);
$("history-more").addEventListener("click", loadPapers);

// ---------- result ----------

function showResult(data) {
  const p = data.paper;
  shownPaper = p;
  const questions = p.sections.reduce((n, s) => n + s.questions.length, 0);
  $("result-meta").textContent =
    `${CLASS_NAMES[p.class_level]} শ্রেণি${p.semester ? `, ${SEMESTER_NAMES[p.semester]} সেমিস্টার` : ""}, ` +
    `${p.subject} (${p.topic})। ` +
    `পূর্ণমান ${bn(p.full_marks)}, সময় ${durationLabel(p.duration_minutes)}, ${bn(questions)}টি প্রশ্ন।`;

  const cost = data.cost;
  $("result-cost").hidden = !cost;
  if (cost && !cost.api_calls) {
    $("result-cost").textContent = "প্রশ্নভাণ্ডার থেকে তৈরি, কোনো API খরচ নেই।";
  } else if (cost) {
    $("result-cost").textContent =
      `আনুমানিক API খরচ: প্রায় ₹${bn(cost.inr.toFixed(2))} (US$${cost.usd.toFixed(3)})` +
      (cost.api_calls > 1 ? `, সংশোধনসহ ${bn(cost.api_calls)} বার অনুরোধ।` : "।");
  }

  $("dl-paper").href = data.paper_url;
  $("dl-key").hidden = !data.key_url;
  if (data.key_url) $("dl-key").href = data.key_url;

  renderPreview(p);
  showView("result");
  $("result").focus({ preventScroll: true });
  window.scrollTo({ top: 0 });
}

function renderPreview(p) {
  const isBn = p.language === "bn";
  const num = (x) => (isBn ? bn(x) : String(x));
  const OPT = isBn ? ["ক", "খ", "গ", "ঘ"] : ["a", "b", "c", "d"];
  const frag = document.createDocumentFragment();

  for (const s of p.sections) {
    const sec = el("section", { className: "pv-section", lang: p.language }, el("h3", { textContent: s.title }));
    if (s.attempt) {
      sec.append(el("p", {
        className: "pv-note",
        textContent: isBn ? `যে-কোনো ${bn(s.attempt)}টি প্রশ্নের উত্তর দিতে হবে।` : `Answer any ${s.attempt}.`,
      }));
    }
    for (const q of s.questions) {
      sec.append(questionRow(q, num, OPT, true));
      if (q.or_question) {
        sec.append(
          el("div", { className: "pv-q" }, el("span"), el("span", { className: "pv-or", textContent: isBn ? "অথবা" : "OR" })),
          questionRow(q.or_question, num, OPT, false),
        );
      }
    }
    frag.append(sec);
  }
  $("preview").replaceChildren(frag);
}

function questionRow(q, num, OPT, showNumber) {
  const body = el("div", {}, ...rich(q.text));
  if (q.math) body.append(el("div", { className: "opts", textContent: q.math }));
  if (q.options) {
    body.append(el("div", { className: "opts" }, ...q.options.flatMap((x, i) => [i ? "   " : "", `(${OPT[i]})\u00a0`, ...rich(x)])));
  }
  return el("div", { className: "pv-q" },
    el("span", { className: "n", textContent: showNumber ? num(q.number) : "" }),
    body,
    el("span", { className: "m", textContent: num(q.marks) }),
  );
}

$("again").addEventListener("click", () => {
  showView("form");
  $("topic").focus();
  window.scrollTo({ top: 0 });
});

// ---------- figures: the shapes app/diagrams.py computes, drawn as SVG (the PDF draws the same shapes) ----------

const SVG_NS = "http://www.w3.org/2000/svg";
const ANCHORS = {   // side of the point -> [text-anchor, dominant-baseline, dx, dy] in units
  c: ["middle", "central", 0, 0], n: ["middle", "auto", 0, -0.12], s: ["middle", "hanging", 0, 0.12],
  e: ["start", "central", 0.12, 0], w: ["end", "central", -0.12, 0],
  ne: ["start", "auto", 0.12, -0.12], nw: ["end", "auto", -0.12, -0.12],
  se: ["start", "hanging", 0.12, 0.12], sw: ["end", "hanging", -0.12, 0.12],
};

function figureSvg(fig, digits = String) {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("viewBox", `0 0 ${fig.w} ${fig.h}`);
  svg.setAttribute("class", fig.side ? "q-figure q-figure-side" : "q-figure");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", "প্রশ্নের চিত্র");
  svg.style.width = `min(100%, ${fig.cm * 2.2}rem)`;
  const unit = fig.w / (fig.cm / 2.54 * 72);          // SVG units per pt at the printed width
  const make = (tag, attrs) => {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    svg.append(node);
    return node;
  };
  for (const it of fig.items) {
    if (it.t === "l") {
      make("polyline", {
        points: it.p.map((p) => p.join(",")).join(" "), fill: "none", stroke: "currentColor",
        "stroke-width": it.s * unit, "stroke-dasharray": it.d ? `${4 * unit} ${3 * unit}` : "none",
        "stroke-linejoin": "round",
      });
    } else if (it.t === "g") {
      make("polygon", {
        points: it.p.map((p) => p.join(",")).join(" "),
        fill: it.f ? "currentColor" : "none", stroke: it.f ? "none" : "currentColor", "stroke-width": 0.8 * unit,
      });
    } else if (it.t === "c") {
      make("circle", {
        cx: it.c[0], cy: it.c[1], r: it.r,
        fill: it.f ? "currentColor" : "none", stroke: "currentColor", "stroke-width": 0.8 * unit,
      });
    } else if (it.t === "x") {
      const [anchor, baseline, dx, dy] = ANCHORS[it.a] || ANCHORS.c;
      const text = make("text", {
        x: it.p[0] + dx, y: it.p[1] + dy, "text-anchor": anchor, "dominant-baseline": baseline,
        "font-size": 9 * unit, fill: "currentColor",
      });
      text.textContent = it.n ? digits(it.s) : it.s;
    }
  }
  return svg;
}

// ---------- প্রশ্নভাণ্ডার: the shared question bank ----------

const GROUP_LABELS = { mcq: "MCQ", very_short: "অতি সংক্ষিপ্ত", short: "সংক্ষিপ্ত", long: "রচনাধর্মী" };
const LEVEL_LABELS = { easy: "সহজ", medium: "মাঝারি", hard: "কঠিন" };
const bankState = {
  class_level: null, subject: null, semester: "", chapter: "", group: "", difficulty: "", q: "", sort: "chapter",
  offset: 0, total: 0, pageSize: 30, request: 0,
};
const basket = new Map();   // question id -> question; all from one class + subject

function openBank() {
  showView("bank");
  if (!$("bank-classes").childElementCount) {
    $("bank-classes").replaceChildren(...meta.classes.map((c) => chip("bank-class", c.class_level, bn(c.class_level))));
    $("basket-duration").replaceChildren(...DURATIONS.map((d) => new Option(durationLabel(d), d)));
    const cls = Number(checked("class")) || null;
    if (cls) { check("bank-class", cls); bankState.class_level = cls; renderBankSubjects(checked("subject")); }
  }
  if (bankState.class_level && bankState.subject) loadBank(true);
}

function renderBankSubjects(preferred) {
  const entry = meta.classes.find((c) => c.class_level === bankState.class_level);
  $("bank-subject-field").hidden = !entry;
  if (!entry) return;
  $("bank-subjects").replaceChildren(...entry.subjects.map((s) => chip("bank-subject", s.key, s.bn)));
  const subject = entry.subjects.some((s) => s.key === preferred) ? preferred : null;
  bankState.subject = subject;
  if (subject) check("bank-subject", subject);
  $("bank-semester-field").hidden = !entry.semesters.length;
  $("bank-semester").replaceChildren(new Option("সব সেমিস্টার", ""),
    ...entry.semesters.map((s) => new Option(s.label_bn, s.semester)));
  bankState.semester = "";
  $("bank-more-filters").hidden = !subject;
}

function resetBankFilters() {
  Object.assign(bankState, { chapter: "", group: "", difficulty: "", q: "" });
  $("bank-search").value = "";
}

function confirmBasketReset() {
  if (!basket.size) return true;
  if (!confirm("শ্রেণি বা বিষয় বদলালে বাছাই করা প্রশ্নগুলি মুছে যাবে। বদলাবেন?")) return false;
  basket.clear();
  updateBasket();
  return true;
}

$("bank").addEventListener("change", (e) => {
  const t = e.target;
  if (t.name === "bank-class") {
    if (!confirmBasketReset()) { check("bank-class", bankState.class_level); return; }
    bankState.class_level = Number(t.value);
    resetBankFilters();
    renderBankSubjects(bankState.subject);
    $("bank-list").replaceChildren();
    $("bank-table-wrap").hidden = true;
    $("bank-count").textContent = bankState.subject ? "" : "এবার বিষয় বেছে নিন।";
    if (bankState.subject) loadBank(true);
  } else if (t.name === "bank-subject") {
    if (!confirmBasketReset()) { check("bank-subject", bankState.subject); return; }
    bankState.subject = t.value;
    resetBankFilters();
    $("bank-more-filters").hidden = false;
    loadBank(true);
  } else if (t.id === "bank-semester") {
    bankState.semester = t.value; bankState.chapter = ""; loadBank(true);
  } else if (t.id === "bank-chapter") {
    bankState.chapter = t.value; loadBank(true);
  } else if (t.name === "bank-group") {
    bankState.group = t.value; loadBank(true);
  } else if (t.name === "bank-level") {
    bankState.difficulty = t.value; loadBank(true);
  } else if (t.classList.contains("pick-input")) {
    togglePick(Number(t.value), t.checked);
  }
});

let searchTimer = null;
$("bank-search").addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => { bankState.q = $("bank-search").value.trim(); loadBank(true); }, 350);
});

const bankResults = new Map();   // id -> question for everything currently listed

async function loadBank(reset) {
  if (!bankState.class_level || !bankState.subject) return;
  if (reset) { bankState.offset = 0; bankResults.clear(); }
  const ticket = ++bankState.request;
  const params = new URLSearchParams({ class_level: bankState.class_level, subject: bankState.subject,
    limit: bankState.pageSize, offset: bankState.offset });
  for (const k of ["semester", "chapter", "group", "difficulty", "q"]) if (bankState[k]) params.set(k, bankState[k]);
  params.set("sort", bankState.sort);
  $("bank-error").hidden = true;
  let res, data;
  try { ({ res, data } = await call(`/api/bank?${params}`)); } catch {
    return showMessage($("bank-error"), "সার্ভারে পৌঁছানো যায়নি।");
  }
  if (ticket !== bankState.request) return;   // a newer search has started
  if (handleAuthStatus(res)) return;
  if (!res.ok) return showMessage($("bank-error"), "প্রশ্নগুলি আনা যায়নি।");

  renderBankFacets(data.facets);
  bankState.total = data.total;
  bankState.offset += data.questions.length;
  const start = bankResults.size;
  for (const q of data.questions) bankResults.set(q.id, q);
  const rows = data.questions.map((q, i) => bankRow(q, start + i + 1));
  if (reset) $("bank-list").replaceChildren(...rows); else $("bank-list").append(...rows);
  $("bank-table-wrap").hidden = bankResults.size === 0;
  $("bank-admin-col").hidden = me?.role !== "admin";
  syncPickAll();
  $("bank-more").hidden = bankState.offset >= data.total;
  $("bank-count").textContent = !data.facets.total
    ? "এই শ্রেণি আর বিষয়ের প্রশ্ন এখনও ভাণ্ডারে নেই। প্রশ্নপত্র তৈরি হলে প্রশ্নগুলি এখানে জমা হবে।"
    : data.total
      ? `${bn(data.total)}টি প্রশ্ন${data.total < data.facets.total ? ` (মোট ${bn(data.facets.total)}টির মধ্যে)` : ""}।`
      : "এই বাছাইয়ে কোনো প্রশ্ন নেই। ছাঁকনি একটু বদলে দেখুন।";
}

function renderBankFacets(f) {
  const chapterSel = $("bank-chapter");
  chapterSel.replaceChildren(new Option(`সব অধ্যায় (${bn(f.total)})`, ""),
    ...f.chapters.map((c) => new Option(`${c.chapter || "অধ্যায় জানা নেই"} (${bn(c.count)})`, c.chapter)));
  chapterSel.value = bankState.chapter;
  $("bank-groups").replaceChildren(chip("bank-group", "", "সব"),
    ...Object.entries(GROUP_LABELS).filter(([g]) => f.groups[g])
      .map(([g, label]) => chip("bank-group", g, `${label} ${bn(f.groups[g])}`)));
  check("bank-group", bankState.group);
  $("bank-levels").replaceChildren(chip("bank-level", "", "সব"),
    ...Object.entries(LEVEL_LABELS).filter(([d]) => f.difficulties[d])
      .map(([d, label]) => chip("bank-level", d, `${label} ${bn(f.difficulties[d])}`)));
  check("bank-level", bankState.difficulty);
}

/** One question as a table row. On phones the cells stack, each with its column name (data-label). */
function bankRow(q, n) {
  const isBn = q.language === "bn";
  const OPT = isBn ? ["ক", "খ", "গ", "ঘ"] : ["a", "b", "c", "d"];
  const pick = el("input", { type: "checkbox", className: "pick-input", value: q.id, checked: basket.has(q.id) });
  pick.setAttribute("aria-label", `প্রশ্ন ${bn(n)} বাছাই`);

  const body = el("td", { className: "col-q", lang: q.language },
    el("p", { className: "bank-text" }, ...rich(q.text)));
  if (q.math) body.append(el("p", { className: "bank-math", textContent: q.math }));
  if (q.figure) body.append(figureSvg(q.figure, isBn ? bn : String));
  if (q.parts?.length) {
    body.append(el("ol", { className: "bank-parts" }, ...q.parts.map((part, k) => el("li", {},
      el("span", { className: "pa-pl", textContent: `(${OPT[k]})` }),
      el("span", {}, ...rich(part.text)),
      el("span", { className: "bank-part-m", textContent: isBn ? bn(part.marks) : String(part.marks) })))));
  }
  if (q.options) {
    body.append(el("div", { className: "bank-options" },
      ...q.options.map((o, i) => el("span", {}, `(${OPT[i]})\u00a0`, ...rich(o)))));
  }
  const partAnswers = (q.parts || []).filter((part) => part.answer)
    .map((part) => `(${OPT[q.parts.indexOf(part)]}) ${part.answer}`);
  const answer = [q.answer, ...partAnswers].filter(Boolean).join("\n");
  if (answer) {
    body.append(el("details", { className: "bank-answer" },
      el("summary", { textContent: "উত্তর দেখুন" }), el("p", {}, ...rich(answer))));
  }
  const cell = (className, label, text) => {
    const td = el("td", { className, textContent: text });
    td.dataset.label = label;
    return td;
  };
  const row = el("tr", { className: `bank-q${basket.has(q.id) ? " picked" : ""}` },
    el("td", { className: "col-pick" }, pick),
    cell("col-n", "ক্রম", bn(n)),
    body,
    cell("col-chapter", "অধ্যায়", q.chapter || "জানা নেই"),
    cell("col-type", "ধরন", GROUP_LABELS[q.group] || q.type),
    cell("col-level", "কাঠিন্য", LEVEL_LABELS[q.difficulty] || q.difficulty),
    cell("col-marks", "নম্বর", bn(q.marks)),
  );
  row.dataset.id = q.id;
  if (me?.role === "admin") {
    const del = el("button", { type: "button", className: "link paper-delete", textContent: "সরান" });
    del.setAttribute("aria-label", `প্রশ্ন ${bn(n)} ভাণ্ডার থেকে সরান`);
    del.addEventListener("click", async () => {
      if (!confirm("প্রশ্নটি ভাণ্ডার থেকে সরাবেন? যে প্রশ্নপত্রে এটি আছে সেগুলি বদলাবে না।")) return;
      const { res, data } = await call(`/api/bank/${q.id}`, { method: "DELETE" });
      if (handleAuthStatus(res)) return;
      if (!res.ok) return showMessage($("bank-error"), data?.detail || "সরানো যায়নি।");
      basket.delete(q.id);
      bankResults.delete(q.id);
      updateBasket();
      row.remove();
    });
    row.append(el("td", { className: "col-admin" }, del));
  }
  return row;
}

/** The header checkbox: ticked when every listed question is picked, mixed when some are. */
function syncPickAll() {
  const boxes = [...document.querySelectorAll("#bank-list .pick-input")];
  const on = boxes.filter((b) => b.checked).length;
  $("bank-pick-all").checked = boxes.length > 0 && on === boxes.length;
  $("bank-pick-all").indeterminate = on > 0 && on < boxes.length;
}

$("bank-pick-all").addEventListener("change", (e) => {
  e.stopPropagation();
  const on = $("bank-pick-all").checked;
  for (const box of document.querySelectorAll("#bank-list .pick-input")) {
    if (box.checked !== on) { box.checked = on; togglePick(Number(box.value), on); }
  }
});

// Column sorting: first click sorts ascending; marks and difficulty toggle on a second click.
for (const button of document.querySelectorAll(".bank-table .sort")) {
  button.addEventListener("click", () => {
    const key = button.dataset.sort;
    const toggles = key === "marks" || key === "difficulty";
    bankState.sort = toggles && bankState.sort === key ? `-${key}` : key;
    for (const th of document.querySelectorAll(".bank-table th[aria-sort]")) {
      const k = th.querySelector(".sort").dataset.sort;
      th.setAttribute("aria-sort", bankState.sort === k ? "ascending" : bankState.sort === `-${k}` ? "descending" : "none");
    }
    loadBank(true);
  });
}

function togglePick(id, on) {
  const q = bankResults.get(id);
  if (on && q) basket.set(id, q); else basket.delete(id);
  document.querySelector(`.bank-q[data-id="${id}"]`)?.classList.toggle("picked", on);
  updateBasket();
  syncPickAll();
}

function basketMarks() { return [...basket.values()].reduce((n, q) => n + q.marks, 0); }

function updateBasket() {
  const n = basket.size;
  $("basket").hidden = n === 0;
  $("basket-error").hidden = true;
  if (!n) { $("basket-options").hidden = true; $("basket-build").textContent = "প্রশ্নপত্র বানান"; return; }
  const marks = basketMarks();
  let text = `${bn(n)}টি প্রশ্ন বাছাই, মোট ${bn(marks)} নম্বর।`;
  if (marks < 5) text += " প্রশ্নপত্রের জন্য অন্তত ৫ নম্বর লাগবে।";
  if (marks > 100) text += " পূর্ণমান ১০০-র বেশি হতে পারে না।";
  $("basket-summary").textContent = text;
  $("basket-summary").dataset.status = marks < 5 || marks > 100 ? "bad" : "ok";
  if ($("basket-options").hidden) $("basket-duration").value = defaultDuration(marks);
}

$("basket-clear").addEventListener("click", () => {
  basket.clear();
  for (const input of document.querySelectorAll(".pick-input")) input.checked = false;
  for (const card of document.querySelectorAll(".bank-q.picked")) card.classList.remove("picked");
  syncPickAll();
  updateBasket();
});

$("basket-build").addEventListener("click", async () => {
  if ($("basket-options").hidden) {   // first tap: show the options; second tap: build
    $("basket-options").hidden = false;
    $("basket-exam").value = $("basket-exam").value || $("exam").value;
    check("basket-font", checked("font") || "sans");
    check("basket-page", checked("page") || "a4");
    $("basket-build").textContent = "এখনই প্রশ্নপত্র বানান";
    return;
  }
  const marks = basketMarks();
  if (marks < 5 || marks > 100) return showMessage($("basket-error"), "পূর্ণমান ৫ থেকে ১০০-র মধ্যে হতে হবে।");
  $("basket-build").disabled = true;
  try {
    const { res, data } = await call("/api/bank/papers", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question_ids: [...basket.keys()],
        duration_minutes: Number($("basket-duration").value),
        exam_name: $("basket-exam").value.trim() || null,
        school_name: $("school").value.trim() || null,
        font: checked("basket-font"),
        page_size: checked("basket-page") || "a4",
        include_answer_key: $("basket-key").checked,
      }),
    });
    if (handleAuthStatus(res)) return;
    if (!res.ok) {
      return showMessage($("basket-error"), typeof data?.detail === "string" ? data.detail : "প্রশ্নপত্র বানানো যায়নি।");
    }
    $("basket-clear").click();
    showResult(data);
  } catch {
    showMessage($("basket-error"), "সার্ভারে পৌঁছানো যায়নি।");
  } finally {
    $("basket-build").disabled = false;
  }
});

$("open-bank").addEventListener("click", openBank);
$("bank-more").addEventListener("click", () => loadBank(false));

// ---------- desktop: the question paper, drawn live (CSS hides it on phones) ----------

let shownPaper = null;   // the finished paper shown on the result screen

function renderPaperPreview() {
  const sheet = $("paper-a4");
  if (!sheet) return;
  const finished = formView === "result" && shownPaper;
  sheet.classList.toggle("writing", formView === "working");
  sheet.classList.toggle("outline", !finished);
  const font = finished ? (shownPaper.font || (shownPaper.language === "en" ? "serif" : "sans")) : checked("font");
  sheet.classList.toggle("serif", font === "serif");
  const page = finished ? (shownPaper.page_size || "a4") : (checked("page") || "a4");
  for (const size of ["a5", "b5"]) sheet.classList.toggle(`page-${size}`, page === size);
  // The outline is a visual sketch; only the finished paper is real content for screen readers.
  if (finished) sheet.removeAttribute("aria-hidden"); else sheet.setAttribute("aria-hidden", "true");
  $("paper-pane-note").textContent = finished
    ? "তৈরি হওয়া প্রশ্নপত্র। ছাপার PDF বাঁ দিক থেকে খুলুন।"
    : formView === "working"
      ? "প্রশ্নপত্র লেখা হচ্ছে…"
      : "আপনার বাছাই অনুযায়ী প্রশ্নপত্রের কাঠামো। প্রশ্নগুলি তৈরি হলে এখানে দেখা যাবে।";
  sheet.replaceChildren(...(finished ? paperFromResult(shownPaper) : paperOutline()));
}

function paperHead({ board, school, exam, title, topic, minutes, marks }) {
  const head = el("header", { className: "pa-head" });
  if (school) head.append(el("p", { className: "pa-school", textContent: school }));
  head.append(el("p", { className: school ? "pa-board" : "pa-board pa-board-big", textContent: board }));
  if (exam) head.append(el("p", { className: "pa-exam", textContent: exam }));
  head.append(el("p", { className: "pa-title", textContent: title }));
  if (topic) head.append(el("p", { className: "pa-topic", textContent: topic }));
  const facts = el("div", { className: "pa-facts" },
    el("span", { textContent: `সময়: ${minutes ? durationLabel(minutes) : "—"}` }),
    el("span", { textContent: `পূর্ণমান: ${marks ? bn(marks) : "—"}` }));
  return [head, facts];
}

function sectionHead(title, calc, note) {
  const nodes = [el("div", { className: "pa-section-head" },
    el("span"), el("h3", { textContent: title }), el("span", { className: "pa-calc", textContent: calc || "" }))];
  if (note) nodes.push(el("p", { className: "pa-note", textContent: note }));
  return nodes;
}

/** The paper as it will be laid out: header from the form, sections from the breakdown, ghost lines for questions. */
function paperOutline() {
  const entry = classEntry();
  const subject = subjectInfo();
  const sem = currentSemester();
  const scope = checked("scope");
  const topic = scope === "syllabus"
    ? (sem ? `${sem.label_bn}ের সম্পূর্ণ পাঠ্যক্রম` : "সম্পূর্ণ পাঠ্যক্রম")
    : $("topic").value.trim();
  const nodes = paperHead({
    board: entry ? BOARD_NAMES[entry.board] : "পর্ষদ",
    school: $("school").value.trim(),
    exam: $("exam").value.trim(),
    title: entry
      ? `${CLASS_NAMES[entry.class_level]} শ্রেণি${sem ? `, ${sem.label_bn}` : ""} — ${subject ? subject.bn : "বিষয়"}`
      : "শ্রেণি — বিষয়",
    topic: topic ? `বিষয়বস্তু: ${topic}` : "",
    minutes: entry && subject ? minutes() : null,
    marks: entry && subject ? fullMarks() : null,
  });
  if (!entry || !subject || !scheme.sections.length) {
    nodes.push(el("p", { className: "pa-empty", textContent: "বাঁ দিকে শ্রেণি আর বিষয় বেছে নিলে এখানে প্রশ্নপত্রের কাঠামো দেখা যাবে।" }));
    return nodes;
  }
  let longNumber = scheme.sections.filter((s) => s.kind !== "long").length + 1;
  scheme.sections.forEach((s, i) => {
    const total = s.count + s.extra;
    nodes.push(...sectionHead(`বিভাগ - ${SECTION_LETTERS[i]}`,
      `${bn(s.marks_each)} × ${bn(s.count)} = ${bn(s.marks_each * s.count)}`,
      s.extra ? `যে-কোনো ${bn(s.count)}টি প্রশ্নের উত্তর দাও।` : null));
    const wholeNumbers = s.kind === "long" && i === scheme.sections.length - 1 && scheme.sections.length > 1;
    const layout = splitLayout(s);
    for (let q = 1; q <= total; q++) {
      const number = wholeNumbers ? `${bn(longNumber++)}.` : `${bn(i + 1)}.${bn(q)}`;
      const split = layout[q - 1];
      if (split) {
        nodes.push(ghostSplit(number, s, split, i * 31 + q));
        continue;
      }
      nodes.push(ghostQuestion(number, { ...s, kind: kindAt(s, q) }, i * 31 + q));
      if (q <= s.or_questions) {
        nodes.push(el("p", { className: "pa-or", textContent: "অথবা" }), ghostQuestion("", s, i * 31 + q + 17));
      }
    }
  });
  return nodes;
}

function ghostQuestion(number, s, seed) {
  // Deterministic "random" line lengths so the sheet doesn't jump around as you edit.
  const width = (k) => 55 + ((seed * 37 + k * 23) % 40);
  const lines = s.kind === "long" ? 3 : s.kind === "short" ? 2 : 1;
  const body = el("div", { className: "pa-body" },
    ...Array.from({ length: lines }, (_, k) => el("span", { className: "ghost", style: `width:${k === lines - 1 ? width(k) : 96}%` })));
  if (s.kind === "mcq") {
    body.append(el("div", { className: "pa-options ghost-options" },
      ...["ক", "খ", "গ", "ঘ"].map((o) => el("span", { textContent: `(${o})` }, el("span", { className: "ghost ghost-opt" })))));
  }
  return el("div", { className: "pa-q" },
    el("span", { className: "pa-n", textContent: number }), body,
    el("span", { className: "pa-m", textContent: bn(s.marks_each) }));
}

function ghostSplit(number, s, marks, seed) {
  const stem = el("div", { className: "pa-q" },
    el("span", { className: "pa-n", textContent: number }),
    el("div", { className: "pa-body" }, el("span", { className: "ghost", style: `width:${40 + (seed * 13) % 30}%` })),
    el("span", { className: "pa-m" }));
  const parts = marks.map((m, k) => el("div", { className: "pa-q pa-part" },
    el("span", { className: "pa-n" }),
    el("div", { className: "pa-body" }, el("span", { className: "pa-pl", textContent: `(${PART_LABELS_BN[k]})` }),
      el("span", { className: "ghost", style: `width:${50 + ((seed + k) * 29) % 40}%` })),
    el("span", { className: "pa-m", textContent: bn(m) })));
  return el("div", { className: "pa-group" }, stem, ...parts);
}

/** The finished paper with its real questions. */
function paperFromResult(p) {
  const isBn = p.language === "bn";
  const num = (x) => (isBn ? bn(x) : String(x));
  const OPT = isBn ? ["ক", "খ", "গ", "ঘ"] : ["a", "b", "c", "d"];
  const nodes = paperHead({
    board: BOARD_NAMES[p.board] || p.board,
    school: p.school_name, exam: p.exam_name,
    title: `${CLASS_NAMES[p.class_level]} শ্রেণি${p.semester ? `, ${SEMESTER_NAMES[p.semester]} সেমিস্টার` : ""} — ${p.subject}`,
    topic: `বিষয়বস্তু: ${p.topic}`,
    minutes: p.duration_minutes, marks: p.full_marks,
  });
  if (p.general_instructions?.length) {
    nodes.push(el("ul", { className: "pa-instructions" }, ...p.general_instructions.map((x) => el("li", { textContent: x }))));
  }
  for (const s of p.sections) {
    const marks = [...new Set(s.questions.map((q) => q.marks))];
    const counted = s.attempt || s.questions.length;
    nodes.push(...sectionHead(s.title,
      marks.length === 1 ? `${num(marks[0])} × ${num(counted)} = ${num(marks[0] * counted)}` : "",
      [s.attempt ? (isBn ? `যে-কোনো ${bn(s.attempt)}টি প্রশ্নের উত্তর দাও।` : `Answer any ${s.attempt}.`) : "", s.instructions || ""]
        .filter(Boolean).join(" ")));
    for (const q of s.questions) {
      nodes.push(realQuestion(q, /^\d+$/.test(q.number) ? `${num(q.number)}.` : num(q.number), num, OPT));
      if (q.or_question) {
        nodes.push(el("p", { className: "pa-or", textContent: isBn ? "অথবা" : "OR" }), realQuestion(q.or_question, "", num, OPT));
      }
    }
  }
  return nodes;
}

function realQuestion(q, number, num, OPT) {
  const body = el("div", { className: "pa-body" }, el("p", { className: "pa-text" }, ...rich(q.text)));
  if (q.math) body.append(el("p", { className: "pa-math", textContent: q.math }));
  if (q.figure) body.append(figureSvg(q.figure, num));
  if (q.options) {
    body.append(el("div", { className: "pa-options" },
      ...q.options.map((o, i) => el("span", {}, `(${OPT[i]})\u00a0`, ...rich(o)))));
  }
  const parts = q.parts || [];
  const main = el("div", { className: "pa-q" },
    el("span", { className: "pa-n", textContent: number }), body,
    el("span", { className: "pa-m", textContent: parts.length ? "" : num(q.marks) }));
  if (!parts.length) return main;
  const labels = OPT;   // (ক)(খ)… in Bengali papers, (a)(b)… in English ones, like the options
  return el("div", { className: "pa-group" }, main, ...parts.map((part, k) => el("div", { className: "pa-q pa-part" },
    el("span", { className: "pa-n" }),
    el("div", { className: "pa-body" }, el("span", { className: "pa-pl", textContent: `(${labels[k]})` }),
      el("span", {}, ...rich(part.text))),
    el("span", { className: "pa-m", textContent: num(part.marks) }))));
}

for (const id of ["school", "exam"]) $(id).addEventListener("input", renderPaperPreview);

// ---------- boot ----------

(async function init() {
  renderMarks();
  updateSummary();
  try {
    ({ data: meta } = await call("/api/meta"));
  } catch {
    showError("সার্ভার থেকে শ্রেণি ও বিষয়ের তালিকা আনা যায়নি। পাতাটি আবার খুলুন।");
    return;
  }
  renderClasses();
  restore();

  let session = { auth_required: false, signed_in: true, user: null };
  try { ({ data: session } = await call("/api/session")); } catch { /* treat as signed in; API calls will say otherwise */ }
  authRequired = session?.auth_required !== false;
  if (session?.auth_required && !session.signed_in) return showSignIn();
  setMe(session?.user);
  showApp();
  if (me?.must_change_password) return;

  const job = loadJob();
  if (job && Date.now() - job.started < 15 * 60 * 1000) pollJob(job);
  else clearJob();
})();
