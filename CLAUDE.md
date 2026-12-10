# CLAUDE.md

Question paper generator for West Bengal boards: **WBBSE** (Class 5–10) and **WBCHSE** (Class 11–12), for
Bengali-medium schools. Topic in → Claude generates a structured paper → Typst template → PDF compiled and served
by the server. Full design and status: [plan.md](plan.md).

## Stack
- Python 3.12+, FastAPI, Uvicorn, Pydantic v2, pydantic-settings
- `anthropic` SDK, Claude Sonnet (`claude-sonnet-5-5`) — the only LLM provider
- `typst` CLI 0.15.x, called via subprocess
- Fonts shipped in `fonts/` (OFL): Noto Sans Bengali, Noto Serif Bengali, Noto Sans; Libertinus Serif is built into
  typst. No system fonts needed. `/fonts` is served too, so the form and preview use the same files.

## Commands
```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
uvicorn app.main:app --reload
pytest
python scripts/render_fixture.py   # renders both fixtures to output/preview/<name>/{paper,key}.pdf
python scripts/generate.py 10 physical_science "গ্যাসের আচরণ" --marks 40   # real Claude call (costs money)
python scripts/generate.py 10 physical_science --syllabus --marks 90 --minutes 195   # full-syllabus paper
python scripts/generate.py 12 physics --syllabus --semester 3   # WBCHSE Semester III (35 MCQs)
docker build -t question-paper .   # then: docker run -p 8000:8000 --env-file .env -v qp-output:/app/output question-paper
sudo ./deploy.sh                    # on a Debian/Ubuntu server: install, configure, HTTPS, first admin, (re)deploy
python -m app.manage create-admin --mobile 98XXXXXXXX --name "Name"   # or reset-password / list-users
```
`requirements.txt` is runtime only (used by the Dockerfile); tests need `requirements-dev.txt`.

## Architecture rules (do not break these)
1. **The LLM never writes Typst.** It returns JSON matching `app/models.py::Paper`. `templates/paper.typ`
   reads `paper.json` via `json(...)`. Any formatting change goes in the template, not the prompt.
2. **One template** (`templates/paper.typ`). Question paper vs answer key is `--input mode=paper|key`, not a second file.
3. **Generation flow lives in `app/llm/base.py`** (prompt → JSON → validate → fit → one repair). `claude.py` only
   implements `_complete`. Prompts are in `app/prompts.py`.
4. **Validate before rendering.** Pydantic checks structure *and* content (marks add up, 4 distinct MCQ options,
   MCQ answer is one of the options, no empty/"..." placeholder text). Never compile an unvalidated paper.
5. **Marks arithmetic is the server's job.** `boards.blueprint()` computes exact per-section counts that always sum
   to full marks; the prompt quotes them. A valid paper is kept as written; a failing one is first fitted to the
   blueprint (`_fit_to_blueprint`: marks per question, `attempt`, surplus questions), then re-checked, then repaired.
6. **Header facts come from the request**, never from the model (board, class, subject, marks, time, school, exam).
7. **Job isolation.** Each request gets `output/<uuid4>/`; typst runs with `--root` set to that dir and a timeout.
   Never build paths from user input other than the server-generated job id.
8. **Board rules are data** in `app/boards.py` (class ranges, subjects, blueprint). WBBSE = 5–10,
   WBCHSE = 11–12; reject mismatches at request validation.
