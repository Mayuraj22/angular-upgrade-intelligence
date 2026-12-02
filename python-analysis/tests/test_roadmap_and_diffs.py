from pathlib import Path

from aui_analysis.analyzers import analyze_repo
from aui_analysis.analyzers.codemods import build_diffs
from aui_analysis.analyzers.deprecations import Finding, scan_deprecations
from aui_analysis.analyzers.roadmap import build_roadmap

FIX = Path(__file__).parent / "fixtures" / "ng13_app"


def test_roadmap_orders_blockers_first():
    r = analyze_repo(FIX, 18)
    kinds = [s["kind"] for s in r["roadmap"]]
    # every "dependency" step must precede every "breaking"/"deprecated" step
    first_non_dep = next((i for i, k in enumerate(kinds) if k != "dependency"), len(kinds))
    assert all(k == "dependency" for k in kinds[:first_non_dep])
    assert kinds[first_non_dep:].count("dependency") == 0


def test_roadmap_groups_by_rule_not_by_line():
    r = analyze_repo(FIX, 18)
    ids = [s["id"] for s in r["roadmap"] if s["kind"] != "dependency"]
    assert len(ids) == len(set(ids))  # no duplicate rule groups


def test_testbed_get_diff_is_auto_fixable(tmp_path):
    (tmp_path / "x.spec.ts").write_text("const svc = TestBed.get(MyService);\n")
    findings = [
        Finding("ng-testbed-get", "t", "deprecated", "x.spec.ts", 1,
                "const svc = TestBed.get(MyService);", 9, "ng update @angular/core", "src"),
    ]
    diffs = build_diffs(tmp_path, findings)
    testbed = diffs[0]
    assert testbed.auto_fixable is True
    assert "TestBed.inject(" in testbed.after
    assert "TestBed.get(" not in testbed.after


def test_simple_structural_directive_diff_is_auto_fixable(tmp_path):
    # the simple, unambiguous *ngIf form now gets a real structural rewrite
    # (see test_template_codemods.py for the parsing logic itself).
    (tmp_path / "x.html").write_text('<div *ngIf="x">y</div>\n')
    findings = [
        Finding("ng-structural-directives", "t", "deprecated", "x.html", 1,
                '<div *ngIf="x">y</div>', 17, "ng generate @angular/core:control-flow", "src"),
    ]
    diffs = build_diffs(tmp_path, findings)
    assert diffs[0].auto_fixable is True
    assert "@if (x)" in diffs[0].after


def test_structural_directive_with_else_stays_manual_not_fabricated(tmp_path):
    # an "; else" binding needs a second named template to exist elsewhere in
    # the file - genuinely ambiguous for a line-scoped fix, so it stays manual.
    (tmp_path / "x.html").write_text('<div *ngIf="x; else other">y</div>\n')
    findings = [
        Finding("ng-structural-directives", "t", "deprecated", "x.html", 1,
                '<div *ngIf="x; else other">y</div>', 17,
                "ng generate @angular/core:control-flow", "src"),
    ]
    diffs = build_diffs(tmp_path, findings)
    assert diffs[0].auto_fixable is False and diffs[0].after is None


def test_to_promise_fixer_handles_simple_chain():
    from aui_analysis.analyzers.codemods import _fix_to_promise
    assert _fix_to_promise("return data$.toPromise();") == "return firstValueFrom(data$);"


def test_to_promise_fixer_handles_single_level_call_chain():
    # this.http.get('/x').toPromise() is the single most common real-world
    # shape - each link in the chain may carry one simple (non-nested) call.
    from aui_analysis.analyzers.codemods import _fix_to_promise
    assert (_fix_to_promise("this.http.get('/x').toPromise();")
            == "firstValueFrom(this.http.get('/x'));")


def test_to_promise_fixer_declines_nested_call_expression():
    # a nested call like foo(bar(x)).toPromise() needs real paren-balancing
    # to extract safely - the regex deliberately declines rather than
    # mis-parsing and silently producing broken code.
    from aui_analysis.analyzers.codemods import _fix_to_promise
    assert _fix_to_promise("foo(bar(x)).toPromise();") is None


