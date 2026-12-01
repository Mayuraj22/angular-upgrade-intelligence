"""Prove approved changes against the project's own build and tests.

Order matters:
1. install   - with lifecycle scripts disabled; the only step with network
2. baseline  - build the untouched code, so we know whether the project even
               builds in our sandbox before blaming the changes
3. build     - build again with the approved changes written in
4. test      - run the project's unit tests, if it has a test target

Comparing baseline vs build is what makes the verdict trustworthy: a project
that never built here gives "inconclusive", not a false "your change broke it".
"""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, ContextManager

from ..analyzers.codemods import MIN_ANGULAR_FOR_FIX
from .apply import apply_diffs

STEP_NAMES = ["install", "baseline", "build", "test"]
TIMEOUTS = {"install": 900, "baseline": 600, "build": 600, "test": 600}

VERDICT_MESSAGES = {
    "passed": "The project still builds and its tests pass with these changes.",
    "fixed_build": "The project did not build before, and builds with these changes.",
    "broke_build": "The project built before these changes and fails to build with them.",
    "tests_failed": "The project builds, but unit tests fail with these changes "
                    "(we did not check whether they failed before).",
    "inconclusive": "The project does not build in the sandbox even without these changes, "
                    "so the changes could not be judged.",
    "install_failed": "Dependencies could not be installed in the sandbox.",
    "nothing_to_apply": "Nothing was built: none of the approved changes can be applied "
                        "to the project as it is today.",
}


@dataclass
class Step:
    name: str
    status: str = "pending"  # pending | running | passed | failed | skipped
    seconds: float = 0.0
    log_tail: str = ""


@dataclass
class VerifyReport:
    steps: list[Step] = field(default_factory=lambda: [Step(n) for n in STEP_NAMES])
    applied: list[dict] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)
    verdict: str | None = None
    message: str | None = None

    def step(self, name: str) -> Step:
        return next(s for s in self.steps if s.name == name)

    def finish(self, verdict: str) -> "VerifyReport":
        self.verdict = verdict
        self.message = VERDICT_MESSAGES[verdict]
        for s in self.steps:
            if s.status == "pending":
                s.status = "skipped"
        return self

    def to_dict(self) -> dict:
        return asdict(self)


def _install_command(repo: Path) -> str:
    verb = "ci" if (repo / "package-lock.json").exists() else "install"
    return f"npm {verb} --ignore-scripts --no-audit --no-fund"


def _has_test_target(repo: Path) -> bool:
    try:
        projects = json.loads((repo / "angular.json").read_text(encoding="utf-8"))["projects"]
    except (OSError, ValueError, KeyError):
        return False
    return any("test" in p.get("architect", {}) for p in projects.values())


def verify_changes(
    repo: Path,
    diffs: list[dict],
    open_sandbox: Callable[[], ContextManager],
    *,
    current_major: int,
    on_progress: Callable[[VerifyReport], None] = lambda r: None,
) -> VerifyReport:
    """Apply the approved diffs and, if anything applied, build and test them.

    The project is built on its *current* Angular version, so fixes whose
    output needs a newer Angular (e.g. @if needs 17) are skipped rather than
    reported as breaking the build. The sandbox is only opened once there is
    something to build.
    """
    report = VerifyReport()
    buildable, too_new = [], []
    for d in diffs:
        needs = MIN_ANGULAR_FOR_FIX.get(d["rule_id"], 0)
        if needs > current_major:
            too_new.append({
                "rule_id": d["rule_id"], "file": d["file"], "line": d["line"],
                "reason": f"needs Angular {needs}+ (project is on {current_major}); verify after upgrading",
            })
        else:
            buildable.append(d)

    patch = apply_diffs(repo, buildable)
    report.applied, report.skipped = patch.applied, too_new + patch.skipped
    if not patch.files:
        return report.finish("nothing_to_apply")

    with open_sandbox() as sandbox:
        return _build_and_test(repo, patch.files, sandbox, report, on_progress)


def _build_and_test(repo, patched_files, sandbox, report, on_progress) -> VerifyReport:
    def run(name: str, command: str) -> bool:
        step = report.step(name)
        step.status = "running"
        on_progress(report)
        started = time.monotonic()
        code, output = sandbox.run(command, TIMEOUTS[name])
        step.seconds = round(time.monotonic() - started, 1)
        step.status = "passed" if code == 0 else "failed"
        step.log_tail = output
        on_progress(report)
        return code == 0

    if not run("install", _install_command(repo)):
        return report.finish("install_failed")
    sandbox.disconnect_network()

    baseline_ok = run("baseline", "npx ng build")
    for rel_path, text in patched_files.items():
        sandbox.write_file(rel_path, text)
    build_ok = run("build", "npx ng build")

    if not build_ok:
        return report.finish("broke_build" if baseline_ok else "inconclusive")
    if _has_test_target(repo) and not run("test", "npx ng test --watch=false --browsers=ChromeHeadless"):
        return report.finish("tests_failed")
    return report.finish("passed" if baseline_ok else "fixed_build")
