import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aui_analysis.api import app as api_app
from aui_analysis.sandbox.patch import make_patch
from aui_analysis.sandbox.upgrade import Hop, hop_command, run_upgrade, update_command


def write(path: Path, text: str) -> None:
    path.write_bytes(text.encode())  # bytes, so Windows does not turn LF into CRLF


def package_json(core_major: int, extra: dict | None = None) -> str:
    deps = {"@angular/core": f"~{core_major}.0.0", **(extra or {})}
    return json.dumps({"dependencies": deps, "devDependencies": {"@angular/cli": f"~{core_major}.0.0"}}, indent=2) + "\n"


def make_project(root: Path, core_major=13, tests=True, extra_deps=None) -> Path:
    targets = {"build": {}, **({"test": {}} if tests else {})}
    files = {
        "package.json": package_json(core_major, extra_deps),
        "angular.json": json.dumps({"projects": {"app": {"architect": targets}}}),
        "src/a.ts": "export const a = 1;\n",
    }
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        write((root / name), text)
    return root


class Script:
    """Shared by every fake container in one run: what to fail, and what happened."""

    def __init__(self, fail=()):
        self.fail = set(fail)  # {("update", 15), ("build", 13), ...}; build/test use the project's current major
        self.calls: list[tuple[str, bool]] = []  # (step, network was on)
        self.opened: list[Path] = []
        self.states: list[dict] = []  # files each container started with
        self.commands: list[str] = []


class FakeBox:
    def __init__(self, work: Path, script: Script):
        self.files = {p.relative_to(work).as_posix(): p.read_bytes().decode() for p in work.rglob("*") if p.is_file()}
        self.script = script
        self.network = True
        script.states.append(dict(self.files))

    def _core_major(self) -> int:
        return int(re.search(r"~(\d+)", json.loads(self.files["package.json"])["dependencies"]["@angular/core"]).group(1))

    def run(self, command, timeout):
        self.script.commands.append(command)
        if " update " in command:
            step, major = "update", int(re.search(r"@angular/core@(\d+)", command).group(1))
        elif command.startswith("npm"):
            step, major = "install", None
        elif "ng test" in command:
            step, major = "test", self._core_major()
        else:
            step, major = "build", self._core_major()
        self.script.calls.append((step, self.network))
        if (step, major) in self.script.fail:
            return 1, f"{step} failed"
        if step == "update":
            self.files["package.json"] = package_json(major)
            self.files[f"src/migrated-{major}.txt"] = "migrated\n"
        return 0, f"{step} ok"

    def disconnect_network(self):
        self.network = False

    def connect_network(self):
        self.network = True

    def export_to(self, dest: Path):
        for name, text in self.files.items():
            (dest / name).parent.mkdir(parents=True, exist_ok=True)
            write((dest / name), text)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass


def upgrade(project: Path, script: Script, start=13, target=15):
    def opener(work: Path, major: int):
        script.opened.append(major)
        return FakeBox(work, script)

    return run_upgrade(project, opener, current_major=start, target_major=target)


@pytest.fixture
def project(tmp_path):
    (tmp_path / "app").mkdir()
    return make_project(tmp_path / "app")


def test_upgrade_walks_every_hop_and_makes_a_patch(project):
    script = Script()
    report = upgrade(project, script, 13, 15)

    assert report.verdict == "upgraded" and report.reached_major == 15
    assert [(h.from_major, h.to_major) for h in report.hops] == [(13, 14), (14, 15)]
    assert all(s.status == "passed" for s in report.setup)
    assert report.hops[-1].step("test").status == "passed"
    assert "tests pass" in report.message
    assert report.patch_files == ["package.json", "src/migrated-14.txt", "src/migrated-15.txt"]
    assert '+    "@angular/core": "~15.0.0"' in report.patch


def test_network_is_on_only_while_packages_are_fetched(project):
    script = Script()
    upgrade(project, script, 13, 15)

    for step, network_on in script.calls:
        assert network_on == (step in ("install", "update")), step


def test_stops_at_first_failing_hop_but_keeps_a_patch_for_the_last_good_one(project):
    report = upgrade(project, Script(fail={("build", 15)}), 13, 16)

    assert report.verdict == "stopped" and report.reached_major == 14
    assert report.failed == {"from": 14, "to": 15, "step": "build"}
    assert report.hops[1].step("build").log_tail == "build failed"
    assert report.hops[2].step("update").status == "skipped"  # never reached
    assert "works up to Angular 14 and stops at 15" in report.message
    assert report.patch_files == ["package.json", "src/migrated-14.txt"]  # nothing from the failed hop


def test_ng_update_failing_stops_the_upgrade(project):
    report = upgrade(project, Script(fail={("update", 14)}), 13, 15)

    assert report.verdict == "stopped" and report.reached_major == 13
    assert report.failed["step"] == "update"
    assert report.patch is None
    assert "does not get past the first step" in report.message


def test_project_that_never_built_is_not_blamed_on_the_upgrade(project):
    script = Script(fail={("build", 13)})
    report = upgrade(project, script, 13, 15)

    assert report.verdict == "baseline_failed"
    assert not any("ng update" in c for c in script.commands)
    assert all(s.status == "skipped" for h in report.hops for s in h.steps)


def test_install_failure_stops_before_anything_else(project):
    report = upgrade(project, Script(fail={("install", None)}), 13, 15)
    assert report.verdict == "install_failed" and report.setup[1].status == "skipped"


