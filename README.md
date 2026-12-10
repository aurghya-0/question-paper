# প্রশ্নপত্র তৈরি — Question paper creator

A web app that writes exam question papers for **Bengali-medium schools in West Bengal**:
**WBBSE** (Classes 5–10, including Madhyamik) and **WBCHSE** (Classes 11–12, Higher Secondary).

A teacher picks the class, subject and a chapter (or the full syllabus) on their phone. The server asks
Claude for the questions, checks them, and returns a print-ready **question paper PDF** and a separate
**answer key PDF**, laid out like a WB board paper.

| Question paper | Answer key |
|---|---|
| ![Sample question paper, Class 10 Physical Science](docs/sample-paper.png) | ![Sample answer key](docs/sample-key.png) |

## Features

- **Bengali first.** Papers are in Bengali by default, with Bengali numerals, ক/খ/গ/ঘ options and
  অথবা alternatives. English-language subjects (the English paper) are written in English.
- **WB board layout.** Groups ক–ঘ: MCQs, very short answers ("answer any N"), short answers and long
  answers or numericals. Marks always add up exactly.
- **Chapter-wise or full-syllabus papers**, from 10 to 100 marks, with an answer key.
- **Figures drawn exactly:** for Physics, ray diagrams (lenses, mirrors), refraction through a slab or prism,
  circuits, graphs, inclined planes, pulleys, force diagrams, springs and projectiles; for Mathematics, triangles,
  circle theorems, solids and points on the coordinate plane. Claude only names the figure and its values; the server computes the geometry, so rays meet where the
  formulas say. "Draw the ray diagram" questions show the set-up, and the answer key shows the full diagram.
- **Split questions:** a long question in marked parts, e.g. ৫ = ২ + ৩ or ১ + ২ + ২. Teachers choose in the marks
  breakdown how many questions of a section are split and how (or let the paper decide), with answers per part.
- **Three paper sizes:** A4, or B5 and A5 with smaller text and margins to save paper.
- **Two paper fonts:** Noto Sans Bengali (clean) or Noto Serif Bengali (textbook look), both shipped with the app.
- **Editable marks breakdown.** The form shows the paper's sections like a marks column (বিভাগ - ক … ১ × ৭ = ৭);
  teachers can change question types, marks, counts, "answer any N" and অথবা choices, with a live total.
- **WBCHSE semester papers** for Classes 11–12: Semesters I and III as all-MCQ (OMR) papers, Semesters II and IV
  as short-answer and descriptive papers, with the Council's marks (35 or 40) and time (1 h 30 min or 2 h).
- **Checked before printing.** The server rejects papers whose marks don't add up, MCQs without four distinct
  options, answers that aren't among the options, and placeholder text. It fixes simple mark arithmetic itself
  and gives the model one chance to repair anything else.
- **Mobile-first web form** in Bengali, styled like a WB answer script.
- **Every paper kept.** With Cloudflare R2 configured, generated papers are stored in a private bucket; teachers
  reopen, view or delete them any time from **আমার প্রশ্নপত্র**.
- **Chapter lists for Classes 5–12.** Pick chapters instead of typing them. Class 11–12 lists come from the Council's
  semester syllabus PDFs; Class 5–10 lists follow the state textbooks and should be checked by a teacher.
- **Shared question bank (প্রশ্নভাণ্ডার).** Every generated question is filed with its answer by class, subject,
  chapter, difficulty, type and marks, for all teachers to browse and search. Tick questions to make a new paper
  and answer key instantly, with no API cost. Admins can remove poor questions.
- **Teacher accounts.** Teachers log in with their mobile number and a password. The admin adds teachers on the
  site, resets forgotten passwords, turns accounts off, and sees each teacher's paper count and API cost.
- **Rate limits** per teacher and a **daily cap** to keep API spend in check.
- **Shows the approximate API cost** of each paper (typically ₹3–7 for 20–40 marks).

## How it works

```
Form (static/)  ──POST /api/papers──▶  FastAPI  ──▶  Claude (structured JSON paper)
      ▲                                   │              │
      │ poll GET /api/papers/{id}          │      validate, fit marks, repair once
      │                                    ▼              ▼
      └──── paper.pdf / key.pdf  ◀──  Typst template (templates/paper.typ)
```

