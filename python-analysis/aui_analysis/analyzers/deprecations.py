"""Deterministic deprecated-API / breaking-change detection.

First pass: comment-stripped lexical matching on .ts/.html files. Deterministic
but not AST-aware; replace matchers with TypeScript Compiler API checks (Node
helper) as rules mature. Each rule carries its doc source so findings are grounded.
Rule data should be verified against official docs/changelogs before customer use.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass, asdict
from pathlib import Path

NG = "https://angular.dev/reference/migrations"
RX = "https://rxjs.dev"


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    pattern: str          # regex
    file_type: str        # "ts" or "html"
    introduced_in: int    # Angular major where it breaks / is deprecated
    severity: str         # "breaking" | "deprecated" | "recommended" (no upgrade risk)
    codemod: str | None   # known automated migration, if any
    source: str


RULES: list[Rule] = [
    Rule("ng-entrycomponents", "entryComponents is no longer needed (Ivy)",
         r"\bentryComponents\s*:", "ts", 14, "deprecated", None, NG),
    Rule("ng-modulewithproviders-generic", "ModuleWithProviders requires a type argument",
         r"\bModuleWithProviders\b(?!\s*<)", "ts", 14, "breaking",
         "ng update @angular/core", NG),
    Rule("ng-testbed-get", "TestBed.get is deprecated (use TestBed.inject)",
         r"\bTestBed\.get\(", "ts", 9, "deprecated", "ng update @angular/core", NG),
    Rule("ng-http-module", "HttpClientModule deprecated in favor of provideHttpClient",
         r"\bHttpClientModule\b", "ts", 18, "deprecated", None,
         "https://angular.dev/guide/http"),
    # Angular 15.2 deprecated class guards, then 16 reverted that: they still
    # work, so this is a modernization suggestion, not an upgrade risk.
    Rule("ng-guard-classes", "Class-based router guards: functional guards are the recommended style",
         r"\bimplements\s+[^{]*\bCan(?:Activate|Load|Deactivate|ActivateChild)\b",
         "ts", 15, "recommended", "ng generate @angular/core:router-guards",
         "https://angular.dev/guide/routing"),
    Rule("ng-deep-combinator", "/deep/ and >>> shadow-piercing combinators removed",
         r"(?:/deep/|>>>)", "ts", 15, "breaking", None, NG),
    Rule("ng-protractor-import", "Protractor E2E is removed",
         r"from\s+['\"]protractor['\"]", "ts", 15, "breaking", None,
         "https://angular.dev/tools/cli/end-to-end"),
    Rule("ng-structural-directives", "*ngIf/*ngFor/*ngSwitch: control-flow migration available",
         r"\*ng(?:If|For|Switch)\b", "html", 17, "deprecated",
         "ng generate @angular/core:control-flow",
         "https://angular.dev/reference/migrations/control-flow"),
    Rule("rx-to-promise", "Observable.toPromise() deprecated (use firstValueFrom/lastValueFrom)",
         r"\.toPromise\(\s*\)", "ts", 14, "deprecated", None, f"{RX}/deprecations/to-promise"),
    Rule("rx-deep-imports", "rxjs-compat / deep 'rxjs/add|operator|Rx' imports removed in RxJS 7",
         r"from\s+['\"]rxjs/(?:Rx|operator/|add/)|import\s+['\"]rxjs/(?:Rx|operator/|add/)",
         "ts", 14, "breaking", None, f"{RX}/6-to-7-change-summary"),
    Rule("rx-subscribe-multi-arg", "subscribe(next, error, complete) signature deprecated",
         r"\.subscribe\([^()]*,[^()]*,[^()]*\)", "ts", 14, "deprecated", None,
         f"{RX}/deprecations/subscribe-arguments"),
]

_BLOCK = re.compile(r"/\*.*?\*/", re.S)
_LINE = re.compile(r"(?<![:'\"])//[^\n]*")
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)


def _blank(m: re.Match) -> str:
    return "\n" * m.group().count("\n")


def _strip_comments(text: str, kind: str) -> str:
    """Remove comments but keep line numbering intact."""
    if kind == "html":
        return _HTML_COMMENT.sub(_blank, text)
    return _LINE.sub("", _BLOCK.sub(_blank, text))


@dataclass
class Finding:
    rule_id: str
    title: str
    severity: str
    file: str
    line: int
    snippet: str
    introduced_in: int
    codemod: str | None
    source: str

    def to_dict(self) -> dict:
        return asdict(self)


AST_RULES = {
    "ng-entrycomponents", "ng-modulewithproviders-generic", "ng-testbed-get",
    "ng-http-module", "ng-guard-classes", "ng-protractor-import",
    "rx-to-promise", "rx-deep-imports", "rx-subscribe-multi-arg",
}
_HELPER = Path(__file__).parent / "ts_helper"


def _run_ast_helper(repo: Path) -> list[dict] | None:
    """Run the TS Compiler API helper. Returns None if unavailable (fallback to regex)."""
    node = shutil.which("node")
    if not node or not (_HELPER / "node_modules" / "typescript").exists():
        return None
    try:
        proc = subprocess.run([node, str(_HELPER / "scan.mjs"), str(repo)],
                              capture_output=True, text=True, timeout=300, check=True)
        return json.loads(proc.stdout)
    except (subprocess.SubprocessError, json.JSONDecodeError, OSError):
        return None


_SKIP = {"node_modules", "dist", ".angular", ".git", "coverage"}


def _iter_files(repo: Path, ext: str):
    for p in sorted(repo.rglob(f"*.{ext}")):
        if _SKIP.intersection(p.parts) or p.name.endswith(".d.ts"):
            continue
        yield p


def scan_deprecations(repo: Path, current_major: int, target_major: int) -> list[Finding]:
    """Report rules that apply when going current -> target.

    A rule applies if it takes effect at or before the target and the repo still
    uses the pattern (patterns present today are what must be migrated).
    """
    findings: list[Finding] = []
    by_id = {r.id: r for r in RULES}
    ast_hits = _run_ast_helper(repo)
    use_ast = ast_hits is not None

    if use_ast:
        for h in ast_hits:
            rule = by_id.get(h["rule_id"])
            if rule and rule.introduced_in <= target_major:
                findings.append(Finding(
                    rule.id, rule.title, rule.severity, h["file"], h["line"],
                    h["snippet"], rule.introduced_in, rule.codemod, rule.source))

    for rule in RULES:
        if rule.introduced_in > target_major:
            continue
        if use_ast and rule.id in AST_RULES:
            continue  # handled by the AST helper
        rx = re.compile(rule.pattern)
        for path in _iter_files(repo, rule.file_type):
            raw = path.read_text(encoding="utf-8", errors="replace")
            clean = _strip_comments(raw, rule.file_type)
            lines = raw.splitlines()
            for m in rx.finditer(clean):
                line_no = clean.count("\n", 0, m.start()) + 1
                snippet = lines[line_no - 1].strip()[:200] if line_no <= len(lines) else ""
                findings.append(Finding(
                    rule.id, rule.title, rule.severity,
                    path.relative_to(repo).as_posix(), line_no, snippet,
                    rule.introduced_in, rule.codemod, rule.source))
    findings.sort(key=lambda f: (f.file, f.line, f.rule_id))
    return findings
