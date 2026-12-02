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

# The toPromise fix needs `firstValueFrom` imported; that import is its own
# small diff, which is always verified together with the fixes that need it.
IMPORT_RULE = "rx-firstvaluefrom-import"

# Minimum library version the *rewritten* code needs. A fix listed here can
# only be built once the project is on that version; unlisted fixes use APIs
# every supported version already has (TestBed.inject, ModuleWithProviders<T>).
FIX_REQUIRES = {
    "ng-structural-directives": ("Angular", 17),  # @if / @for / @switch
    "rx-to-promise": ("RxJS", 7),                 # firstValueFrom
    IMPORT_RULE: ("RxJS", 7),
}


def missing_requirement(rule_id: str, angular_major: int, rxjs_major: int | None) -> str | None:
    """Why this fix can't be built on the project's current versions, or None."""
    lib, needs = FIX_REQUIRES.get(rule_id, ("", 0))
    have = angular_major if lib == "Angular" else rxjs_major
    if have is None or have >= needs:
        return None
    return f"needs {lib} {needs}+ (project is on {have}); verify after upgrading"


def with_required_imports(diffs: list[dict], approved: set[tuple]) -> list[dict]:
    """Approved auto-fixable diffs, plus the import each one depends on.

    A toPromise fix without its import never compiles, so the import is never
    something the reviewer has to remember to accept separately.
    """
    chosen = [d for d in diffs
              if d["auto_fixable"] and (d["rule_id"], d["file"], d["line"]) in approved]
    needed = {(d["rule_id"], d["file"]) for d in chosen}
    return chosen + [
        d for d in diffs
        if d["auto_fixable"] and d.get("required_by")
        and (d["required_by"], d["file"]) in needed and d not in chosen
    ]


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
    required_by: str | None = None  # rule whose fixes need this diff applied too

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
            note=None if fixed is not None else
                 "Pattern did not match expected shape; review manually.",
            source=f.source,
        ))

    diffs.extend(_first_value_from_imports(repo, diffs, file_cache))
    return diffs


_RXJS_IMPORT = re.compile(r"""^(\s*import\s*\{)([^}]*)(\}\s*from\s*['"]rxjs['"])""")
_HAS_FIRST_VALUE_FROM = re.compile(r"\bfirstValueFrom\b")


def _first_value_from_imports(repo: Path, diffs: list[DiffSuggestion],
                              file_cache: dict[str, list[str]]) -> list[DiffSuggestion]:
    """One import diff per file whose toPromise() calls were rewritten.

    Prefers adding to an existing single-line `import { ... } from 'rxjs'`;
    otherwise adds a new import line at the top of the file.
    """
    out = []
    files = sorted({d.file for d in diffs if d.rule_id == "rx-to-promise" and d.auto_fixable})
    for file in files:
        lines = file_cache.get(file) or []
        if not lines or any(_HAS_FIRST_VALUE_FROM.search(l) and "import" in l for l in lines):
            continue
        line_no, before = 1, lines[0]
        after = "import { firstValueFrom } from 'rxjs';\n" + before
        for i, text in enumerate(lines):
            m = _RXJS_IMPORT.match(text)
            if m:
                names = m.group(2).strip().rstrip(",").strip()
                merged = f"{names}, firstValueFrom" if names else "firstValueFrom"
                line_no, before = i + 1, text
                after = text[:m.start()] + f"{m.group(1)} {merged} {m.group(3)}" + text[m.end():]
                break
        out.append(DiffSuggestion(
            rule_id=IMPORT_RULE, file=file, line=line_no, auto_fixable=True,
            before=before, after=after,
            note="Adds the firstValueFrom import used by the toPromise() fixes in this file. "
                 "It is included automatically whenever you accept one of them.",
            source="https://rxjs.dev/api/index/function/firstValueFrom",
            required_by="rx-to-promise",
        ))
    return out
