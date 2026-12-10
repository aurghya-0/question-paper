import asyncio
import hashlib
import json
import logging
import shutil
import subprocess
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from pydantic import BaseModel, Field
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from app import accounts, auth, backup, bank, boards, db, diagrams, jobs, syllabus
from app.config import get_settings
from app.llm import factory
from app.llm.base import GenerationError
from app.models import GenerateRequest, Paper
from app.pricing import estimate_cost
from app.ratelimit import RateLimiter
from app import storage as storage_mod
from app.render import RenderError, render_paper
from app.storage import get_storage

log = logging.getLogger(__name__)

# Generation tasks running in this process, by job id. A "pending" job missing from here was interrupted.
RUNNING: dict[str, asyncio.Task] = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    s.output_dir.mkdir(parents=True, exist_ok=True)
    jobs.cleanup_old_jobs()
    db.init_db()
    if not s.auth_required:
        log.warning("AUTH_REQUIRED=false: sign-in is OFF and anyone who can reach the server can generate papers")
    else:
        if not s.secret_key:
            log.warning("SECRET_KEY is not set: sessions will end whenever the server restarts")
        if not db.has_any_user():
            log.warning("No accounts yet: create the first admin with  python -m app.manage create-admin")
    backups = asyncio.create_task(backup.backup_loop())   # no-op unless R2 is configured
    yield
    backups.cancel()


app = FastAPI(title="Question Paper Creator", lifespan=lifespan)
app.include_router(accounts.router)

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
# The shipped OFL fonts, so the form and the desktop preview show the same typefaces as the PDF.
app.mount("/fonts", StaticFiles(directory=STATIC_DIR.parent / "fonts"), name="fonts")


@app.get("/", include_in_schema=False)
def index():
    """The page, with ?v=<content hash> on the CSS/JS links so phones never mix a new page with an old cached
    stylesheet or script after a deploy. The page itself is never cached."""
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    for asset in ("app.css", "app.js"):
        digest = hashlib.sha256((STATIC_DIR / asset).read_bytes()).hexdigest()[:12]
        html = html.replace(f'/static/{asset}"', f'/static/{asset}?v={digest}"')
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})


def _typst_version() -> str | None:
    try:
        r = subprocess.run([get_settings().typst_bin, "--version"], capture_output=True, text=True, timeout=5)
        return r.stdout.strip() or None
    except (OSError, subprocess.TimeoutExpired):
        return None


@app.get("/healthz")
def healthz():
    return {"ok": True, "model": get_settings().claude_model, "typst": _typst_version()}


@app.get("/api/meta")
def meta():
    return {
        "classes": [
            {
                "class_level": c,
                "board": boards.board_for_class(c),
                "subjects": [
                    {
                        "key": k, "bn": bn, "en": en, "default_language": boards.default_language(k),
                        "semester_marks": boards.semester_theory_marks(k) if c >= 11 else None,
                    }
                    for k, (bn, en) in boards.subjects_for_class(c).items()
                ],
                "semesters": [
                    {
                        "semester": s,
                        "kind": "mcq" if s in boards.MCQ_SEMESTERS else "written",
                        "minutes": boards.semester_minutes(s),
                        "label_bn": boards.semester_label(s, "bn"),
                    }
                    for s in boards.SEMESTERS_FOR_CLASS.get(c, ())
                ],
            }
            for c in range(5, 13)
        ]
    }


@app.get("/api/syllabus")
def syllabus_chapters(class_level: int = Query(ge=5, le=12), subject: str = Query(max_length=40),
                      semester: int | None = None):
    """Chapter list for the form's picker, in the subject's default paper language."""
    if subject not in boards.subjects_for_class(class_level):
        raise HTTPException(422, f"Subject {subject} is not offered for class {class_level}")
    if semester is not None and semester not in boards.SEMESTERS_FOR_CLASS.get(class_level, ()):
        raise HTTPException(422, f"Semester {semester} is not valid for class {class_level}")
    return syllabus.for_form(class_level, subject, boards.default_language(subject), semester)


