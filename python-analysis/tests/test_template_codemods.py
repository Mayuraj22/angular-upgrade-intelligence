from pathlib import Path

from aui_analysis.analyzers.codemods import build_diffs
from aui_analysis.analyzers.deprecations import Finding
from aui_analysis.analyzers.template_codemods import find_template_fix


def _finding(file: str, line: int, snippet: str) -> Finding:
    return Finding("ng-structural-directives", "t", "deprecated", file, line, snippet,
                    17, "ng generate @angular/core:control-flow", "src")


def test_simple_ngif_is_rewritten(tmp_path):
    (tmp_path / "x.html").write_text(
        '<div *ngIf="!submitted">\n  <p>Thanks!</p>\n</div>\n'
    )
    fix = find_template_fix(tmp_path, "x.html", 1)
    assert fix is not None
    assert fix.after == '@if (!submitted) {\n<div>\n  <p>Thanks!</p>\n</div>\n}'


def test_ngif_with_else_stays_manual(tmp_path):
    (tmp_path / "x.html").write_text(
        '<div *ngIf="loaded; else spinner">\n  <p>Ready</p>\n</div>\n'
    )
    fix = find_template_fix(tmp_path, "x.html", 1)
    assert fix is not None
    assert fix.after is None


def test_simple_ngfor_no_trackby_uses_index_fallback(tmp_path):
    (tmp_path / "x.html").write_text(
        '<li *ngFor="let item of items">{{ item.name }}</li>\n'
    )
    fix = find_template_fix(tmp_path, "x.html", 1)
    assert fix is not None
    assert "@for (item of items; track $index)" in fix.after
    assert "{{ item.name }}" in fix.after


def test_ngfor_with_trackby_converts_to_track_call(tmp_path):
    (tmp_path / "x.html").write_text(
        '<li *ngFor="let t of tutorials; let i = index; trackBy: trackByFn">{{ t.title }}</li>\n'
    )
    fix = find_template_fix(tmp_path, "x.html", 1)
    assert fix is not None
    assert "track trackByFn($index, t)" in fix.after
    assert "let i = $index" in fix.after


def test_ngswitch_is_not_handled_here(tmp_path):
    (tmp_path / "x.html").write_text('<div [ngSwitch]="x"></div>\n')
    fix = find_template_fix(tmp_path, "x.html", 1)
    assert fix is None  # no *ngIf/*ngFor on this element at all


def test_nested_elements_each_get_own_correct_span(tmp_path):
    (tmp_path / "x.html").write_text(
        '<div>\n'
        '  <span *ngIf="a">\n'
        '    <b>inner</b>\n'
        '  </span>\n'
        '  <span *ngIf="b">other</span>\n'
        '</div>\n'
    )
    fix_a = find_template_fix(tmp_path, "x.html", 2)
    fix_b = find_template_fix(tmp_path, "x.html", 5)
    assert fix_a is not None and "inner" in fix_a.after
    assert fix_b is not None and "other" in fix_b.after
    assert "inner" not in fix_b.after
    assert "other" not in fix_a.after


def test_build_diffs_integrates_structural_directive_fix(tmp_path):
    (tmp_path / "x.html").write_text('<div *ngIf="ok">hi</div>\n')
    findings = [_finding("x.html", 1, '<div *ngIf="ok">hi</div>')]
    diffs = build_diffs(tmp_path, findings)
    assert diffs[0].auto_fixable is True
    assert "@if (ok)" in diffs[0].after
