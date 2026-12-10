import json
from pathlib import Path

import pytest

from aui_analysis.sandbox.apply import apply_diffs
from aui_analysis.sandbox.runners import sandbox_image
from aui_analysis.sandbox.verify import verify_changes


def make_repo(tmp_path: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())
    return tmp_path


def diff(file, line, before, after, rule="ng-testbed-get"):
    return {"rule_id": rule, "file": file, "line": line, "before": before, "after": after}


# --- apply_diffs ---------------------------------------------------------

def test_apply_single_line(tmp_path):
    repo = make_repo(tmp_path, {"a.ts": "x\nconst s = TestBed.get(S);\ny\n"})
    result = apply_diffs(repo, [diff("a.ts", 2, "const s = TestBed.get(S);", "const s = TestBed.inject(S);")])
    assert result.files["a.ts"] == "x\nconst s = TestBed.inject(S);\ny\n"
    assert len(result.applied) == 1 and not result.skipped


def test_multi_line_diffs_applied_bottom_up_keep_line_numbers(tmp_path):
    repo = make_repo(tmp_path, {"t.html": "<div *ngIf=\"a\">\n  A\n</div>\nmid\n<p *ngIf=\"b\">B</p>\n"})
    result = apply_diffs(repo, [
        diff("t.html", 1, "<div *ngIf=\"a\">\n  A\n</div>", "@if (a) {\n<div>\n  A\n</div>\n}"),
        diff("t.html", 5, "<p *ngIf=\"b\">B</p>", "@if (b) {\n<p>B</p>\n}"),
    ])
    assert result.files["t.html"] == "@if (a) {\n<div>\n  A\n</div>\n}\nmid\n@if (b) {\n<p>B</p>\n}\n"
    assert len(result.applied) == 2


def test_preserves_windows_line_endings(tmp_path):
    repo = make_repo(tmp_path, {"a.ts": "x\r\nTestBed.get(S);\r\n"})
    result = apply_diffs(repo, [diff("a.ts", 2, "TestBed.get(S);", "TestBed.inject(S);")])
    assert result.files["a.ts"] == "x\r\nTestBed.inject(S);\r\n"


def test_skips_diff_when_file_no_longer_matches(tmp_path):
    repo = make_repo(tmp_path, {"a.ts": "something else\n"})
    result = apply_diffs(repo, [diff("a.ts", 1, "TestBed.get(S);", "TestBed.inject(S);")])
    assert not result.files
    assert result.skipped[0]["reason"] == "file changed since analysis"


def test_skips_overlapping_diffs(tmp_path):
    repo = make_repo(tmp_path, {"a.ts": "l1\nl2\nl3\n"})
    result = apply_diffs(repo, [diff("a.ts", 1, "l1\nl2", "X"), diff("a.ts", 2, "l2", "Y")])
    assert [s["reason"] for s in result.skipped] == ["overlaps another change"]


def test_refuses_paths_outside_repo(tmp_path):
    repo = make_repo(tmp_path / "repo", {"a.ts": "x\n"})
    (tmp_path / "secret.ts").write_text("x\n")
    result = apply_diffs(repo, [diff("../secret.ts", 1, "x", "y")])
    assert not result.files and result.skipped[0]["reason"] == "file not found"


# --- verify_changes ------------------------------------------------------

class FakeSandbox:
    """Answers each step with a scripted exit code and records what happened."""

    def __init__(self, codes: dict[str, int]):
        self.codes = codes
        self.commands: list[str] = []
        self.written: dict[str, str] = {}
        self.network = True
        self.opened = False

    def run(self, command, timeout):
        self.commands.append(command)
        if command.startswith("npm"):
            step = "install"
        elif "ng test" in command:
            step = "test"
        else:
            step = "build" if self.written else "baseline"
        return self.codes.get(step, 0), f"{step} output"

    def write_file(self, rel_path, text):
        assert not self.network, "repo code must not run with network access"
        self.written[rel_path] = text

    def disconnect_network(self):
        self.network = False

    def __enter__(self):
        self.opened = True
        return self

    def __exit__(self, *exc):
        pass

    def opener(self):
        return lambda: self


@pytest.fixture
def app(tmp_path):
    angular = {"projects": {"app": {"architect": {"build": {}, "test": {}}}}}
    return make_repo(tmp_path, {
        "angular.json": json.dumps(angular),
        "package-lock.json": "{}",
        "src/a.ts": "TestBed.get(S);\n",
    })


APPROVED = [diff("src/a.ts", 1, "TestBed.get(S);", "TestBed.inject(S);")]


@pytest.mark.parametrize("codes, verdict", [
    ({}, "passed"),
    ({"baseline": 1}, "fixed_build"),
    ({"build": 1}, "broke_build"),
    ({"baseline": 1, "build": 1}, "inconclusive"),
    ({"test": 1}, "tests_failed"),
    ({"install": 1}, "install_failed"),
])
def test_verdicts(app, codes, verdict):
    report = verify_changes(app, APPROVED, FakeSandbox(codes).opener(), current_major=16)
    assert report.verdict == verdict


def test_installs_without_scripts_then_cuts_network_before_building(app):
    box = FakeSandbox({})
    verify_changes(app, APPROVED, box.opener(), current_major=16)
    assert box.commands[0] == "npm ci --ignore-scripts --no-audit --no-fund"
    assert not box.network
    assert box.written == {"src/a.ts": "TestBed.inject(S);\n"}