@app.get("/api/blueprint")
def default_blueprint(
    class_level: int = Query(ge=5, le=12),
    full_marks: int = Query(default=40, ge=10, le=100),
    semester: int | None = None,
    subject: str | None = None,
):
    """The default marks breakdown for the form's editor. With a semester, full marks follow the Council's rule
    for the subject (35 or 40)."""
    if semester is not None:
        if semester not in boards.SEMESTERS_FOR_CLASS.get(class_level, ()):
            raise HTTPException(422, f"Semester {semester} is not valid for class {class_level}")
        full_marks = boards.semester_theory_marks(subject or "")
    plan = boards.blueprint(class_level, full_marks, "bn", semester)
    return {
        "full_marks": full_marks,
        "sections": [
            {"kind": s.kind_key, "marks_each": s.marks_each, "count": s.count, "extra": s.extra,
             "or_questions": s.or_questions,
             **({"parts": [{"kind": k, "count": n} for k, n in s.parts]} if s.parts else {})}
            for s in plan
        ],
        "kinds": [{"key": k, "label_bn": bn} for k, (_, bn) in boards.QUESTION_KINDS.items()],
        "limits": {"max_sections": boards.MAX_SECTIONS, "max_questions": boards.MAX_QUESTIONS},
    }


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


# ---------- paper generation (background jobs) ----------

def _limiter() -> RateLimiter:
    if not hasattr(app.state, "limiter"):
        s = get_settings()
        app.state.limiter = RateLimiter(
            s.rate_limit_per_ip_per_hour, s.daily_paper_limit, s.max_concurrent_generations
        )
    return app.state.limiter


class JobFailure(Exception):
    """A generation failure with a message for the teacher."""


@app.post("/api/papers", status_code=202)
async def create_paper(req: GenerateRequest, request: Request, user: db.User | None = Depends(auth.current_user)):
    """Start generating a paper. Poll GET /api/papers/{job_id} until status is done or failed."""
    limiter = _limiter()
    owner = user.id if user else None
    key = f"user:{owner}" if user else f"ip:{_client_ip(request)}"
    rejection = limiter.acquire(key)
    if rejection:
        log.info("rate limited %s: %s", key, rejection.message)
        raise HTTPException(429, rejection.message, headers={"Retry-After": str(rejection.retry_after)})

    try:
        await run_in_threadpool(jobs.cleanup_old_jobs)  # keep disk use bounded on long-running servers
        job_id, job_path = jobs.new_job_dir()
        jobs.write_status(job_path, {"status": "pending", "owner": owner, "created": time.time()})
    except Exception:
        limiter.release()
        raise

    task = asyncio.create_task(_run_job(job_id, job_path, req, owner, limiter))
    RUNNING[job_id] = task
    task.add_done_callback(lambda _t: RUNNING.pop(job_id, None))
    log.info("job %s started by %s", job_id, key)
    return {"job_id": job_id, "status": "pending", "status_url": f"/api/papers/{job_id}"}


async def _run_job(job_id: str, job_path: Path, req: GenerateRequest, owner: int | None,
                   limiter: RateLimiter) -> None:
    status = jobs.read_status(job_path) or {"owner": owner, "created": time.time()}
    try:
        result = await _generate(req, job_id, job_path)
        status.update(status="done", finished=time.time(), result=result)
    except JobFailure as e:
        status.update(status="failed", finished=time.time(), error=str(e))
    except Exception:
        log.exception("job %s crashed", job_id)
        status.update(status="failed", finished=time.time(), error="প্রশ্নপত্র তৈরির সময় সার্ভারে সমস্যা হয়েছে।")
    finally:
        limiter.release()

    result = status.get("result") or {}
    stored = False
    storage = get_storage()
    if status["status"] == "done" and storage is not None:
        try:
            await run_in_threadpool(storage_mod.upload_job, storage, owner, job_id, job_path, _file_title(req, job_id))
            stored = True
        except Exception:
            # The paper is still served from the local folder until JOB_TTL_HOURS; only the long-term copy is lost.
            log.exception("could not upload job %s to R2", job_id)
    jobs.write_status(job_path, status)

    paper = result.get("paper") or {}
    try:
        await run_in_threadpool(
            lambda: db.log_paper(
                job_id, owner, req.class_level, req.subject, req.full_marks, req.semester, status["status"],
                (result.get("cost") or {}).get("usd"),
                topic=paper.get("topic") or req.topic, scope=req.scope, language=paper.get("language"),
                duration_minutes=req.duration_minutes,
                question_count=sum(len(s["questions"]) for s in paper.get("sections", [])) or None,
                has_key=bool(result.get("key_url")), stored=stored,
            )
        )
        logged = True
    except Exception:
        logged = False
        log.exception("could not log paper %s", job_id)
    if status["status"] == "done" and paper:
        try:
            added = await run_in_threadpool(bank.add_paper, job_id, owner, req.subject, paper)
            log.info("job %s: %d new questions in the bank", job_id, added)
        except Exception:
            log.exception("could not add paper %s to the question bank", job_id)
    backup.mark_dirty()

    # Once the paper is safely in R2 and recorded, keep nothing on the server: status, reopening and downloads
    # now come from the database row and R2 (see _find_paper / _stored_result / download).
    if stored and logged:
        await run_in_threadpool(shutil.rmtree, job_path, True)


