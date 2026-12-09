"""Run the real upgrade, one Angular major at a time, and report where it breaks.

For a project on Angular 13 going to 16, in a throwaway sandbox:

    install -> build as-is (baseline)
    13 -> 14:  ng update, build
    14 -> 15:  ng update, build
    15 -> 16:  ng update, build, unit tests

It stops at the first hop that fails and keeps that step's real output. After
every good hop the project files are copied out, so a failure still leaves a
patch for the last Angular version that worked.

Network, same idea as verify.py: packages are fetched during install and
ng update, and the network is cut before the project's own code is built or
tested. Install scripts never run (see runners.SANDBOX_ENV).

Old Angular only runs on old Node, so hops are grouped by the sandbox image
they need. When the image changes, a fresh container takes over from the
exported files and reinstalls node_modules.
"""
from __future__ import annotations

import json
import shutil
import tempfile
import time
from dataclasses import asdict, dataclass, field
from itertools import groupby
from pathlib import Path
from typing import Callable, ContextManager

from .patch import make_patch
from .runners import COPY_IGNORE, sandbox_image
from .verify import Step, has_test_target, install_command

TIMEOUTS = {"install": 900, "baseline": 600, "baseline_test": 600, "update": 900, "build": 600, "test": 600}

# Packages whose major version moves together with Angular's own.
ANGULAR_PACKAGES = ("@angular/core", "@angular/cli", "@angular/material", "@angular/cdk")

BUILD = "npx ng build"
TEST = "npx ng test --watch=false --browsers=ChromeHeadless"
# A fresh container has no node_modules, and ng update has already
# resolved peer-dependency conflicts with --force, so do the same here.
REINSTALL = "npm install --ignore-scripts --no-audit --no-fund --force"


@dataclass
class Hop:
    from_major: int
    to_major: int
    steps: list[Step]

    def step(self, name: str) -> Step:
        return next(s for s in self.steps if s.name == name)


@dataclass
class UpgradeReport:
    start_major: int
    target_major: int
    reached_major: int
    hops: list[Hop]
    setup: list[Step] = field(default_factory=lambda: [Step("install"), Step("baseline"), Step("baseline_test")])
    failed: dict | None = None  # {"from", "to", "step"} of the hop that stopped the upgrade
    tests_passed_before: bool | None = None  # None: the project has no test target
    verdict: str | None = None
    message: str | None = None
    patch: str | None = None
    patch_files: list[str] = field(default_factory=list)

    def finish(self, verdict: str) -> "UpgradeReport":
        self.verdict = verdict
        self.message = self._message(verdict)
        every_step = self.setup + [s for hop in self.hops for s in hop.steps]
        for step in every_step:
            if step.status == "pending":
                step.status = "skipped"
        return self

    def to_dict(self) -> dict:
        return asdict(self)

    def _message(self, verdict: str) -> str:
        start, target, reached = self.start_major, self.target_major, self.reached_major
        if verdict == "upgraded":
            tested = self.hops[-1].step("test").status == "passed"
            return (f"Angular {start} to {target} works: the project builds on {target}"
                    f"{' and its unit tests pass' if tested else ''}.")
        if verdict == "stopped":
            hop = self.failed
            where = f"works up to Angular {reached}" if reached > start else "does not get past the first step"
            return f"The upgrade {where} and stops at {hop['to']}: the {_STEP_LABELS[hop['step']]} step failed."
        if verdict == "tests_failed":
            return (f"Upgraded to Angular {target} and it builds, but unit tests now fail. "
                    f"They passed on Angular {start}, so the upgrade broke them.")
        if verdict == "tests_already_failing":
            return (f"Upgraded to Angular {target} and it builds. Unit tests fail, but they also failed "
                    f"on Angular {start} before the upgrade, so the upgrade did not cause that.")
        if verdict == "baseline_failed":
            return (f"The project does not build on Angular {start} even before upgrading, "
                    "so the upgrade could not be judged.")
        return "Dependencies could not be installed in the sandbox."


_STEP_LABELS = {"install": "install", "update": "ng update", "build": "build", "test": "unit test"}


class _Stop(Exception):
    def __init__(self, verdict: str, hop: Hop | None = None, step: str | None = None):
        self.verdict, self.hop, self.step = verdict, hop, step


