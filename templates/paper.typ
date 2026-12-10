// Question paper template for WBBSE / WBCHSE (Bengali medium by default).
// Data comes from paper.json (written by app/render.py); never put LLM output into this file.
//
//   typst compile --root <job_dir> --input mode=paper paper.typ paper.pdf
//   typst compile --root <job_dir> --input mode=key   paper.typ key.pdf

#let mode = sys.inputs.at("mode", default: "paper")
#let p = json(sys.inputs.at("data", default: "paper.json"))

// Page size: A4 (default), or the smaller A5 / ISO B5 with every text size and margin scaled down.
#let page-size = p.at("page_size", default: none)
#let page-size = if page-size in ("a5", "b5") { page-size } else { "a4" }
#let k = (a4: 1.0, b5: 0.91, a5: 0.85).at(page-size)
#let pt(x) = x * k * 1pt
#let is-bn = p.language == "bn"

// ---------- language helpers ----------

#let bn-digits = ("০", "১", "২", "৩", "৪", "৫", "৬", "৭", "৮", "৯")
#let num(x) = {
  let s = str(x)
  if is-bn { s.replace(regex("[0-9]"), m => bn-digits.at(int(m.text))) } else { s }
}

#let L = if is-bn {
  (
    full-marks: "পূর্ণমান",
    time: "সময়",
    hour: "ঘণ্টা",
    minute: "মিনিট",
    or-word: "অথবা",
    instructions: "সাধারণ নির্দেশাবলি",
    answer-key: "উত্তরসংকেত",
    topic: "বিষয়বস্তু",
    attempt: n => [যে-কোনো #num(n)টি প্রশ্নের উত্তর দাও।],
    no-answer: "—",
    opt: ("ক", "খ", "গ", "ঘ"),
  )
} else {
  (
    full-marks: "Full Marks",
    time: "Time",
    hour: "Hour",
    minute: "Minutes",
    or-word: "OR",
    instructions: "General Instructions",
    answer-key: "Answer Key",
    topic: "Topic",
    attempt: n => [Answer any #n questions.],
    no-answer: "—",
    opt: ("a", "b", "c", "d"),
  )
}

#let bn-class = (
  "5": "পঞ্চম", "6": "ষষ্ঠ", "7": "সপ্তম", "8": "অষ্টম",
  "9": "নবম", "10": "দশম", "11": "একাদশ", "12": "দ্বাদশ",
)
#let semester = p.at("semester", default: none)
#let class-label = {
  let c = if is-bn { bn-class.at(str(p.class_level)) + " শ্রেণি" } else { "Class " + numbering("I", p.class_level) }
  if semester == none { c } else if is-bn {
    c + ", " + ("প্রথম", "দ্বিতীয়", "তৃতীয়", "চতুর্থ").at(semester - 1) + " সেমিস্টার"
  } else {
    c + ", Semester " + numbering("I", semester)
  }
}

#let duration-label = {
  let h = calc.div-euclid(p.duration_minutes, 60)
  let m = calc.rem(p.duration_minutes, 60)
  let parts = ()
  if h > 0 { parts.push(num(h) + " " + L.hour) }
  if m > 0 { parts.push(num(m) + " " + L.minute) }
  parts.join(" ")
}

#let opt-or-none(d, key) = {
  let v = d.at(key, default: none)
  if v == "" { none } else { v }
}

// ---------- page setup ----------