def _file_title(req: GenerateRequest, job_id: str) -> str:
    """ASCII base name for stored files, e.g. class10-physical_science-sem3-2026-12-09."""
    sem = f"-sem{req.semester}" if req.semester else ""
    return f"class{req.class_level}-{req.subject}{sem}-{time.strftime('%Y-%m-%d')}-{job_id[:6]}"


async def _generate(req: GenerateRequest, job_id: str, job_path: Path) -> dict:
    try:
        result = await factory.get_generator().generate(req)
    except GenerationError as e:
        raise JobFailure(str(e)) from e
    paper = result.paper
    cost = estimate_cost(result.usage, get_settings())
    log.info("job %s paper class=%s subject=%s marks=%s cost=$%.4f tokens in=%s out=%s calls=%s",
             job_id, req.class_level, req.subject, req.full_marks, cost["usd"], cost["input_tokens"],
             cost["output_tokens"], cost["api_calls"])

    modes = ("paper", "key") if req.include_answer_key else ("paper",)
    try:
        await run_in_threadpool(render_paper, paper, job_path, modes)
    except RenderError as e:
        log.error("render failed for job %s: %s", job_id, e)
        raise JobFailure("প্রশ্নপত্র লেখা হয়েছে, কিন্তু PDF বানানো যায়নি। আবার চেষ্টা করুন।") from e

    return _result_payload(job_id, paper.model_dump(mode="json"), cost, req.include_answer_key)


def _result_payload(job_id: str, paper: dict, cost: dict | None, has_key: bool) -> dict:
    paper = diagrams.attach_figures(paper)   # shapes for the web preview of questions with figures
    base = f"/api/papers/{job_id}"
    return {
        "model": get_settings().claude_model,
        "paper_url": f"{base}/paper.pdf",
        "key_url": f"{base}/key.pdf" if has_key else None,
        "json_url": f"{base}/paper.json",
        "paper": paper,
        "cost": cost,
    }


NOT_FOUND = "প্রশ্নপত্রটি পাওয়া যায়নি বা মুছে ফেলা হয়েছে।"


def _owner_id(user: db.User | None) -> int | None:
    return user.id if user else None


def _find_paper(job_id: str, user: db.User | None) -> tuple[Path | None, dict | None, dict | None]:
    """(local folder, local status, database row) of a paper owned by this user; 404 otherwise (never 403).

    Recent papers have a local folder (until JOB_TTL_HOURS); older ones only a database row and files in R2."""
    if not jobs.valid_job_id(job_id):
        raise HTTPException(404, NOT_FOUND)
    d = jobs.job_dir(job_id)
    status = jobs.read_status(d) if d else None
    row = db.get_paper(job_id)
    owner = _owner_id(user)
    if status is not None and status.get("owner") == owner:
        return d, status, row
    if row is not None and row["user_id"] == owner and status is None:
        return None, None, row
    raise HTTPException(404, NOT_FOUND)


@app.get("/api/papers")
def list_my_papers(limit: int = Query(default=30, ge=1, le=100), offset: int = Query(default=0, ge=0),
                   user: db.User | None = Depends(auth.current_user)):
    """The signed-in teacher's finished papers, newest first (for the "আমার প্রশ্নপত্র" page)."""
    rows, total = db.list_papers(_owner_id(user), limit, offset)
    local_until = time.time() - get_settings().job_ttl_hours * 3600
    papers = [
        {
            "job_id": r["job_id"], "created_at": r["created_at"], "class_level": r["class_level"],
            "subject": r["subject"], "semester": r["semester"], "topic": r["topic"], "scope": r["scope"],
            "full_marks": r["full_marks"], "duration_minutes": r["duration_minutes"],
            "question_count": r["question_count"], "has_key": bool(r["has_key"]),
            # Available if stored in R2, or still in the local folder.
            "available": bool(r["stored"]) or (r["created_at"] > local_until and jobs.job_dir(r["job_id"]) is not None),
        }
        for r in rows
    ]
    return {"papers": papers, "total": total, "storage": get_storage() is not None}


