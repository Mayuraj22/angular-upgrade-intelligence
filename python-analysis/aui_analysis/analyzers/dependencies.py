"""Dependency compatibility checks against an Angular target version.

Rules are data (tables below). Extend by adding entries; no LLM involved.
Compatibility table values should be verified against the official Angular
version-compatibility doc before relying on them for customers.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from pathlib import Path

from .versions import parse_version

# Angular major -> TypeScript [min, max), rxjs min, node min (major, minor)
ANGULAR_REQS: dict[int, dict] = {
    13: {"ts": ((4, 4), (4, 7)), "rxjs": (6, 5), "node": (12, 20)},
    14: {"ts": ((4, 6), (4, 9)), "rxjs": (6, 5), "node": (14, 15)},
    15: {"ts": ((4, 8), (5, 0)), "rxjs": (6, 5), "node": (14, 20)},
    16: {"ts": ((4, 9), (5, 2)), "rxjs": (6, 7), "node": (16, 13)},
    17: {"ts": ((5, 2), (5, 5)), "rxjs": (7, 4), "node": (18, 13)},
    18: {"ts": ((5, 4), (5, 6)), "rxjs": (7, 4), "node": (18, 19)},
    19: {"ts": ((5, 5), (5, 9)), "rxjs": (7, 4), "node": (18, 19)},
    20: {"ts": ((5, 8), (6, 0)), "rxjs": (7, 4), "node": (20, 11)},
}

# Packages whose major version is tied to the Angular major.
NG_ALIGNED = [
    "@angular/material", "@angular/cdk", "@angular/forms", "@angular/router",
    "@angular/common", "@angular/compiler", "@angular/platform-browser",
    "@angular/platform-browser-dynamic", "@angular/animations",
    "@angular/cli", "@angular-devkit/build-angular", "@ngrx/store",
    "@ngrx/effects", "@ngrx/entity", "@ngrx/store-devtools", "@ngrx/router-store",
]

# Deprecated / unmaintained packages that complicate an upgrade.
KNOWN_RISKY = {
    "tslint": "TSLint is deprecated; migrate to ESLint (ng add @angular-eslint/schematics).",
    "protractor": "Protractor is removed; migrate to Cypress/Playwright.",
    "codelyzer": "Codelyzer is tied to TSLint and unmaintained.",
    "@angular/flex-layout": "Flex Layout is deprecated and unmaintained.",
    "node-sass": "node-sass is deprecated; use 'sass' (Dart Sass).",
    "rxjs-compat": "rxjs-compat is a migration shim; remove before upgrading.",
}
BLOCKERS = {"protractor", "rxjs-compat"}


@dataclass
class DepIssue:
    package: str
    severity: str  # "blocker" | "warning" | "info"
    message: str
    current: str | None = None
    required: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def check_dependencies(repo: Path, current_major: int, target_major: int) -> list[DepIssue]:
    pkg = json.loads((repo / "package.json").read_text(encoding="utf-8"))
    deps = {**pkg.get("devDependencies", {}), **pkg.get("dependencies", {})}
    issues: list[DepIssue] = []

    req = ANGULAR_REQS.get(target_major)
    if req is None:
        issues.append(DepIssue("@angular/core", "warning",
                               f"No compatibility data for Angular {target_major}."))
        return issues

    ts = parse_version(deps.get("typescript"))
    lo, hi = req["ts"]
    if ts is None:
        issues.append(DepIssue("typescript", "warning", "TypeScript version not found."))
    elif not (lo <= ts[:2] < hi):
        issues.append(DepIssue(
            "typescript", "blocker",
            f"Angular {target_major} requires TypeScript >={lo[0]}.{lo[1]} <{hi[0]}.{hi[1]}.",
            current=deps.get("typescript"), required=f">={lo[0]}.{lo[1]} <{hi[0]}.{hi[1]}"))

    rx = parse_version(deps.get("rxjs"))
    if rx is None:
        issues.append(DepIssue("rxjs", "warning", "RxJS version not found."))
    elif rx[:2] < req["rxjs"]:
        issues.append(DepIssue(
            "rxjs", "blocker",
            f"Angular {target_major} requires RxJS >={req['rxjs'][0]}.{req['rxjs'][1]}.",
            current=deps.get("rxjs"), required=f">={req['rxjs'][0]}.{req['rxjs'][1]}"))

    for name in NG_ALIGNED:
        spec = deps.get(name)
        v = parse_version(spec)
        if v and name.startswith("@angular/") and v[0] != current_major:
            issues.append(DepIssue(
                name, "warning",
                f"{name} major ({v[0]}) differs from Angular {current_major}; align during upgrade.",
                current=spec))

    for name, msg in KNOWN_RISKY.items():
        if name in deps:
            issues.append(DepIssue(name, "blocker" if name in BLOCKERS else "warning",
                                   msg, current=deps[name]))

    node_min = req["node"]
    issues.append(DepIssue(
        "node", "info",
        f"Angular {target_major} requires Node >={node_min[0]}.{node_min[1]}; verify CI/runtime.",
        required=f">={node_min[0]}.{node_min[1]}"))
    return issues