def test_hops_that_need_a_different_node_get_a_fresh_container_that_reinstalls(project):
    script = Script()
    report = upgrade(project, script, 13, 17)  # 13, 14 -> Node 16 image; 15, 16 -> Node 18 image

    assert report.verdict == "upgraded"
    assert script.opened == [13, 15]  # two containers, not four
    assert [s.name for s in report.hops[2].steps] == ["install", "update", "build"]
    assert script.states[1]["package.json"] == package_json(15)  # the new one starts from the files so far
    assert sum(1 for c, _ in script.calls if c == "install") == 2


def test_failed_unit_tests_still_hand_back_the_upgrade(project):
    report = upgrade(project, Script(fail={("test", 15)}), 13, 15)

    assert report.verdict == "tests_failed" and report.reached_major == 15
    assert report.patch is not None


def test_tests_that_already_failed_before_are_not_blamed_on_the_upgrade(project):
    script = Script(fail={("test", 13), ("test", 15)})  # the starting version and the final one
    report = upgrade(project, script, 13, 15)

    assert report.tests_passed_before is False
    assert report.setup[2].status == "failed"  # the baseline test run
    assert report.verdict == "tests_already_failing" and report.reached_major == 15
    assert "did not cause that" in report.message
    assert report.patch is not None


def test_tests_that_passed_before_and_fail_now_are_the_upgrades_fault(project):
    report = upgrade(project, Script(fail={("test", 15)}), 13, 15)

    assert report.tests_passed_before is True
    assert report.verdict == "tests_failed"
    assert "upgrade broke them" in report.message


def test_baseline_tests_run_on_the_starting_version_with_the_network_off(project):
    script = Script()
    upgrade(project, script, 13, 14)

    steps = [step for step, _ in script.calls]
    assert steps == ["install", "build", "test", "update", "build", "test"]  # baseline build and test come first
    assert all(not network for step, network in script.calls if step == "test")


def test_no_baseline_test_run_when_project_has_no_test_target(tmp_path):
    (tmp_path / "app3").mkdir()
    project = make_project(tmp_path / "app3", tests=False)
    report = upgrade(project, Script(), 13, 14)

    assert report.tests_passed_before is None
    assert report.setup[2].status == "skipped"


def test_tests_are_skipped_when_project_has_no_test_target(tmp_path):
    (tmp_path / "app2").mkdir()
    project = make_project(tmp_path / "app2", tests=False)
    script = Script()
    report = upgrade(project, script, 13, 14)

    assert report.verdict == "upgraded"
    assert report.hops[-1].step("test").status == "skipped"
    assert not any(c == "test" for c, _ in script.calls)


def test_original_project_is_never_modified(project):
    before = (project / "package.json").read_text()
    upgrade(project, Script(), 13, 14)
    assert (project / "package.json").read_text() == before


def test_each_hop_first_moves_to_the_latest_release_of_its_current_major(tmp_path):
    work = make_project(tmp_path)
    command = hop_command(work, Hop(13, 14, []))
    refresh, update = command.split(" && ")
    assert refresh.startswith("npm install @angular/cli@13 ") and "--ignore-scripts" in refresh
    assert update.startswith("npx --no-install ng update") and "@angular/core@14" in update


def test_update_command_moves_angular_packages_together(tmp_path):
    work = make_project(tmp_path, extra_deps={"@angular/material": "^13.0.0", "@angular/cdk": "^13.0.0", "rxjs": "~7.4.0"})
    command = update_command(work, 14)
    assert "@angular/core@14 @angular/cli@14 @angular/material@14 @angular/cdk@14" in command
    assert "rxjs" not in command
    assert command.startswith("npx --no-install ng update")


# --- patch ---------------------------------------------------------------

def test_patch_covers_changed_new_and_deleted_files_and_skips_the_rest(tmp_path):
    before, after = tmp_path / "before", tmp_path / "after"
    for root in (before, after):
        (root / "src").mkdir(parents=True)
        (root / "node_modules").mkdir()
    write((before / "src/a.ts"), "one\ntwo\n")
    write((after / "src/a.ts"), "one\n2\n")
    write((before / "src/gone.ts"), "x\n")
    write((after / "src/new.ts"), "y\n")
    write((before / "package-lock.json"), "old\n")
    write((after / "package-lock.json"), "new\n")
    write((after / "node_modules/x.js"), "z\n")
    (after / "logo.png").write_bytes(b"\x89PNG\xff\xfe")
    write((before / "same.ts"), "same\n")
    write((after / "same.ts"), "same\n")

    patch, files = make_patch(before, after)

    assert files == ["src/a.ts", "src/gone.ts", "src/new.ts"]
    assert "--- a/src/a.ts\n+++ b/src/a.ts" in patch
    assert "-two\n+2\n" in patch
    assert "+++ /dev/null" in patch and "--- /dev/null\n+++ b/src/new.ts" in patch


# --- endpoints -----------------------------------------------------------

client = TestClient(api_app)


def test_upgrade_rejects_non_github_url():
    r = client.post("/upgrade", json={"repo_url": "file:///etc", "target_major": 17})
    assert r.status_code == 422


def test_unknown_upgrade_job_is_404():
    assert client.get("/upgrade/does-not-exist").status_code == 404
