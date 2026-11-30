from pathlib import Path

import pytest

from aui_analysis.analyzers import analyze_repo
from aui_analysis.analyzers.versions import parse_version

FIX = Path(__file__).parent / "fixtures" / "ng13_app"


def test_parse_version():
    assert parse_version("~13.3.0") == (13, 3, 0)
    assert parse_version("^4.6") == (4, 6, 0)
    assert parse_version(None) is None


def test_report_end_to_end():
    r = analyze_repo(FIX, 14)
    assert r["current_major"] == 13
    assert r["in_mvp_scope"] is True
    ids = [f["rule_id"] for f in r["findings"]]
    assert "rx-to-promise" in ids
    assert "rx-deep-imports" in ids
    # the commented-out entryComponents must not count; the real one does, once
    assert ids.count("ng-entrycomponents") == 1
    blockers = {d["package"] for d in r["dependency_issues"] if d["severity"] == "blocker"}
    assert "protractor" in blockers
    assert 0 < r["risk"]["score"] <= 100


def test_target_must_be_higher():
    with pytest.raises(ValueError):
        analyze_repo(FIX, 13)


def test_ast_ignores_strings_and_comments_and_finds_real_usage():
    from aui_analysis.analyzers.deprecations import _run_ast_helper, scan_deprecations

    if _run_ast_helper(FIX) is None:
        pytest.skip("node/typescript helper not installed")
    found = {(f.file, f.line, f.rule_id) for f in scan_deprecations(FIX, 13, 18)}
    # string literal on guard.ts line 3 mentions .toPromise() -> must not match
    assert not any(f == "src/app/guard.ts" and r == "rx-to-promise" for f, _, r in found)
    assert ("src/app/guard.ts", 4, "ng-guard-classes") in found
    assert ("src/app/guard.ts", 5, "ng-modulewithproviders-generic") in found
    assert ("src/app/guard.ts", 6, "rx-subscribe-multi-arg") in found
