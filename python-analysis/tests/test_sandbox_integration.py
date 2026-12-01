"""End-to-end: real npm install + ng build on a small Angular 16 app.

Slow (minutes) and needs either Docker with the aui-sandbox:node18 image, or
AUI_SANDBOX=local, so it only runs when AUI_SANDBOX_INTEGRATION=1.
CI runs it against the real Docker sandbox.
"""
import os
from pathlib import Path

import pytest

from aui_analysis.analyzers import analyze_repo
from aui_analysis.sandbox.runners import open_sandbox
from aui_analysis.sandbox.verify import verify_changes

FIXTURE = Path(__file__).parent / "fixtures" / "buildable_ng16_app"

pytestmark = pytest.mark.skipif(
    os.environ.get("AUI_SANDBOX_INTEGRATION") != "1",
    reason="set AUI_SANDBOX_INTEGRATION=1 to run the real sandbox build",
)


def test_codemod_fixes_a_project_that_did_not_build():
    result = analyze_repo(FIXTURE, 17)
    diffs = [d for d in result["diffs"] if d["auto_fixable"]]
    assert [d["rule_id"] for d in diffs] == ["ng-modulewithproviders-generic"]

    report = verify_changes(
        FIXTURE, diffs,
        lambda: open_sandbox(FIXTURE, result["current_major"]),
        current_major=result["current_major"],
    )

    steps = {s.name: s for s in report.steps}
    assert steps["install"].status == "passed", steps["install"].log_tail
    assert steps["baseline"].status == "failed"  # untouched code doesn't compile
    assert steps["build"].status == "passed", steps["build"].log_tail
    assert report.verdict == "fixed_build"
