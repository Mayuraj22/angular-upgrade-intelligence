"""Mechanical, regex-based auto-fixes for a small subset of findings.

Honesty over coverage: only rules where a line-level regex substitution is
genuinely safe get an auto-generated diff here. Everything else (the
structural-directive control-flow migration, HttpClientModule removal, etc.)
needs either Angular's own schematic (ng generate ...) or human judgement,
so it's reported as "manual" with its doc link instead of a fabricated diff.
Nothing here is ever written back to the repo - this only builds a preview.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, asdict
from pathlib import Path

from .deprecations import Finding
from .template_codemods import find_template_fix

_TESTBED_GET = re.compile(r"TestBed\.get\(")
_MODULE_WITH_PROVIDERS = re.compile(r"ModuleWithProviders(?!\s*<)")

# A "simple chain" is identifiers joined by dots, where each link may carry a
# single-level call - e.g. this.http.get('/x') or data$ or svc.load(id).
# Deliberately excludes nested parens (foo(bar(x))): those are rare in
# practice for a toPromise() receiver and not worth the risk of mis-parsing
# a line-level regex. A chain that doesn't fit this shape stays manual rather
# than guessing.
_TOKEN = r"[\w$]+(?:\([^()]*\))?"
_CHAIN = rf"{_TOKEN}(?:\.{_TOKEN})*"
_TO_PROMISE = re.compile(rf"({_CHAIN})\.toPromise\(\s*\)")

# The shadow-piercing /deep/ and >>> combinators were removed; the fix is to
# drop them and keep a plain descendant combinator (a single space) in their
# place - this is a straight removal, not a behavior change, so it's safe.
_DEEP_COMBINATOR = re.compile(r"\s*(?:/deep/|>>>)\s*")


def _fix_testbed_get(line: str) -> str | None:
    if not _TESTBED_GET.search(line):
        return None
    return _TESTBED_GET.sub("TestBed.inject(", line)


def _fix_module_with_providers(line: str) -> str | None:
    if not _MODULE_WITH_PROVIDERS.search(line):
        return None
    return _MODULE_WITH_PROVIDERS.sub("ModuleWithProviders<any>", line)


def _fix_to_promise(line: str) -> str | None:
    m = _TO_PROMISE.search(line)
    if not m:
        return None
    return _TO_PROMISE.sub(r"firstValueFrom(\1)", line, count=1)


def _fix_deep_combinator(line: str) -> str | None:
    if not _DEEP_COMBINATOR.search(line):
        return None
    return _DEEP_COMBINATOR.sub(" ", line)


# rule_id -> line transform. Only rules listed here are offered as automatic;
# every other rule_id is reported manual.
_FIXERS = {
    "ng-testbed-get": _fix_testbed_get,
    "ng-modulewithproviders-generic": _fix_module_with_providers,
    "rx-to-promise": _fix_to_promise,
    "ng-deep-combinator": _fix_deep_combinator,
}

# Extra steps the diff alone doesn't capture, shown alongside an auto-fix.
# Minimum Angular major the *rewritten* code needs. A fix listed here can only
# be built after the upgrade; unlisted fixes use APIs every supported Angular
# version already has (TestBed.inject, ModuleWithProviders<T>, ...).
MIN_ANGULAR_FOR_FIX = {
    "ng-structural-directives": 17,  # @if / @for / @switch
}

_EXTRA_NOTE = {
    "rx-to-promise": "Also add `firstValueFrom` to your rxjs import.",
}


@dataclass
class DiffSuggestion:
    rule_id: str
    file: str
    line: int
    auto_fixable: bool
    before: str
    after: str | None
    note: str | None
    source: str

    def to_dict(self) -> dict:
        return asdict(self)


def _build_structural_directive_diff(repo: Path, f: Finding) -> DiffSuggestion:
    fix = find_template_fix(repo, f.file, f.line)
    if fix is None:
        return DiffSuggestion(
            rule_id=f.rule_id, file=f.file, line=f.line, auto_fixable=False,
            before=f.snippet, after=None,
            note="Could not parse the surrounding template; review manually.",
            source=f.source,
        )
    if fix.after is None:
        return DiffSuggestion(
            rule_id=f.rule_id, file=f.file, line=f.line, auto_fixable=False,
            before=fix.before, after=None,
            note="This form (*ngSwitch, an `as`/`else` binding, or combined "
                 "directives) needs human judgement; review manually.",
            source=f.source,
        )
    return DiffSuggestion(
        rule_id=f.rule_id, file=f.file, line=f.line, auto_fixable=True,
        before=fix.before, after=fix.after,
        note=None, source=f.source,
    )


def build_diffs(repo: Path, findings: list[Finding]) -> list[DiffSuggestion]:
    repo = Path(repo)
    diffs: list[DiffSuggestion] = []
    file_cache: dict[str, list[str]] = {}

    for f in findings:
        if f.rule_id == "ng-structural-directives":
            diffs.append(_build_structural_directive_diff(repo, f))
            continue

        fixer = _FIXERS.get(f.rule_id)
        if fixer is None:
            diffs.append(DiffSuggestion(
                rule_id=f.rule_id, file=f.file, line=f.line, auto_fixable=False,
                before=f.snippet, after=None,
                note=f"No safe automatic fix; {f.codemod or 'review manually'}.",
                source=f.source,
            ))
            continue

        if f.file not in file_cache:
            try:
                file_cache[f.file] = (repo / f.file).read_text(
                    encoding="utf-8", errors="replace").splitlines()
            except OSError:
                file_cache[f.file] = []
        lines = file_cache[f.file]
        original = lines[f.line - 1] if 0 < f.line <= len(lines) else f.snippet
        fixed = fixer(original)

        diffs.append(DiffSuggestion(
            rule_id=f.rule_id, file=f.file, line=f.line,
            auto_fixable=fixed is not None,
            before=original,
            after=fixed,
            note=_EXTRA_NOTE.get(f.rule_id) if fixed is not None else
                 "Pattern did not match expected shape; review manually.",
            source=f.source,
        ))

    return diffs
