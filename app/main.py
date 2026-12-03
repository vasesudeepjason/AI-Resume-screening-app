"""Web server for CV Screening by Shreshta.

Run from the project folder:
    .venv\\Scripts\\python -m uvicorn app.main:app --port 8000
"""
from __future__ import annotations

import json
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

from . import embeddings, engine, llm, parsing  # noqa: E402  (after .env is loaded)
from . import skills as sk  # noqa: E402

llm.ENV_PATH = ROOT / ".env"

STATIC = Path(__file__).resolve().parent / "static"
JOBS = ROOT / "data" / "jobs"

MAX_FILES = 60
MAX_BYTES = 5 * 1024 * 1024
ALLOWED = (".pdf", ".docx", ".txt", ".md")

app = FastAPI(title="CV Screening by Shreshta")
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/api/config")
def get_config():
    return {
        "embedding": embeddings.status(),
        "llm": llm.status(),
        "weights": engine.DEFAULT_WEIGHTS,
        "skills": sk.TAXONOMY and {cat: list(items) for cat, items in sk.TAXONOMY.items()},
        "names": engine.sg.NAME_VARIANTS,
        "jobs": [
            {"id": p.stem, "title": p.read_text(encoding="utf-8").splitlines()[0], "text": p.read_text(encoding="utf-8")}
            for p in sorted(JOBS.glob("*.txt"))
        ],
    }


class JobText(BaseModel):
    job_text: str


@app.post("/api/job-skills")
def job_skills(body: JobText):
    return {"skills": sk.job_skills(body.job_text), "years": engine.job_years(body.job_text)}


@app.post("/api/screen")
async def screen(
    job_text: str = Form(...),
    blind: bool = Form(False),
    required_skills: str = Form(""),
    files: list[UploadFile] = File(default=[]),
):
    if len(job_text.split()) < 15:
        raise HTTPException(400, "The job description is too short to screen against. Paste the full text.")

    docs = []
    skipped = []
    for upload in files[:MAX_FILES]:
        name = upload.filename or "upload"
        if not name.lower().endswith(ALLOWED):
            skipped.append(f"{name}: only PDF, Word (.docx) and text files are supported")
            continue
        data = await upload.read()
        if len(data) > MAX_BYTES:
            skipped.append(f"{name}: larger than 5 MB")
            continue
        try:
            text, hidden = parsing.extract_text(name, data)
        except Exception:  # noqa: BLE001 - a broken file should not stop the batch
            skipped.append(f"{name}: the file could not be read")
            continue
        if len(text.split()) < 5:
            skipped.append(f"{name}: no text found (a scanned image?)")
            continue
        docs.append({"filename": name, "text": text, "hidden": hidden})

    if not docs:
        raise HTTPException(400, "No CVs to screen. Upload at least one CV. " + " ".join(skipped))

    required = None
    if required_skills.strip():
        try:
            required = [str(s) for s in json.loads(required_skills)]
        except (json.JSONDecodeError, TypeError):
            raise HTTPException(400, "required_skills must be a JSON list.") from None

    result = await run_in_threadpool(engine.screen, job_text, docs, blind, required)
    result["skipped"] = skipped
    result["llm"] = llm.status()
    return result


class AuditRequest(BaseModel):
    sid: str


def _session(sid: str) -> engine.Session:
    session = engine.SESSIONS.get(sid)
    if session is None:
        raise HTTPException(404, "This screening session has expired. Run the screening again.")
    return session


@app.post("/api/audit")
def audit(body: AuditRequest):
    return engine.audit(_session(body.sid))


class LLMRequest(BaseModel):
    sid: str
    candidate_id: str
    blind: bool = True
    variant: int | None = None


@app.post("/api/llm")
def llm_assess(body: LLMRequest):
    session = _session(body.sid)
    if body.variant is not None and not 0 <= body.variant < len(engine.sg.NAME_VARIANTS):
        raise HTTPException(400, "Unknown name variant.")
    try:
        text, variant = engine.llm_text(session, body.candidate_id, body.blind, body.variant)
    except KeyError:
        raise HTTPException(404, "Unknown candidate.") from None
    try:
        result = llm.assess(session.job_text, text)
    except llm.LLMError as exc:
        raise HTTPException(502, str(exc)) from None
    result["blind"] = body.blind
    result["variant"] = variant
    return result


class KeyUpdate(BaseModel):
    provider: str
    key: str


def _local_only(request: Request) -> None:
    """The key settings are for the person at this computer. Refuse other
    machines, and other websites that try to post to this server."""
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1"):
        raise HTTPException(403, "Settings can only be opened on the computer the app runs on.")
    origin = request.headers.get("origin")
    if origin and origin.split("://", 1)[-1] != request.headers.get("host", ""):
        raise HTTPException(403, "Requests from other sites are not allowed.")


@app.get("/api/settings/llm")
def get_llm_settings(request: Request):
    _local_only(request)
    return llm.settings()


@app.post("/api/settings/llm")
def set_llm_key(body: KeyUpdate, request: Request):
    _local_only(request)
    try:
        model = llm.check_key(body.provider, body.key)
    except llm.LLMError as exc:
        raise HTTPException(400, str(exc)) from None
    llm.save_key(body.provider, body.key, model)
    return llm.settings()


@app.delete("/api/settings/llm")
def remove_llm_key(request: Request):
    _local_only(request)
    llm.remove_key()
    return llm.settings()