def test_skips_tests_when_project_has_no_test_target(tmp_path):
    repo = make_repo(tmp_path, {
        "angular.json": json.dumps({"projects": {"app": {"architect": {"build": {}}}}}),
        "src/a.ts": "TestBed.get(S);\n",
    })
    box = FakeSandbox({})
    report = verify_changes(repo, APPROVED, box.opener(), current_major=16)
    assert report.verdict == "passed"
    assert report.step("test").status == "skipped"
    assert box.commands[0].startswith("npm install")  # no lockfile


def test_nothing_to_apply_never_starts_a_build(app):
    box = FakeSandbox({})
    report = verify_changes(app, [diff("src/a.ts", 1, "stale", "x")], box.opener(), current_major=16)
    assert report.verdict == "nothing_to_apply" and not box.commands


def test_fix_needing_newer_angular_is_skipped_not_built(tmp_path):
    repo = make_repo(tmp_path, {"angular.json": "{}", "a.html": '<p *ngIf="x">X</p>\n'})
    control_flow = diff("a.html", 1, '<p *ngIf="x">X</p>', "@if (x) {\n<p>X</p>\n}", rule="ng-structural-directives")
    box = FakeSandbox({})
    report = verify_changes(repo, [control_flow], box.opener(), current_major=13)
    assert report.verdict == "nothing_to_apply"
    assert not box.opened  # no container started for nothing
    assert report.skipped[0]["reason"].startswith("needs Angular 17+")


def test_docker_not_running_gives_a_plain_message(monkeypatch):
    import subprocess

    from aui_analysis.sandbox import runners

    monkeypatch.setattr(runners.shutil, "which", lambda name: "docker")
    stopped = subprocess.CompletedProcess([], 1, "", "failed to connect to the docker API at npipe:////./pipe/x")
    monkeypatch.setattr(runners.subprocess, "run", lambda *a, **k: stopped)

    with pytest.raises(runners.SandboxError, match="Docker isn't running on this server"):
        runners.DockerSandbox(Path("."), "aui-sandbox:node16")


def test_sandbox_image_matches_supported_node_version():
    assert sandbox_image(13) == "aui-sandbox:node16"
    assert sandbox_image(16) == "aui-sandbox:node18"
    assert sandbox_image(18) == "aui-sandbox:node20"
    assert sandbox_image(20) == "aui-sandbox:node22"


# --- jobs + endpoints ----------------------------------------------------

import time

from fastapi.testclient import TestClient

from aui_analysis.api import app as api_app
from aui_analysis.sandbox.jobs import VerifyJobs
from aui_analysis.sandbox.runners import SandboxError


def wait_for(jobs, job_id):
    for _ in range(100):
        job = jobs.get(job_id)
        if job["status"] in ("done", "error"):
            return job
        time.sleep(0.02)
    raise AssertionError("job never finished")


def test_job_reports_progress_then_result():
    jobs = VerifyJobs()

    def work(update):
        update({"verdict": None})
        return {"verdict": "passed"}

    job = wait_for(jobs, jobs.submit(work))
    assert job["status"] == "done" and job["report"] == {"verdict": "passed"}


def test_job_shows_sandbox_errors_but_hides_unexpected_ones():
    jobs = VerifyJobs()

    def no_docker(update):
        raise SandboxError("Docker is not available on this server.")

    def crash(update):
        raise RuntimeError("internal path /srv/secret leaked")

    assert wait_for(jobs, jobs.submit(no_docker))["error"] == "Docker is not available on this server."
    assert wait_for(jobs, jobs.submit(crash))["error"] == "Verification failed unexpectedly."


def blocked_job(release):
    def work(update):
        release.wait(timeout=5)
        return {"verdict": "passed"}
    return work


def test_asking_again_for_a_running_job_returns_the_same_job():
    import threading
    release = threading.Event()
    jobs = VerifyJobs()

    first = jobs.submit(blocked_job(release), key="repo|14")
    again = jobs.submit(blocked_job(release), key="repo|14")
    other = jobs.submit(blocked_job(release), key="repo|15")
    assert again == first and other != first

    release.set()
    wait_for(jobs, first)
    assert jobs.submit(lambda update: {}, key="repo|14") != first  # a finished job is not reused


def test_a_queued_job_knows_how_many_runs_are_ahead_of_it():
    import threading
    release = threading.Event()
    jobs = VerifyJobs()

    running = jobs.submit(blocked_job(release))
    waiting = jobs.submit(blocked_job(release))
    third = jobs.submit(blocked_job(release))
    assert jobs.get(waiting)["ahead"] == 1
    assert jobs.get(third)["ahead"] == 2
    assert "ahead" not in jobs.get(running)

    release.set()
    wait_for(jobs, third)


client = TestClient(api_app)


def test_verify_rejects_non_github_url():
    r = client.post("/verify", json={"repo_url": "file:///etc", "target_major": 18,
                                     "approved": [{"rule_id": "x", "file": "a.ts", "line": 1}]})
    assert r.status_code == 422


def test_verify_requires_at_least_one_approved_change():
    r = client.post("/verify", json={"repo_url": "https://github.com/a/b", "target_major": 18, "approved": []})
    assert r.status_code == 422


def test_unknown_verify_job_is_404():
    assert client.get("/verify/does-not-exist").status_code == 404
