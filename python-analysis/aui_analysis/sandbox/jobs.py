"""In-memory background jobs for sandbox verification.

A build can take minutes, so /verify returns a job id straight away and the
client polls for progress. One worker thread means one sandbox at a time:
an Angular install + build needs a few GB of RAM, and running several at
once on a small server would make all of them fail. Extra jobs queue up.

This is deliberately simple; it is lost on restart. When rails-api exists,
jobs move to Sidekiq + Postgres.
"""
from __future__ import annotations

import logging
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from .runners import SandboxError

log = logging.getLogger(__name__)

MAX_KEPT_JOBS = 100

# A job's work function receives `update(report_dict)` for live progress and
# returns the final report dict.
Work = Callable[[Callable[[dict], None]], dict]


class VerifyJobs:
    def __init__(self):
        self._jobs: dict[str, dict] = {}  # in submission order
        self._job_for_key: dict[str, str] = {}
        self._lock = threading.Lock()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="aui-verify")

    def submit(self, work: Work, key: str | None = None) -> str:
        """Queue `work`. With a key, asking again while that job is still queued
        or running returns the same job instead of starting a duplicate."""
        with self._lock:
            earlier = self._jobs.get(self._job_for_key.get(key, ""))
            if earlier and earlier["status"] in ("queued", "running"):
                return earlier["id"]
            job_id = uuid.uuid4().hex
            if len(self._jobs) >= MAX_KEPT_JOBS:
                self._jobs.pop(next(iter(self._jobs)))
            self._jobs[job_id] = {"id": job_id, "status": "queued", "report": None, "error": None}
            if key:
                self._job_for_key[key] = job_id
        self._executor.submit(self._run, job_id, work)
        return job_id

    def get(self, job_id: str) -> dict | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            result = dict(job)
            if job["status"] == "queued":
                # how many earlier jobs still have to finish before this one starts
                ahead = 0
                for other_id, other in self._jobs.items():
                    if other_id == job_id:
                        break
                    ahead += other["status"] in ("queued", "running")
                result["ahead"] = ahead
            return result

    def _set(self, job_id: str, **fields) -> None:
        with self._lock:
            if job_id in self._jobs:  # may have been evicted while running
                self._jobs[job_id].update(fields)

    def _run(self, job_id: str, work: Work) -> None:
        self._set(job_id, status="running")
        try:
            report = work(lambda r: self._set(job_id, report=r))
            self._set(job_id, status="done", report=report)
        except (SandboxError, ValueError) as e:
            self._set(job_id, status="error", error=str(e))
        except Exception:
            log.exception("verification job %s crashed", job_id)
            self._set(job_id, status="error", error="Verification failed unexpectedly.")
