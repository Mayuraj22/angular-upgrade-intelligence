"""Thin HTTP wrapper around the deterministic analyzer.

/analyze and /analyze-zip own nothing analytical themselves - they materialize
the repo into a temp dir (shallow clone or zip extract), call analyze_repo(),
clean up, return JSON. /explain asks the RAG explainer about one finding the
user clicked on. No auth, no persistence, no job queue — that's rails-api's
job later. This is the Phase-0 demo slice only.
"""
from __future__ import annotations

import re
import subprocess
import tempfile
import threading
import zipfile
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .analyzers import analyze_repo
from .analyzers.codemods import with_required_imports
from .analyzers.versions import detect_versions, parse_version
from .rag.explain import Explainer
from .rag.llm import LLMError, generator_from_env
from .rag.retrieve import Retriever, fastembed_embedder
from .sandbox.jobs import VerifyJobs
from .sandbox.runners import open_sandbox
from .sandbox.upgrade import run_upgrade
from .sandbox.verify import verify_changes

@asynccontextmanager
async def lifespan(_: FastAPI):
    # Load the embedding model in the background so the first "Why is this
    # risky?" click doesn't pay for it, without delaying server startup.
    threading.Thread(target=get_explainer, daemon=True).start()
    yield


app = FastAPI(title="AUI Analysis API", version="0.1.0", lifespan=lifespan)

# Local-dev only: any localhost port, so the dev server can move off 4200.
# Tighten to the real frontend origin before any deploy.
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"http://localhost:\d+",
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

_GIT_URL = re.compile(r"^https://github\.com/[\w.-]+/[\w.-]+(?:\.git)?/?$")


class AnalyzeRequest(BaseModel):
    repo_url: str = Field(..., description="Public GitHub repo URL, e.g. https://github.com/org/repo")
    target_major: int = Field(..., ge=2, le=40)


class AnalyzeResponse(BaseModel):
    repo_url: str
    # result carries versions/risk/dependency_issues/findings/roadmap/diffs -
    # kept as a dict rather than a strict schema since it's a straight passthrough
    # of analyze_repo()'s own output, which already shapes and tests itself.
    result: dict


def _clone_shallow(repo_url: str, dest: Path) -> None:
    proc = subprocess.run(
        ["git", "clone", "--depth", "1", repo_url, str(dest)],
        capture_output=True, text=True, timeout=120,
    )
    if proc.returncode != 0:
        raise ValueError(f"Could not clone repo: {proc.stderr.strip()[:300]}")


def _extract_zip_safely(zip_path: Path, dest: Path) -> Path:
    """Extract, guarding against zip-slip (entries that escape dest via '../').

    If the archive has a single top-level folder (the common case for a
    "download repo as zip"), unwrap it so dest behaves like a cloned repo root.
    """
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        for member in zf.namelist():
            target = (dest / member).resolve()
            if not str(target).startswith(str(dest.resolve())):
                raise HTTPException(status_code=422, detail="Zip contains an unsafe path.")
        zf.extractall(dest)

    entries = list(dest.iterdir())
    if len(entries) == 1 and entries[0].is_dir():
        return entries[0]
    return dest


@app.post("/analyze", response_model=AnalyzeResponse)
def analyze(req: AnalyzeRequest) -> AnalyzeResponse:
    if not _GIT_URL.match(req.repo_url.strip()):
        raise HTTPException(status_code=422, detail="Only public GitHub repo URLs are supported right now.")

    with tempfile.TemporaryDirectory(prefix="aui-clone-") as tmp:
        dest = Path(tmp) / "repo"
        # Ephemeral by design: the clone is removed when this block exits,
        # regardless of success or failure below.
        try:
            _clone_shallow(req.repo_url.strip(), dest)
            result = analyze_repo(dest, req.target_major)
        except (FileNotFoundError, ValueError) as e:
            raise HTTPException(status_code=422, detail=str(e)) from e

    return AnalyzeResponse(repo_url=req.repo_url, result=result)


@app.post("/analyze-zip", response_model=AnalyzeResponse)
async def analyze_zip(file: UploadFile, target_major: int = Form(..., ge=2, le=40)) -> AnalyzeResponse:
    if not file.filename or not file.filename.lower().endswith(".zip"):
        raise HTTPException(status_code=422, detail="Please upload a .zip file.")

    with tempfile.TemporaryDirectory(prefix="aui-zip-") as tmp:
        zip_path = Path(tmp) / "upload.zip"
        zip_path.write_bytes(await file.read())
        repo_root = _extract_zip_safely(zip_path, Path(tmp) / "extracted")
        try:
            result = analyze_repo(repo_root, target_major)
        except (FileNotFoundError, ValueError) as e:
            raise HTTPException(status_code=422, detail=str(e)) from e

    return AnalyzeResponse(repo_url=file.filename, result=result)


class ExplainFinding(BaseModel):
    rule_id: str
    title: str
    severity: str
    snippet: str = Field(..., max_length=500)
    introduced_in: int


class ExplainRequest(BaseModel):
    finding: ExplainFinding
    target_major: int = Field(..., ge=2, le=40)