#set document(title: p.subject + " — " + p.topic)
#set page(
  paper: (a4: "a4", b5: "iso-b5", a5: "a5").at(page-size),
  margin: (
    a4: (x: 1.8cm, top: 1.6cm, bottom: 1.8cm),
    b5: (x: 1.5cm, top: 1.4cm, bottom: 1.5cm),
    a5: (x: 1.2cm, top: 1.1cm, bottom: 1.3cm),
  ).at(page-size),
  footer: context align(center, text(pt(9), num(counter(page).get().first()))),
)
// Typeface: "sans" = Noto Sans Bengali (+ Noto Sans for Latin), "serif" = Noto Serif Bengali (+ Libertinus
// Serif, built into typst). Default: sans for Bengali papers, serif for English ones.
#let font-choice = p.at("font", default: none)
#let serif = if font-choice == none { not is-bn } else { font-choice == "serif" }
#let bengali-font = if serif { "Noto Serif Bengali" } else { "Noto Sans Bengali" }
#let latin-font = if serif { "Libertinus Serif" } else { "Noto Sans" }
#set text(
  font: if is-bn { (bengali-font, latin-font) } else { (latin-font, bengali-font) },
  size: pt(11.5),
  lang: p.language,
)
#set par(justify: false, leading: 0.75em)

// Unicode super/subscript characters (10⁻²³, CO₂) are missing from some Bengali fonts (Nirmala UI has no ⁻ ⁰).
// Render them as real super/subscripts of ordinary characters so every font works.
#let sup-map = (
  "⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4", "⁵": "5", "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9",
  "⁻": "−", "⁺": "+", "ⁿ": "n",
)
#let sub-map = (
  "₀": "0", "₁": "1", "₂": "2", "₃": "3", "₄": "4", "₅": "5", "₆": "6", "₇": "7", "₈": "8", "₉": "9",
  "₋": "−", "₊": "+",
)
#let unmap(s, m) = s.clusters().map(c => m.at(c, default: c)).join()
#show regex("[⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺ⁿ]+"): it => super(typographic: false, unmap(it.text, sup-map))
#show regex("[₀₁₂₃₄₅₆₇₈₉₋₊]+"): it => sub(typographic: false, unmap(it.text, sub-map))

// ---------- header ----------

#let header(subtitle: none) = {
  align(center, {
    let school = opt-or-none(p, "school_name")
    if school != none {
      text(pt(16), weight: "bold", school)
      linebreak()
    }
    text(if school != none { pt(11) } else { pt(14) }, weight: "bold", p.at("board_name", default: p.board))
    let exam = opt-or-none(p, "exam_name")
    if exam != none {
      linebreak()
      text(pt(12), exam)
    }
    linebreak()
    text(pt(13), weight: "bold", class-label + " — " + p.subject)
    if subtitle != none {
      linebreak()
      text(pt(12), weight: "bold", subtitle)
    }
    linebreak()
    text(pt(10), style: "italic", L.topic + ": " + p.topic)
  })
  v(0.3em)
  grid(
    columns: (1fr, 1fr),
    align(left, strong(L.time + ": " + duration-label)),
    align(right, strong(L.full-marks + ": " + num(p.full_marks))),
  )
  v(-0.4em)
  line(length: 100%, stroke: 0.8pt)
}

// ---------- question rendering ----------

// Text may carry inline Typst math between $ signs, for what plain Unicode can't show (matrices, determinants,
// stacked fractions): "A = $mat(1, 2; 3, 4)$ হলে". An odd number of $ means it is plain text after all.
#let rich(s) = {
  if type(s) != str { return s }
  let bits = s.split("$")
  if calc.even(bits.len()) { return s }
  for (i, b) in bits.enumerate() {
    if calc.even(i) { b } else if b.trim() != "" {
      // Full-size entries: inline math would shrink a matrix to script size.
      math.equation(block: false, math.display(eval(b, mode: "math")))
    }
  }
}

// About how many characters wide a string prints: a matrix counts as one row of its entries.
#let print-len(s) = {
  let bits = s.split("$")
  if calc.even(bits.len()) { return s.clusters().len() }
  bits.enumerate().map(((i, b)) => if calc.even(i) { b.clusters().len() } else {
    let rows = b.split(";").len()
    let bare = b.replace(regex("delim: *\"[^\"]*\" *,?|mat\\(|[ ,()]"), "")
    calc.ceil(bare.clusters().len() / rows) + 2 * rows
  }).sum()
}

