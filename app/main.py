import asyncio
import logging
import subprocess
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from app import accounts, auth, boards, db, jobs
from app.config import get_settings
from app.llm import factory
from app.llm.base import GenerationError
from app.models import GenerateRequest
from app.pricing import estimate_cost
from app.ratelimit import RateLimiter
from app.render import RenderError, render_paper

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
    yield


app = FastAPI(title="Question Paper Creator", lifespan=lifespan)
app.include_router(accounts.router)

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC_DIR / "index.html", media_type="text/html")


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
             "or_questions": s.or_questions}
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
    jobs.write_status(job_path, status)
    cost = (status.get("result") or {}).get("cost", {}).get("usd")
    try:
        await run_in_threadpool(db.log_paper, job_id, owner, req.class_level, req.subject, req.full_marks,
                                req.semester, status["status"], cost)
    except Exception:
        log.exception("could not log paper %s", job_id)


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

    base = f"/api/papers/{job_id}"
    return {
        "model": get_settings().claude_model,
        "paper_url": f"{base}/paper.pdf",
        "key_url": f"{base}/key.pdf" if req.include_answer_key else None,
        "json_url": f"{base}/paper.json",
        "paper": paper.model_dump(mode="json"),
        "cost": cost,
    }


def _own_job(job_id: str, user: db.User | None) -> tuple[Path, dict]:
    """The job's folder and status, if it exists and belongs to this user (404 otherwise, never 403)."""
    d = jobs.job_dir(job_id)
    status = jobs.read_status(d) if d else None
    if d is None or status is None or status.get("owner") != (user.id if user else None):
        raise HTTPException(404, "প্রশ্নপত্রটি পাওয়া যায়নি বা মেয়াদ শেষ হয়ে গেছে।")
    return d, status


@app.get("/api/papers/{job_id}")
def job_status(job_id: str, user: db.User | None = Depends(auth.current_user)):
    d, status = _own_job(job_id, user)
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


@app.get("/api/papers/{job_id}/{name}")
def download(job_id: str, name: str, user: db.User | None = Depends(auth.current_user)):
    if name not in {"paper.pdf", "key.pdf", "paper.json"}:
        raise HTTPException(404)
    d, _ = _own_job(job_id, user)
    if not (d / name).is_file():
        raise HTTPException(404, "প্রশ্নপত্রটি পাওয়া যায়নি বা মেয়াদ শেষ হয়ে গেছে।")
    media = "application/json" if name.endswith(".json") else "application/pdf"
    return FileResponse(d / name, media_type=media, filename=f"{job_id[:8]}-{name}")
