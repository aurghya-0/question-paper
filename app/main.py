import logging
import shutil
import subprocess
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import boards, jobs
from app.config import get_settings
from app.llm import factory
from app.llm.base import GenerationError
from app.models import GenerateRequest
from app.pricing import estimate_cost
from app.ratelimit import RateLimiter
from app.render import RenderError, render_paper

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    get_settings().output_dir.mkdir(parents=True, exist_ok=True)
    jobs.cleanup_old_jobs()
    yield


app = FastAPI(title="Question Paper Creator", lifespan=lifespan)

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
                    {"key": k, "bn": bn, "en": en, "default_language": boards.default_language(k)}
                    for k, (bn, en) in boards.subjects_for_class(c).items()
                ],
            }
            for c in range(5, 13)
        ]
    }


def _limiter() -> RateLimiter:
    if not hasattr(app.state, "limiter"):
        s = get_settings()
        app.state.limiter = RateLimiter(
            s.rate_limit_per_ip_per_hour, s.daily_paper_limit, s.max_concurrent_generations
        )
    return app.state.limiter


@app.post("/api/papers")
async def create_paper(req: GenerateRequest, request: Request):
    limiter = _limiter()
    ip = request.client.host if request.client else "unknown"
    rejection = limiter.acquire(ip)
    if rejection:
        log.info("rate limited %s: %s", ip, rejection.message)
        raise HTTPException(429, rejection.message, headers={"Retry-After": str(rejection.retry_after)})
    try:
        return await _generate(req)
    finally:
        limiter.release()


async def _generate(req: GenerateRequest) -> dict:
    try:
        generator = factory.get_generator()
        result = await generator.generate(req)
    except GenerationError as e:
        raise HTTPException(502, str(e)) from e
    paper = result.paper
    cost = estimate_cost(result.usage, get_settings())
    log.info("paper class=%s subject=%s marks=%s cost=$%.4f tokens in=%s out=%s calls=%s",
             req.class_level, req.subject, req.full_marks, cost["usd"], cost["input_tokens"],
             cost["output_tokens"], cost["api_calls"])

    await run_in_threadpool(jobs.cleanup_old_jobs)  # keep disk use bounded on long-running servers
    job_id, job_path = jobs.new_job_dir()
    modes = ("paper", "key") if req.include_answer_key else ("paper",)
    try:
        await run_in_threadpool(render_paper, paper, job_path, modes)
    except RenderError as e:
        log.error("render failed for job %s: %s", job_id, e)
        shutil.rmtree(job_path, ignore_errors=True)
        raise HTTPException(500, "The paper was generated but could not be turned into a PDF.") from e

    base = f"/api/papers/{job_id}"
    return {
        "job_id": job_id,
        "model": get_settings().claude_model,
        "paper_url": f"{base}/paper.pdf",
        "key_url": f"{base}/key.pdf" if req.include_answer_key else None,
        "json_url": f"{base}/paper.json",
        "paper": paper.model_dump(mode="json"),
        "cost": cost,
    }


@app.get("/api/papers/{job_id}/{name}")
def download(job_id: str, name: str):
    if name not in {"paper.pdf", "key.pdf", "paper.json"}:
        raise HTTPException(404)
    d = jobs.job_dir(job_id)
    if d is None or not (d / name).is_file():
        raise HTTPException(404, "Paper not found or expired")
    media = "application/json" if name.endswith(".json") else "application/pdf"
    return FileResponse(d / name, media_type=media, filename=f"{job_id[:8]}-{name}")