- Claude returns the paper as **JSON matching a fixed schema**, never as Typst code. The single Typst template
  reads that JSON and renders both the question paper and the answer key.
- Generation runs as a **background job**. The form polls for the result, so slow papers don't hit proxy
  timeouts, and a page reload picks the job back up.

## Run it locally

Requirements: Python 3.12+, the [Typst](https://github.com/typst/typst) CLI on your `PATH`, and an
[Anthropic API key](https://console.anthropic.com/).

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
cp .env.example .env                 # then set ANTHROPIC_API_KEY in .env
uvicorn app.main:app --reload
```

Create your admin account, then open http://localhost:8000 and sign in with that mobile number:

```bash
python -m app.manage create-admin --mobile 98XXXXXXXX --name "Your Name"   # asks for a password
```

To try the app without accounts on your own computer, set `AUTH_REQUIRED=false` in `.env` instead.

Other commands:

```bash
pytest                                      # tests; they never call the paid API
python scripts/render_fixture.py            # render the sample papers in tests/fixtures/ to output/preview/
python scripts/generate.py 10 physical_science "গ্যাসের আচরণ" --marks 40     # one real paper (costs money)
python scripts/generate.py 10 physical_science --syllabus --marks 90 --minutes 195
```

## Configuration

All settings come from environment variables or `.env` (see [.env.example](.env.example)).

| Variable | Default | What it does |
|---|---|---|
| `ANTHROPIC_API_KEY` | — | Required. Your Anthropic API key. |
| `CLAUDE_MODEL` | `claude-sonnet-5-5` | Model used to write papers. |
| `CLAUDE_EFFORT` | `medium` | `low` … `max`; higher is slower and costs more. |
| `AUTH_REQUIRED` | `true` | `false` turns sign-in off (only for trying it on your own computer). |
| `DATABASE_PATH` | `data/app.db` | SQLite file with the accounts and the paper log. Back it up. |
| `SECRET_KEY` | empty | Signs session cookies. **Set a long random value in production.** |
| `SESSION_DAYS` | `30` | How long a teacher stays signed in. |
| `RATE_LIMIT_PER_IP_PER_HOUR` | `10` | Papers per teacher (or per IP when sign-in is off) per hour. |
| `DAILY_PAPER_LIMIT` | `300` | Papers per day across everyone (resets at midnight IST). |
| `MAX_CONCURRENT_GENERATIONS` | `4` | Papers generated at the same time. |
| `USD_TO_INR` | `88` | Exchange rate for the rupee cost shown to teachers. |
| `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET` | empty | Cloudflare R2 bucket for keeping papers. Empty = papers last `JOB_TTL_HOURS`. |
| `JOB_TTL_HOURS` | `24` | Generated PDFs are deleted after this long. |

Set any limit to `0` to turn it off.

## Deploy

### One command on a Linux server

On a fresh **Debian 12+ or Ubuntu 22.04+** server (a small VPS is enough):

```bash
git clone https://github.com/aurghya-0/question-paper.git
cd question-paper
sudo ./deploy.sh
```

[deploy.sh](deploy.sh) does the rest:

1. Installs Docker (and git and curl) if they're missing.
2. Asks for your Anthropic API key and a domain name. It writes `.env` (readable only by root) and generates
   `SECRET_KEY` for you.
3. Builds the image and starts the app. The app restarts automatically after crashes and reboots.
4. If you gave a domain, installs **Caddy** and sets up **HTTPS** automatically. Point the domain's A record at
   the server first.
5. Creates the **first admin account** (asks for a mobile number, name and password).
6. Opens the firewall if `ufw` is active, then checks that the app answers.

Run `sudo ./deploy.sh` again at any time to update: it pulls the latest code, rebuilds and restarts, keeping
your settings, accounts and generated papers. Teachers are added on the site: sign in as admin and open
**শিক্ষক পরিচালনা**.

It also works without prompts:
`sudo DOMAIN=paper.example.com ANTHROPIC_API_KEY=sk-ant-... ADMIN_MOBILE=98XXXXXXXX ADMIN_NAME='Head Master' ADMIN_PASSWORD='...' ./deploy.sh`

If the admin forgets their password:
`sudo docker exec question-paper python -m app.manage reset-password --mobile 98XXXXXXXX`

### Manually with Docker

The included [Dockerfile](Dockerfile) bundles Typst and the fonts:

```bash
docker build -t question-paper .
docker run -p 8000:8000 --env-file .env -v qp-output:/app/output -v qp-data:/app/data question-paper
docker exec -it <container> python -m app.manage create-admin --mobile 98XXXXXXXX --name "Your Name"
```

Production checklist:

1. Set `ANTHROPIC_API_KEY` and `SECRET_KEY`, and create an admin account. Keep `AUTH_REQUIRED=true`:
   without sign-in, anyone who finds the URL can spend your API credit.
2. Put it behind HTTPS (Caddy, nginx or a cloud load balancer), and set `FORWARDED_ALLOW_IPS` to the proxy's
   address so rate limits see each teacher's real IP.
3. Keep **one** server process. Rate limits and running jobs live in memory; the Dockerfile already does this.
4. Keep `/app/data` (accounts) and `/app/output` (papers) on persistent storage, and back up `/app/data`.

A small VPS (1 vCPU, 1 GB RAM) is enough, since the heavy work happens at Anthropic.

### Keeping papers in Cloudflare R2

1. In the Cloudflare dashboard open **R2**, create a bucket (e.g. `question-papers`). Keep it private.
2. Under **R2 → Manage API tokens**, create a token with **Object Read & Write**, scoped to that bucket.
3. Copy the **Access Key ID**, **Secret Access Key** and your **Account ID** into `.env`:
   `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET`. Then run `sudo ./deploy.sh` again.

With R2 configured the server keeps **no papers** (they are deleted locally once uploaded) and backs up the
accounts database to `backups/` in the same bucket within 10 minutes of any change (newest 30 kept). On a new
server, `deploy.sh` restores the newest backup automatically. By hand:
`sudo docker exec question-paper python -m app.manage list-backups` / `backup-now`.

Teachers never get bucket URLs: the app checks the paper is theirs and redirects to a link that expires after
five minutes. A paper is a few hundred KB, so storage costs are negligible.

## Cost

Each paper is one Claude API call (two if a repair is needed). At Claude Sonnet 5.5 prices ($2 / $10 per
million input / output tokens) a typical paper costs about:

| Paper | Approx. cost |
|---|---|
| 20 marks | US$0.03–0.04 (₹3) |
| 40 marks | US$0.07–0.08 (₹6–7) |
| 100 marks | US$0.15–0.17 (₹13–15) |

The exact figure for each paper is shown after it is generated and written to the server log.

## Limitations

- There is no syllabus data in the repo. Claude works from its own knowledge of the current WBBSE / WBCHSE
  syllabus and textbooks, so a teacher should read each paper before printing, especially for full-syllabus
  papers and recently revised chapters.
- No diagrams or images in questions yet: text and math only.
- The section layout in `app/boards.py` approximates WB board patterns and should be checked against
  official sample papers. For WBCHSE semesters, the marks and times follow the Council's notifications, but which
  subjects count as practical-based (35 marks) and the Semester II/IV question mix are estimates.

## Project layout

```
app/
  main.py         FastAPI routes: form, sign-in, jobs, downloads
  llm/            generation flow (base.py) and the Claude client (claude.py)
  prompts.py      system and user prompts
  models.py       the paper schema and its checks
  boards.py       WBBSE / WBCHSE classes, subjects, marks blueprint
  render.py       runs Typst
  auth.py, ratelimit.py, pricing.py, jobs.py
templates/paper.typ   the one Typst template (paper and answer key)
static/               the web form (no build step)
fonts/                Noto Sans Bengali + Noto Sans (OFL)
tests/                pytest suite with sample papers in tests/fixtures/
```

## License

Code: [MIT](LICENSE). Fonts in `fonts/`: SIL Open Font License 1.1 (see the OFL files there).