def test_to_promise_in_fixture_is_now_auto_fixable():
    # the fixture's usage, this.http.get('/x').toPromise(), is exactly the
    # single-level call-chain shape the fixer handles.
    findings = scan_deprecations(FIX, 13, 18)
    diffs = build_diffs(FIX, findings)
    rx = next(d for d in diffs if d.rule_id == "rx-to-promise")
    assert rx.auto_fixable is True
    assert "firstValueFrom(this.http.get('/x'))" in rx.after
    assert ".toPromise(" not in rx.after


def test_deep_combinator_diff_is_auto_fixable(tmp_path):
    (tmp_path / "x.css").write_text(":host /deep/ .foo { color: red; }\n")
    findings = [
        Finding("ng-deep-combinator", "t", "breaking", "x.css", 1,
                ":host /deep/ .foo { color: red; }", 15, None, "src"),
    ]
    diffs = build_diffs(tmp_path, findings)
    assert diffs[0].auto_fixable is True
    assert "/deep/" not in diffs[0].after
    assert diffs[0].after == ":host .foo { color: red; }"


# --- firstValueFrom import + version gating -----------------------------

from aui_analysis.analyzers.codemods import (  # noqa: E402
    IMPORT_RULE, missing_requirement, with_required_imports,
)


def _to_promise_finding(file, line, snippet):
    return Finding("rx-to-promise", "t", "deprecated", file, line, snippet, 14, None, "src")


def test_to_promise_fix_adds_firstvaluefrom_to_existing_rxjs_import(tmp_path):
    (tmp_path / "a.ts").write_text(
        "import { Observable, of } from 'rxjs';\n"
        "const a = x$.toPromise();\n"
        "const b = y$.toPromise();\n")
    diffs = build_diffs(tmp_path, [
        _to_promise_finding("a.ts", 2, "x$.toPromise()"),
        _to_promise_finding("a.ts", 3, "y$.toPromise()"),
    ])
    imports = [d for d in diffs if d.rule_id == IMPORT_RULE]
    assert len(imports) == 1  # one per file, however many fixes it has
    assert imports[0].line == 1
    assert imports[0].after == "import { Observable, of, firstValueFrom } from 'rxjs';"
    assert imports[0].required_by == "rx-to-promise"


def test_to_promise_fix_adds_new_import_when_file_has_no_rxjs_import(tmp_path):
    (tmp_path / "a.ts").write_text("export class S {\n  load() { return this.http.get('/x').toPromise(); }\n}\n")
    diffs = build_diffs(tmp_path, [_to_promise_finding("a.ts", 2, "toPromise()")])
    imp = next(d for d in diffs if d.rule_id == IMPORT_RULE)
    assert imp.line == 1
    assert imp.after == "import { firstValueFrom } from 'rxjs';\nexport class S {"


def test_no_import_diff_when_firstvaluefrom_already_imported(tmp_path):
    (tmp_path / "a.ts").write_text("import { firstValueFrom } from 'rxjs';\nconst a = x$.toPromise();\n")
    diffs = build_diffs(tmp_path, [_to_promise_finding("a.ts", 2, "x$.toPromise()")])
    assert not any(d.rule_id == IMPORT_RULE for d in diffs)


def test_approving_a_to_promise_fix_pulls_in_its_import():
    fix = {"rule_id": "rx-to-promise", "file": "a.ts", "line": 2, "auto_fixable": True}
    imp = {"rule_id": IMPORT_RULE, "file": "a.ts", "line": 1, "auto_fixable": True,
           "required_by": "rx-to-promise"}
    other = {**imp, "file": "b.ts"}
    chosen = with_required_imports([fix, imp, other], {("rx-to-promise", "a.ts", 2)})
    assert chosen == [fix, imp]
    assert with_required_imports([fix, imp], set()) == []


def test_fixes_are_gated_on_the_project_versions_they_need():
    assert missing_requirement("rx-to-promise", 13, 6) == \
        "needs RxJS 7+ (project is on 6); verify after upgrading"
    assert missing_requirement("rx-to-promise", 13, 7) is None
    assert missing_requirement("ng-structural-directives", 16, 7).startswith("needs Angular 17+")
    assert missing_requirement("ng-testbed-get", 13, 6) is None


def test_class_guards_are_a_recommendation_not_upgrade_risk():
    from aui_analysis.analyzers.risk import score
    guard = Finding("ng-guard-classes", "t", "recommended", "g.ts", 1, "s", 15, None, "src")
    assert score([guard], [], 14, 15)["score"] == 0
    assert build_roadmap([guard], [])[0].kind == "recommended"
