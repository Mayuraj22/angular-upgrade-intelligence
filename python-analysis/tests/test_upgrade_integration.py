"""End-to-end: a real `ng update` from Angular 16 to 17, then a real build.

Slow (minutes) and needs either Docker with the aui-sandbox:node18 image, or
AUI_SANDBOX=local, so it only runs when AUI_SANDBOX_INTEGRATION=1.
CI runs it against the real Docker sandbox.
"""
import os
import shutil
from pathlib import Path

import pytest

from aui_analysis.sandbox.runners import COPY_IGNORE, open_sandbox
from aui_analysis.sandbox.upgrade import run_upgrade

FIXTURE = Path(__file__).parent / "fixtures" / "buildable_ng16_app"

pytestmark = pytest.mark.skipif(
    os.environ.get("AUI_SANDBOX_INTEGRATION") != "1",
    reason="set AUI_SANDBOX_INTEGRATION=1 to run the real upgrade",
)


def test_upgrades_a_real_angular_16_app_to_17(tmp_path):
    project = tmp_path / "app"
    shutil.copytree(FIXTURE, project, ignore=COPY_IGNORE)
    # the fixture is deliberately broken on 16; fix it so the baseline builds
    module = project / "src" / "shared.module.ts"
    module.write_bytes(module.read_bytes().replace(b"ModuleWithProviders {", b"ModuleWithProviders<SharedModule> {"))

    report = run_upgrade(project, open_sandbox, current_major=16, target_major=17)

    steps = report.setup + [s for hop in report.hops for s in hop.steps]
    failed = next((s for s in steps if s.status == "failed"), None)
    detail = f"{failed.name} step output:\n{failed.log_tail}" if failed else ""
    assert report.verdict == "upgraded", f"{report.message}\n{detail}"
    assert report.reached_major == 17
    assert "package.json" in report.patch_files
    assert '"@angular/core": "~17' in report.patch or '"@angular/core": "^17' in report.patch
