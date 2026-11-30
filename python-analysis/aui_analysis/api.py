"""Thin HTTP wrapper around the deterministic analyzer.

Exposes a single endpoint the frontend calls. Owns nothing analytical itself —
just: accept a repo reference, materialize it into a local path (shallow git
clone for a URL, pass-through for an already-local path), call analyze_repo(),
clean up, return JSON. No auth, no persistence, no job queue — that's rails-api's
job later. This is the Phase-0 demo slice only.
"""
from __future__ import annotations

import re
import subprocess
import tempfile
import zipfile
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .analyzers import analyze_repo

app = FastAPI(title="AUI Analysis API", version="0.1.0")

# Local-dev only: the Angular dev server's origin. Tighten before any real deploy.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:4200"],
    allow_methods=["POST"],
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
        raise HTTPException(status_code=422, detail=f"Could not clone repo: {proc.stderr.strip()[:300]}")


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
        _clone_shallow(req.repo_url.strip(), dest)
        # Ephemeral by design: the clone is removed when this block exits,
        # regardless of success or failure below.
        try:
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


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