#let options-grid(q) = {
  let opts = q.at("options", default: none)
  if opts == none or opts.len() == 0 { return }
  // Four options in a row when they are short enough for the page width, else two (or one on A5).
  let longest = calc.max(..opts.map(print-len))
  let (four, two) = (a4: (18, 1000), b5: (14, 1000), a5: (9, 22)).at(page-size)
  v(-0.2em)
  grid(
    columns: if longest <= four { (1fr,) * 4 } else if longest <= two { (1fr, 1fr) } else { (1fr,) },
    row-gutter: 0.55em,
    column-gutter: 0.8em,
    ..opts.enumerate().map(((i, o)) => [(#L.opt.at(i)) #rich(o)]),
  )
}

// ---------- figures (shapes computed by app/diagrams.py; the model never draws) ----------

#let draw-figure(fig) = {
  let s = fig.cm * k * 1cm / fig.w
  let pos(p) = (p.at(0) * s, p.at(1) * s)
  let (bw, bh) = (6cm, 1cm)
  box(width: fig.w * s, height: fig.h * s, {
    for it in fig.items {
      if it.t == "l" {
        let st = (paint: black, thickness: it.s * k * 1pt, dash: if it.d == 1 { "dashed" } else { none })
        for i in range(it.p.len() - 1) {
          place(top + left, line(start: pos(it.p.at(i)), end: pos(it.p.at(i + 1)), stroke: st))
        }
      } else if it.t == "g" {
        place(top + left, polygon(
          fill: if it.f == 1 { black } else { none },
          stroke: if it.f == 1 { none } else { 0.8pt * k },
          ..it.p.map(pos),
        ))
      } else if it.t == "c" {
        let (x, y) = pos(it.c)
        place(top + left, dx: x - it.r * s, dy: y - it.r * s, circle(
          radius: it.r * s, fill: if it.f == 1 { black } else { none }, stroke: 0.8pt * k))
      } else if it.t == "x" {
        let (x, y) = pos(it.p)
        let body = text(pt(9), if it.n == 1 { num(it.s) } else { it.s })
        let g = 2pt
        let (dx, dy, al) = (
          c: (x - bw / 2, y - bh / 2, center + horizon),
          n: (x - bw / 2, y - bh - g, center + bottom),
          s: (x - bw / 2, y + g, center + top),
          e: (x + g, y - bh / 2, left + horizon),
          w: (x - bw - g, y - bh / 2, right + horizon),
          ne: (x + g, y - bh - g, left + bottom),
          nw: (x - bw - g, y - bh - g, right + bottom),
          se: (x + g, y + g, left + top),
          sw: (x - bw - g, y + g, right + top),
        ).at(it.a)
        place(top + left, dx: dx, dy: dy, box(width: bw, height: bh, align(al, body)))
      }
    }
  })
}

#let figure-block(q, key: "figure") = {
  let fig = q.at(key, default: none)
  if fig != none {
    block(above: 0.8em, below: 0.6em, width: 100%, align(center, draw-figure(fig)))
  }
}

#let question-body(q) = {
  let m = opt-or-none(q, "math")
  let words = {
    rich(q.text)
    if m != none {
      block(above: 0.7em, below: 0.5em, math.equation(block: true, numbering: none, eval(m, mode: "math")))
    }
  }
  let fig = q.at("figure", default: none)
  if fig != none and fig.at("side", default: 0) == 1 {
    // Small questions (MCQ, one-liners, 1-2 marks): the smaller figure sits beside the text; options run below.
    grid(columns: (1fr, auto), column-gutter: 1em, align: (left + top, right + top), words, draw-figure(fig))
  } else {
    words
    figure-block(q)
  }
  options-grid(q)
}

// "4" -> "৪."   but "1.1" / "5(ক)" are printed as-is (no trailing dot).
#let q-label(n) = if n.match(regex("^[0-9]+$")) != none { num(n) + "." } else { num(n) }