# Warmed in the background at startup (see lifespan). The lock stops a click
# that arrives mid-warm-up from loading the model a second time.
_explainer: Explainer | None = None
_explainer_lock = threading.Lock()
# Same rule + same line + same target always gets the same answer, so repeat
# clicks don't cost another LLM call. Bounded so it can't grow forever.
_explain_cache: dict[tuple, dict] = {}
_EXPLAIN_CACHE_MAX = 500


def get_explainer() -> Explainer | None:
    """None when no LLM provider key is configured."""
    global _explainer
    with _explainer_lock:
        if _explainer is None:
            generate = generator_from_env()
            if generate is None:
                return None
            _explainer = Explainer(Retriever(fastembed_embedder()), generate)
    return _explainer


@app.post("/explain")
def explain(req: ExplainRequest) -> dict:
    key = (req.finding.rule_id, req.finding.snippet, req.target_major)
    if key in _explain_cache:
        return _explain_cache[key]
    explainer = get_explainer()
    if explainer is None:
        raise HTTPException(status_code=503, detail="AI explanations are not configured on this server.")

    try:
        result = explainer.explain(req.finding.model_dump(), req.target_major).to_dict()
    except LLMError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message) from e

    if len(_explain_cache) >= _EXPLAIN_CACHE_MAX:
        _explain_cache.pop(next(iter(_explain_cache)))
    _explain_cache[key] = result
    return result


class ApprovedChange(BaseModel):
    rule_id: str
    file: str
    line: int


class VerifyRequest(BaseModel):
    repo_url: str
    target_major: int = Field(..., ge=2, le=40)
    approved: list[ApprovedChange] = Field(..., min_length=1, max_length=200)


_verify_jobs = VerifyJobs()


def _run_verification(repo_url: str, target_major: int, approved: set[tuple], update) -> dict:
    """Re-clone and re-analyze server-side, then verify only the approved diffs.

    The client says *which* changes were approved, never *what* they are, so a
    request can't smuggle arbitrary code into the build.
    """
    with tempfile.TemporaryDirectory(prefix="aui-verify-") as tmp:
        repo = Path(tmp) / "repo"
        _clone_shallow(repo_url, repo)
        result = analyze_repo(repo, target_major)
        diffs = with_required_imports(result["diffs"], approved)
        rxjs = parse_version(result["versions"]["rxjs"])
        report = verify_changes(
            repo, diffs,
            lambda: open_sandbox(repo, result["current_major"]),
            current_major=result["current_major"],
            rxjs_major=rxjs[0] if rxjs else None,
            on_progress=lambda r: update(r.to_dict()),
        )
        return report.to_dict()


@app.post("/verify", status_code=202)
def start_verify(req: VerifyRequest) -> dict:
    repo_url = req.repo_url.strip()
    if not _GIT_URL.match(repo_url):
        raise HTTPException(status_code=422, detail="Verification needs a public GitHub repo URL.")
    approved = {(a.rule_id, a.file, a.line) for a in req.approved}
    job_id = _verify_jobs.submit(
        lambda update: _run_verification(repo_url, req.target_major, approved, update)
    )
    return {"job_id": job_id}


@app.get("/verify/{job_id}")
def get_verify(job_id: str) -> dict:
    job = _verify_jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Verification job not found (it may have expired).")
    return job


class UpgradeRequest(BaseModel):
    repo_url: str
    target_major: int = Field(..., ge=2, le=40)


MAX_UPGRADE_HOPS = 6

# Its own queue: an upgrade can run for 20+ minutes and must not hold up
# the short verification jobs behind it.
_upgrade_jobs = VerifyJobs()


def _run_upgrade(repo_url: str, target_major: int, update) -> dict:
    with tempfile.TemporaryDirectory(prefix="aui-upgrade-src-") as tmp:
        repo = Path(tmp) / "repo"
        _clone_shallow(repo_url, repo)
        current = parse_version(detect_versions(repo).angular)
        if current is None:
            raise ValueError("Could not detect @angular/core version.")
        current_major = current[0]
        if target_major <= current_major:
            raise ValueError(f"Target {target_major} must be greater than current {current_major}.")
        if target_major - current_major > MAX_UPGRADE_HOPS:
            raise ValueError(f"Upgrades of more than {MAX_UPGRADE_HOPS} major versions are not supported; "
                             f"pick a target up to {current_major + MAX_UPGRADE_HOPS}.")
        report = run_upgrade(
            repo, open_sandbox,
            current_major=current_major, target_major=target_major,
            on_progress=lambda r: update(r.to_dict()),
        )
        return report.to_dict()


@app.post("/upgrade", status_code=202)
def start_upgrade(req: UpgradeRequest) -> dict:
    repo_url = req.repo_url.strip()
    if not _GIT_URL.match(repo_url):
        raise HTTPException(status_code=422, detail="The upgrade run needs a public GitHub repo URL.")
    job_id = _upgrade_jobs.submit(
        lambda update: _run_upgrade(repo_url, req.target_major, update),
        key=f"{repo_url}|{req.target_major}",  # a second click joins the run already going
    )
    return {"job_id": job_id}


@app.get("/upgrade/{job_id}")
def get_upgrade(job_id: str) -> dict:
    job = _upgrade_jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Upgrade job not found (it may have expired).")
    return job


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