def _plan_hops(current: int, target: int) -> list[Hop]:
    hops = [Hop(major, major + 1, [Step("update"), Step("build")]) for major in range(current, target)]
    hops[-1].steps.append(Step("test"))
    for earlier, hop in zip(hops, hops[1:]):
        if sandbox_image(hop.from_major) != sandbox_image(earlier.from_major):
            hop.steps.insert(0, Step("install"))  # a fresh container starts without node_modules
    return hops


def update_command(work: Path, to_major: int) -> str:
    package = json.loads((work / "package.json").read_text(encoding="utf-8"))
    declared = {**package.get("dependencies", {}), **package.get("devDependencies", {})}
    names = [name for name in ANGULAR_PACKAGES if name in declared]
    # --no-install: use the project's own CLI, never download a different one
    return "npx --no-install ng update " + " ".join(f"{n}@{to_major}" for n in names) + " --force --allow-dirty"


def hop_command(work: Path, hop: Hop) -> str:
    """Move to the newest release of the current major, then ng update.

    Angular's own advice before any upgrade. It also matters here: early
    patch releases (13.0.x) pick the *latest* CLI of all for the temporary
    copy that runs ng update, which needs a newer Node than the sandbox has.
    Later patches of the same major pick the target version instead.
    """
    refresh = f"npm install @angular/cli@{hop.from_major} --ignore-scripts --no-audit --no-fund --force"
    return f"{refresh} && {update_command(work, hop.to_major)}"


def run_upgrade(
    repo: Path,
    open_sandbox: Callable[[Path, int], ContextManager],
    *,
    current_major: int,
    target_major: int,
    on_progress: Callable[[UpgradeReport], None] = lambda r: None,
) -> UpgradeReport:
    report = UpgradeReport(current_major, target_major, current_major, _plan_hops(current_major, target_major))

    with tempfile.TemporaryDirectory(prefix="aui-upgrade-") as tmp:
        work = Path(tmp) / "work"  # the project as of the last hop that worked
        shutil.copytree(repo, work, ignore=COPY_IGNORE)

        def run(box, step: Step, command: str, verdict: str | None, hop: Hop | None = None) -> bool:
            """Run one step. A failure stops the upgrade with `verdict`, unless it is None."""
            step.status = "running"
            on_progress(report)
            started = time.monotonic()
            code, output = box.run(command, TIMEOUTS[step.name])
            step.seconds = round(time.monotonic() - started, 1)
            step.status = "passed" if code == 0 else "failed"
            step.log_tail = output
            on_progress(report)
            if code != 0 and verdict:
                raise _Stop(verdict, hop, step.name)
            return code == 0

        def save_progress(box) -> None:
            fresh = Path(tmp) / "export"
            shutil.rmtree(fresh, ignore_errors=True)
            box.export_to(fresh)
            shutil.rmtree(work)
            fresh.rename(work)

        def run_group(group: list[Hop], first: bool) -> None:
            with open_sandbox(work, group[0].from_major) as box:
                if first:
                    run(box, report.setup[0], install_command(work), "install_failed")
                else:
                    run(box, group[0].steps[0], REINSTALL, "install_failed")
                box.disconnect_network()
                if first:
                    run(box, report.setup[1], BUILD, "baseline_failed")
                    if has_test_target(work):
                        # so a failing suite later can be told apart from one that was already broken
                        report.tests_passed_before = run(box, report.setup[2], TEST, None)
                for hop in group:
                    box.connect_network()
                    run(box, hop.step("update"), hop_command(work, hop), "stopped", hop)
                    box.disconnect_network()
                    run(box, hop.step("build"), BUILD, "stopped", hop)
                    save_progress(box)
                    report.reached_major = hop.to_major
                    if hop is report.hops[-1] and has_test_target(work):
                        if not run(box, hop.step("test"), TEST, None):
                            outcome = "tests_already_failing" if report.tests_passed_before is False else "tests_failed"
                            raise _Stop(outcome, hop, "test")

        verdict = "upgraded"
        try:
            for index, (_, group) in enumerate(groupby(report.hops, key=lambda h: sandbox_image(h.from_major))):
                run_group(list(group), first=index == 0)
        except _Stop as stop:
            verdict = stop.verdict
            if stop.hop:
                report.failed = {"from": stop.hop.from_major, "to": stop.hop.to_major, "step": stop.step}

        if report.reached_major > current_major:
            report.patch, report.patch_files = make_patch(repo, work)
        return report.finish(verdict)