@app.get("/api/papers/{job_id}")
def job_status(job_id: str, user: db.User | None = Depends(auth.current_user)):
    d, status, row = _find_paper(job_id, user)
    if status is None:   # an older paper: rebuild the result from the database row and the stored JSON
        return _stored_result(job_id, row)
    state = status.get("status")
    if state == "pending" and job_id not in RUNNING:
        state = "failed"  # the server restarted while this paper was being written
        status["error"] = "সার্ভার পুনরায় চালু হওয়ায় প্রশ্নপত্রটি শেষ হয়নি। আবার তৈরি করুন।"
    out = {
        "job_id": job_id,
        "status": state,
        "elapsed_seconds": round((status.get("finished") or time.time()) - status.get("created", time.time())),
    }
    if state == "failed":
        out["error"] = status.get("error")
    if state == "done":
        out.update(status["result"])
    return out


def _stored_result(job_id: str, row: dict) -> dict:
    storage = get_storage()
    if row["status"] != "done" or not row["stored"] or storage is None:
        raise HTTPException(404, NOT_FOUND)
    try:
        paper = json.loads(storage.read(storage_mod.object_key(row["user_id"], job_id, "paper.json")))
    except Exception as e:
        log.exception("could not read paper.json of %s from R2", job_id)
        raise HTTPException(502, "সংরক্ষিত প্রশ্নপত্রটি এখন খোলা যাচ্ছে না। একটু পরে আবার চেষ্টা করুন।") from e
    s = get_settings()
    cost = None if row["cost_usd"] is None else {
        "usd": row["cost_usd"], "inr": round(row["cost_usd"] * s.usd_to_inr, 2), "api_calls": 1,
        "input_tokens": None, "output_tokens": None,
    }
    return {"job_id": job_id, "status": "done", "elapsed_seconds": None,
            **_result_payload(job_id, paper, cost, bool(row["has_key"]))}


@app.get("/api/papers/{job_id}/{name}")
def download(job_id: str, name: str, user: db.User | None = Depends(auth.current_user)):
    """Open a paper's PDF (or JSON): from the local folder if it's still there, else via a short-lived R2 link."""
    if name not in storage_mod.STORED_FILES:
        raise HTTPException(404)
    d, status, row = _find_paper(job_id, user)
    if d is not None and (d / name).is_file():
        media = storage_mod.STORED_FILES[name]
        return FileResponse(d / name, media_type=media, filename=f"{job_id[:8]}-{name}",
                            content_disposition_type="inline")
    storage = get_storage()
    if row is None or not row["stored"] or storage is None or (name == "key.pdf" and not row["has_key"]):
        raise HTTPException(404, NOT_FOUND)
    url = storage.url(storage_mod.object_key(row["user_id"], job_id, name), get_settings().r2_url_seconds)
    return RedirectResponse(url, status_code=302, headers={"Cache-Control": "no-store"})


@app.delete("/api/papers/{job_id}")
def delete_paper(job_id: str, user: db.User | None = Depends(auth.current_user)):
    """A teacher removes one of their papers: local files, the R2 copy and the history entry (the cost stays in
    the admin's totals)."""
    if job_id in RUNNING:
        raise HTTPException(409, "এই প্রশ্নপত্রটি এখনও তৈরি হচ্ছে।")
    d, status, row = _find_paper(job_id, user)
    storage = get_storage()
    if row is not None and row["stored"] and storage is not None:
        try:
            storage.delete([storage_mod.object_key(row["user_id"], job_id, n) for n in storage_mod.STORED_FILES])
        except Exception as e:
            log.exception("could not delete %s from R2", job_id)
            raise HTTPException(502, "প্রশ্নপত্রটি এখন মোছা যাচ্ছে না। একটু পরে আবার চেষ্টা করুন।") from e
    if d is not None:
        shutil.rmtree(d, ignore_errors=True)
    if row is not None:
        db.mark_paper_deleted(job_id)
    log.info("paper %s deleted by %s", job_id, _owner_id(user))
    return {"deleted": True}


# ---------- question bank ----------

@app.get("/api/bank")
def bank_search(class_level: int = Query(ge=5, le=12), subject: str = Query(max_length=40),
                semester: int | None = None, chapter: str | None = Query(default=None, max_length=200),
                group: str | None = Query(default=None, pattern="^(mcq|very_short|short|long)$"),
                difficulty: str | None = Query(default=None, pattern="^(easy|medium|hard)$"),
                q: str | None = Query(default=None, max_length=100),
                sort: str = Query(default="chapter", pattern="^(chapter|-?marks|-?difficulty|type|newest)$"),
                limit: int = Query(default=30, ge=1, le=100), offset: int = Query(default=0, ge=0),
                user: db.User | None = Depends(auth.current_user)):
    """Shared question bank for all signed-in teachers: questions for one class and subject, with filters."""
    questions, total = bank.search(class_level, subject, semester=semester, chapter=chapter, group=group,
                                   difficulty=difficulty, text=q, sort=sort, limit=limit, offset=offset)
    return {"questions": questions, "total": total, "facets": bank.facets(class_level, subject, semester)}