// A split question prints its stem, then one row per part, (ক) (খ) … each with its own marks on the right.
#let question-parts(q) = q.at("parts", default: ()).enumerate().map(((i, part)) => (
  [],
  grid(columns: (2.2em, 1fr), column-gutter: 0.2em, [(#L.opt.at(i))], rich(part.text)),
  align(right, num(part.marks)),
)).flatten()

#let question-row(q, number: true) = {
  let parts = q.at("parts", default: ())
  grid(
    columns: (2.6em, 1fr, 2em),
    column-gutter: 0.4em,
    row-gutter: 0.55em,
    if number { strong(q-label(q.number)) } else { [] },
    question-body(q),
    if parts.len() > 0 { [] } else { align(right, num(q.marks)) },
    ..question-parts(q),
  )
}

#let question(q) = block(breakable: false, above: 1em, below: 1em, {
  question-row(q)
  let alt = q.at("or_question", default: none)
  if alt != none {
    align(center, block(above: 0.6em, below: 0.6em, strong(L.or-word)))
    question-row(alt, number: false)
  }
})

#let section-marks(s) = {
  let marks = s.questions.map(q => q.marks).dedup()
  if marks.len() != 1 { return none }
  let n = s.at("attempt", default: none)
  if n == none { n = s.questions.len() }
  num(marks.first()) + " × " + num(n) + " = " + num(marks.first() * n)
}

#let section(s) = {
  v(0.6em)
  block(sticky: true, below: 0.6em, grid(
    columns: (1fr, auto, 1fr),
    [],
    align(center, text(pt(12.5), weight: "bold", s.title)),
    align(right, text(pt(10.5), section-marks(s))),
  ))
  let instr = ()
  let att = s.at("attempt", default: none)
  if att != none { instr.push((L.attempt)(att)) }
  let si = opt-or-none(s, "instructions")
  if si != none { instr.push(si) }
  if instr.len() > 0 {
    block(sticky: true, below: 0.7em, text(pt(11), instr.join([ ])))
  }
  for q in s.questions { question(q) }
}

// ---------- answer key ----------

#let key-row(q, prefix: none) = {
  let a = opt-or-none(q, "answer")
  let label = if q.type == "mcq" and a != none and q.options.contains(a) {
    let i = q.options.position(o => o == a)
    [(#L.opt.at(i)) #rich(a)]
  } else if a != none { rich(a) } else { L.no-answer }
  let parts = q.at("parts", default: ())
  if parts.len() > 0 {
    // A split question: one answer per part, labelled like the paper; an overall answer (rare) comes first.
    let lines = parts.enumerate().map(((i, part)) => grid(
      columns: (2.2em, 1fr), column-gutter: 0.2em, [(#L.opt.at(i))],
      if part.answer.trim() != "" { rich(part.answer) } else { L.no-answer },
    ))
    label = {
      if a != none { rich(a); linebreak() }
      stack(spacing: 0.5em, ..lines)
    }
  }
  (
    strong(if prefix != none { prefix } else { q-label(q.number) }),
    { label; figure-block(q, key: "figure_key") },
  )
}

#let answer-key() = {
  header(subtitle: L.answer-key)
  for s in p.sections {
    v(0.5em)
    align(center, text(pt(12), weight: "bold", s.title))
    v(0.2em)
    grid(
      columns: (3.4em, 1fr),
      row-gutter: 0.7em,
      column-gutter: 0.4em,
      ..s.questions
        .map(q => {
          let rows = key-row(q)
          let alt = q.at("or_question", default: none)
          if alt != none { rows += key-row(alt, prefix: L.or-word) }
          rows
        })
        .flatten(),
    )
  }
}

// ---------- document ----------

#if mode == "key" {
  answer-key()
} else {
  header()
  let gi = p.at("general_instructions", default: ())
  if gi.len() > 0 {
    v(0.2em)
    text(pt(10.5), {
      strong(L.instructions + ":")
      list(tight: true, ..gi)
    })
    line(length: 100%, stroke: 0.4pt)
  }
  for s in p.sections { section(s) }
}