9. **Two scopes.** `scope="topic"` needs a topic; `scope="syllabus"` covers the whole class syllabus (topic is
   dropped, header shows "সম্পূর্ণ পাঠ্যক্রম"). **Chapter lists** are data in `app/syllabus/` (`app/syllabus.py`):
   Class 11-12 from the Council's subject PDFs (basis "official", each chapter tagged with its semester; Bengali
   names are our rendering of the English titles except Bengali A and Philosophy); Class 5-10 written by us from the
   state textbooks (basis "textbook") or as main topics only ("topics"), with no official PDF found. Teachers must
   check them. The user prompt lists the chapters (only the paper's semester) for coverage and for the exact
   `chapter` tag; the form's step ৩ offers them as a picker (`GET /api/syllabus`) that fills the topic box.
10. **Rate limits guard API spend** (`app/ratelimit.py`): per teacher (or per IP when sign-in is off) per hour, a
   daily total (IST), and max concurrent generations; 429 + `Retry-After` with a Bengali message. State is in
   memory, so run **one** uvicorn worker; behind a proxy set `FORWARDED_ALLOW_IPS` so the real client IP is used.
11. **Accounts** (`app/auth.py`, `app/db.py`, `app/accounts.py`, `app/manage.py`). Login = Indian mobile number
   (normalised to 10 digits) + password, hashed with stdlib scrypt. Admins create accounts on the site (temporary
   password shown once; `must_change_password` blocks everything but the password change until set). Sessions are
   HMAC-signed HttpOnly cookies with `{user id, session_version, expiry}`; bumping `session_version` (password
   change/reset, deactivation, role change) ends all that user's sessions. Failed logins limited per IP and per
   mobile; one error message for unknown number / wrong password / inactive account. At least one active admin
   must remain. SQLite (`DATABASE_PATH`, WAL) also logs every paper with its cost for the admin's usage view.
   `AUTH_REQUIRED=false` turns sign-in off (local only). First admin: `python -m app.manage create-admin`.
   Public: `/`, `/static`, `/api/meta`, `/api/blueprint`, `/api/session`, `/healthz`. Everything under
   `/api/papers` needs `auth.current_user`; `/api/admin/*` needs `auth.admin_user`. Even admins can't open other
   users' papers. Never log or return password hashes; temporary passwords are returned once and never stored.
12. **Generation runs as a background job.** `POST /api/papers` → 202 `{job_id}`; the job is an asyncio task in
   this process, its state in `output/<job>/status.json` (pending → done | failed, plus `owner`). Clients poll
   `GET /api/papers/{job_id}`. A job "pending" on disk but not in `main.RUNNING` was cut off by a restart and is
   reported as failed. Teachers only see their own jobs (404 otherwise, never 403). Never serve `status.json`.
13. **WBCHSE semesters** (`boards.py`, "WBCHSE semester system"). Class 11 = Sem 1-2, Class 12 = Sem 3-4.
   `GenerateRequest.semester` makes the server set theory marks (35 practical-based / 40 project-based subjects)
   and time (Sem 1/3 MCQ: 90 min; Sem 2/4 written: 120 min), ignoring the form's values. Sem 1/3 blueprint is
   all 1-mark MCQs; Sem 2/4 uses `WRITTEN_SEMESTER_PLAN` (2/3/5-mark, an estimate). `semester=None` = a school's
   own test. Official basis: notification L/PR/176/2024 and the Sem III HS 2027 routine L/PR/242/2026; the
   subject categories and the Sem 2/4 question mix are NOT official — keep them as data and say so.
15. **Papers are kept in Cloudflare R2** (`app/storage.py`) when `R2_*` is set: after a job finishes, paper.pdf,
   key.pdf and paper.json go to `papers/<user id|anon>/<job id>/` in a private bucket (Content-Type and an inline,
   ASCII Content-Disposition set on upload). The `papers` table records topic, marks, question count, `stored`,
   `deleted`. `GET /api/papers` = the teacher's history; `GET /api/papers/{id}` reopens an old paper from its row +
   paper.json in R2; `/api/papers/{id}/{file}` serves the local copy if present, else 302s to a presigned URL
   (`R2_URL_SECONDS`, default 300) after the ownership check; `DELETE` removes R2 + local copy and marks the row
   deleted (kept for the admin's cost totals). A failed upload never fails the paper (local copy until
   `JOB_TTL_HOURS`). New `papers` columns are added by `db.init_db()` on startup (in-place migration).
   Tests use a fake storage (`tests/test_storage.py`); the boto3 client is checked offline with botocore's Stubber.
16. **The server keeps no papers and no unrecoverable data when R2 is configured.** Once a paper is uploaded and
   logged, its local job folder is deleted (status/reopen/download then use the DB row + R2). The SQLite database is
   backed up to `backups/app-<UTC>.db.gz` in R2 (`app/backup.py`: online backup API, gzip, keep `BACKUP_KEEP`),
   within `BACKUP_INTERVAL_MINUTES` of a change (`backup.mark_dirty()` after account changes and papers) and once at
   startup if none exist. `deploy.sh` restores the newest backup on a server whose database has no accounts.
   `python -m app.manage list-backups | backup-now | restore-backup [--key] [--force] | has-database`.
17. **Shared question bank** (`app/bank.py`, table `bank_questions`). Every question (and অথবা alternative) of every
   finished paper is filed with its answer, class, subject, semester, language, type, marks and the model's
   `chapter` + `difficulty` tags (fields on `QuestionBody`, asked for in the system prompt), de-duplicated by a
   normalised fingerprint. All signed-in teachers browse it (`GET /api/bank`, filters + facets); who wrote a
   question is stored but never returned. Admins remove questions (`DELETE /api/bank/{id}`, soft delete).
   `POST /api/bank/papers` builds a paper from chosen ids with no Claude call (one class/subject/language,
   5-100 marks, laid out MCQ → very short → short → long), renders it, uploads it and logs it with scope "bank"
   and cost 0, so it shows in history. `python -m app.manage bank-backfill` files papers already in R2
   (no chapter/difficulty tags for those).
18. **Figures (`app/diagrams.py`): the model names a figure, the server draws it.** A question's `diagram` is one line,
   e.g. `lens type=convex f=10 u=30 h=2 show=setup`; kinds: lens, mirror (ray diagrams from the lens/mirror formulas),
   slab, prism (Snell's law in vector form), circuit (series parts with parallel groups), graph (points or y = k/x);
   mechanics: incline, pulley, forces, spring, projectile; geometry: triangle (altitude/median/bisector), circle
   (chord, angles, cyclic, tangent(s), diameter), solid, coord. Every figure prints at most `MAX_HEIGHT_CM` tall.
   `figure(spec)` validates it (a bad spec fails `QuestionBody` and gets the repair turn) and returns plain shapes
   (lines, polygons, circles, text) in a y-down frame; `attach_figures` adds `figure`/`figure_key` to paper.json
   (render) and to result payloads; the template's `draw-figure` and app.js's `figureSvg` draw the same shapes.
   `show=setup` questions get the full ray diagram in the answer key. `diagrams.prompt_help(subject)` puts the syntax
   for that subject's kinds (`SUBJECT_KINDS`: physics, physical_science, mathematics) in the user prompt, with
   guidance on where WB papers print figures, in every section incl. MCQs (without it Claude added none, then only to
   long questions). MCQ / one-liner / ≤2-mark figures print at `SMALL_SCALE` beside the text (`side`; the answer
   key's figure stays full size). Never let the model write Typst/SVG.
14. **Teachers can override the breakdown.** `GenerateRequest.blueprint` = list of `SectionSpec` (kind
   mcq|very_short|short|long|mixed, marks_each, count, extra = "answer any count", or_questions). A "mixed" section
   combines 2-4 question types of the same marks in order (`parts`: kind + count, summing to count; no extras or
   অথবা); the prompt asks for that order, `_order_mixed_sections` sorts the questions into it keeping the numbers,
   and a wrong type count gets the one repair turn (the last try is kept with a warning). **Split questions:**
   `SectionSpec.splits` = [{marks: [1,2,2] or [] for "any split", count}] on short/long sections; a split question
   has `parts` (text, marks, answer; plain required fields, schema-safe), its `text` is the stem and `marks` the
   total (validated); the template prints (ক)(খ)… rows with their own marks and per-part answers in the key;
   `boards.split_problems` holds the model to the chosen counts with the same one-repair rule. It must add up to
   full marks (after the semester rule sets them), max 5 sections / 80 questions. `boards.plan_for()` picks the
   teacher's plan or the default — use it everywhere a plan is needed (prompt and `_fit_to_blueprint`).
   `GET /api/blueprint` returns the default for the form's editor, so the form never computes its own.

## Claude specifics
- Model from `CLAUDE_MODEL` (default `claude-sonnet-5-5`), effort from `CLAUDE_EFFORT` (default `medium`).
- Structured outputs via `output_config.format` with `transform_schema(PaperContent)` (instructions + sections only;
  header facts are attached by the server). Anthropic answers 400 "Schema is too complex" if the schema grows
  (documented: 24 optional / 16 union-typed parameters per request, plus an internal grammar-size limit that optional
  fields inflate most). So `claude._all_required` marks every field required, model docstrings/descriptions stay
  short (they go into the schema; write notes as comments), and header fields stay out.
  `test_schema_sent_to_claude_stays_small` guards this; after a schema change, check it against the live API. Streaming (`beta.messages.stream`).
- Don't set `temperature`/`top_p`, don't use assistant prefill, don't send `thinking: {type: "disabled"}` (all 400
  on this model). Check `stop_reason` for `refusal` / `max_tokens` before reading content.
- Server-side refusal fallback on (`fallbacks: "default"`, beta `server-side-fallback-2026-07-01`).
- System prompt is cached; keep it static (no dates or per-request text in it).
- On a repair turn, echo the assistant `content` back unchanged (thinking blocks included).
- Tests use a fake client — never call the paid API from `pytest`. `tests/conftest.py` blanks the R2 settings and
  the API key for every test, so a developer's real `.env` credentials are never used by the suite.
- Sarvam AI was tried and dropped (Dec 2026): it ignored mark totals and returned "..." placeholders.

## Config (`.env`, see `.env.example`)
`ANTHROPIC_API_KEY`, `CLAUDE_MODEL`, `CLAUDE_EFFORT`, `AUTH_REQUIRED`, `DATABASE_PATH`, `SECRET_KEY`, `SESSION_DAYS`,
`LOGIN_ATTEMPTS_PER_15_MIN`, `PRICE_*_PER_MTOK`, `USD_TO_INR`, `RATE_LIMIT_PER_IP_PER_HOUR`, `DAILY_PAPER_LIMIT`,
`MAX_CONCURRENT_GENERATIONS`, `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET`, `R2_ENDPOINT`,
`R2_URL_SECONDS`, `BACKUP_INTERVAL_MINUTES`, `BACKUP_KEEP`, `TYPST_BIN`, `OUTPUT_DIR`, `JOB_TTL_HOURS`, `TYPST_TIMEOUT_SECONDS`. Never commit `.env`; never expose keys to the frontend.

## Frontend (`static/`: index.html, app.css, app.js — no build step)
- Mobile first, Bengali UI (polite আপনি forms). Served at `/` by FastAPI; data from `/api/meta`, `POST /api/papers`.
- Look: WB answer script — plain paper (ruled lines were removed as too busy), one soft red margin line, step numbers ১–৪ in the margin, and chosen options
  circled in ballpoint blue (`--ink`). The circle is the one bold element; keep everything else quiet.
- Fonts from Google Fonts: Tiro Bangla (headings), Anek Bangla (UI). Keep touch targets ≥ 44px, visible
  focus, `prefers-reduced-motion` respected. Only motion: the ink line while a paper is being written.
- Four steps: ১ শ্রেণি ও বিষয়; ২ পরীক্ষা ও নম্বর (semester for 11-12, marks/time or the Council's fixed values,
  and the নম্বর বিভাজন shown like a paper's marks column, editable with +/− steppers and a live total); ৩ কোন অংশ
  থেকে প্রশ্ন; ৪ ঐচ্ছিক তথ্য (collapsed). The sticky bar shows a one-line summary of the paper above the button.
- The breakdown editor updates rows in place (keeps focus). A custom breakdown survives a change of full marks
  (shown as a mismatch) but not of class/semester; it is saved per class|marks|semester in `localStorage`.
- Class, subject, semester, scope, marks, time, school, exam name and a custom breakdown are remembered in
  `localStorage`; so is a running
  job (`qp-job-v1`), so a reload resumes polling.
- Header: title + round account button (initial; menu with name, mobile, পাসওয়ার্ড বদলান, বেরিয়ে যান) and tabs
  নতুন প্রশ্নপত্র | আমার প্রশ্নপত্র | শিক্ষক (admin only); `showView()` sets the active tab. Steps ২–৪ are dimmed and
  `inert` until class + subject are chosen; a finished step's margin number is circled in ink (`.step.done`).
- Desktop (≥ 64rem) is a different layout: the form becomes a left control column and `#paper-pane` on the right
  shows an A4 sheet. `renderPaperPreview()` draws it live from the form and breakdown (ghost lines, same
  numbering as the generator; `aria-hidden` while it's only an outline), animates the lines while writing, and
  shows the real questions on the result screen. History/admin use the full width with card grids. Phones never
  show the pane (`display: none` below 64rem), so the mobile UI is unchanged.
- `/` is served with `?v=<content hash>` on app.css/app.js and `Cache-Control: no-cache`, so phones never mix a
  new page with old cached assets after a deploy. Keep asset links as `/static/app.css` / `/static/app.js`.
- Views: sign-in (mobile + password), password change (forced after a temporary password), admin "শিক্ষক
  পরিচালনা" (add teacher, reset password, on/off, role, usage), and the form/working/result. `showView()` switches
  them; any 401 shows sign-in, any 403 for a temporary password shows the password change. The result shows the
  approximate API cost. "আমার প্রশ্নপত্র" (history view) lists earlier papers with open / PDF / delete; PDFs open
  in a new tab (inline) rather than downloading.

## Conventions
- Type hints everywhere; async route handlers; the generator is async.
- Question text is plain text. A displayed formula goes in the separate `math` field (Typst math syntax). Matrices,
  determinants and other 2-D math go inline between `$` signs in text, options, answers and parts
  (`A = $mat(1, 2; 3, 4)$`, determinant `$mat(delim: "|", ...)$`); the template's `rich()` evals them at display
  size, app.js `rich()` draws matrices as small grids. `app/mathtext.py` tidies the model's usual slips before
  compiling (`xy` → `x y`, `cosθ` → `cos θ`, `a_ij` → `a_(i j)`, unknown words quoted) and never evals an
  expression containing `#`. If the paper fails to compile, `render._failing_math` finds the failing expressions by
  compiling them in halves and prints only those as plain text.
- **Target users are Bengali-medium schools.** `language` defaults to `bn`; only English-language subjects
  (`boards.ENGLISH_LANGUAGE_SUBJECTS`) default to `en`. The template prints Bengali numerals, ক/খ/গ/ঘ options and
  "অথবা" for `bn` papers. Prompts must ask for natural textbook Bengali with WB textbook terms (e.g. উষ্ণতা, not
  তাপমাত্রা), not translated English.
- Paper size: `page_size` = "a4" (default), "b5" (ISO, 176×250 mm) or "a5", a header fact like `font` (form step ৪
  and the bank's build options). The template scales every text size through `pt()` by `k` (B5 0.91, A5 0.85) and
  uses smaller margins; MCQ options drop to two columns (one on A5) by option length. Use `pt(x)`, never a bare
  `Xpt`, for any new text size (`test_smaller_pages_use_smaller_text` checks).
- Paper font: `font` = "sans" (Noto Sans Bengali + Noto Sans) or "serif" (Noto Serif Bengali + Libertinus Serif),
  chosen in step ৪; null = sans for Bengali papers, serif for English ones. After any template change, run `python scripts/render_fixture.py` and look at the `bn` PDF, not just the tests.
- Unicode super/subscripts (10⁻²³, CO₂) are rewritten to `super`/`sub` by show rules in the template, because
  some fonts (Nirmala UI) lack ⁻ and ⁰. Keep the prompt telling the model to use Unicode notation in plain text.
- Typst gotchas hit so far: `or` is a keyword (can't be a dict key); call a function stored in a dict as `(L.f)(x)`.
- When changing `Paper`/`Question` fields, update in the same change: `models.py`, `paper.typ`,
  `tests/fixtures/*.json`, and the prompt.
- Keep `tests/test_render.py` green: the fixtures must always compile to a non-empty PDF.