@app.delete("/api/bank/{question_id}")
def bank_delete(question_id: int, admin: db.User = Depends(auth.admin_user)):
    """Admins remove a poor question from the bank (it stays in the papers it appeared in)."""
    if not bank.delete(question_id):
        raise HTTPException(404, "প্রশ্নটি পাওয়া যায়নি।")
    backup.mark_dirty()
    log.info("admin %s removed bank question %s", admin.id, question_id)
    return {"deleted": True}


class BankPaperRequest(BaseModel):
    question_ids: list[int] = Field(min_length=1, max_length=bank.MAX_BUILD_QUESTIONS)
    duration_minutes: int = Field(default=60, ge=15, le=240)
    exam_name: str | None = Field(default=None, max_length=120)
    school_name: str | None = Field(default=None, max_length=120)
    font: str | None = Field(default=None, pattern="^(sans|serif)$")
    page_size: str = Field(default="a4", pattern="^(a4|a5|b5)$")
    include_answer_key: bool = True


@app.post("/api/bank/papers")
async def bank_build_paper(body: BankPaperRequest, user: db.User | None = Depends(auth.current_user)):
    """Make a paper from chosen bank questions: no Claude call, so it's instant and free. Lands in history."""
    ids = list(dict.fromkeys(body.question_ids))
    questions = await run_in_threadpool(bank.get_many, ids)
    if len(questions) != len(ids):
        raise HTTPException(404, "কিছু প্রশ্ন আর প্রশ্নভাণ্ডারে নেই। তালিকাটি আবার খুলুন।")
    if len({(q["class_level"], q["subject"], q["language"]) for q in questions}) != 1:
        raise HTTPException(422, "একটি প্রশ্নপত্রের সব প্রশ্ন একই শ্রেণি, বিষয় আর ভাষার হতে হবে।")
    total = sum(q["marks"] for q in questions)
    if not 5 <= total <= 100:
        raise HTTPException(422, f"বাছাই করা প্রশ্নের মোট নম্বর {total}; প্রশ্নপত্রের পূর্ণমান ৫ থেকে ১০০ হতে হবে।")
    try:
        paper = Paper.model_validate(bank.build_paper(
            questions, duration_minutes=body.duration_minutes, exam_name=body.exam_name,
            school_name=body.school_name, font=body.font, page_size=body.page_size))
    except ValueError as e:
        raise HTTPException(422, f"এই প্রশ্নগুলি দিয়ে প্রশ্নপত্র বানানো গেল না: {e}") from e

    owner = user.id if user else None
    job_id, job_path = jobs.new_job_dir()
    modes = ("paper", "key") if body.include_answer_key else ("paper",)
    try:
        await run_in_threadpool(render_paper, paper, job_path, modes)
    except RenderError as e:
        shutil.rmtree(job_path, ignore_errors=True)
        log.error("render failed for bank paper %s: %s", job_id, e)
        raise HTTPException(500, "প্রশ্নপত্রের PDF বানানো যায়নি। আবার চেষ্টা করুন।") from e

    result = _result_payload(job_id, paper.model_dump(mode="json"), {"usd": 0.0, "inr": 0.0, "api_calls": 0,
                             "input_tokens": 0, "output_tokens": 0}, body.include_answer_key)
    jobs.write_status(job_path, {"status": "done", "owner": owner, "created": time.time(), "finished": time.time(),
                                 "result": result})
    stored = False
    storage = get_storage()
    if storage is not None:
        try:
            title = f"class{paper.class_level}-{questions[0]['subject']}-bank-{time.strftime('%Y-%m-%d')}-{job_id[:6]}"
            await run_in_threadpool(storage_mod.upload_job, storage, owner, job_id, job_path, title)
            stored = True
        except Exception:
            log.exception("could not upload bank paper %s to R2", job_id)
    await run_in_threadpool(lambda: db.log_paper(
        job_id, owner, paper.class_level, questions[0]["subject"], paper.full_marks, paper.semester, "done", 0.0,
        topic=paper.topic, scope="bank", language=paper.language, duration_minutes=paper.duration_minutes,
        question_count=len(questions), has_key=body.include_answer_key, stored=stored))
    backup.mark_dirty()
    if stored:
        await run_in_threadpool(shutil.rmtree, job_path, True)
    log.info("bank paper %s built by %s from %d questions", job_id, owner, len(questions))
    return {"job_id": job_id, "status": "done", "elapsed_seconds": 0, **result}
