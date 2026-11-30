"""Detect Angular / TypeScript / RxJS versions from package.json."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, asdict
from pathlib import Path

_VER = re.compile(r"(\d+)\.(\d+)\.(\d+)")


def parse_version(spec: str | None) -> tuple[int, int, int] | None:
    """Extract the first semver triple from a range like '^13.3.0' or '~4.6'."""
    if not spec:
        return None
    m = _VER.search(spec)
    if m:
        return tuple(int(x) for x in m.groups())  # type: ignore[return-value]
    m = re.search(r"(\d+)(?:\.(\d+))?", spec)
    if m:
        return int(m.group(1)), int(m.group(2) or 0), 0
    return None


@dataclass
class DetectedVersions:
    angular: str | None
    typescript: str | None
    rxjs: str | None
    zone_js: str | None
    angular_cli: str | None
    is_standard_cli_app: bool
    is_nx: bool
    notes: list[str]

    def to_dict(self) -> dict:
        return asdict(self)


def _all_deps(pkg: dict) -> dict[str, str]:
    deps: dict[str, str] = {}
    deps.update(pkg.get("devDependencies", {}))
    deps.update(pkg.get("dependencies", {}))
    return deps


def detect_versions(repo: Path) -> DetectedVersions:
    pkg_path = repo / "package.json"
    if not pkg_path.exists():
        raise FileNotFoundError(f"No package.json in {repo}")
    pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
    deps = _all_deps(pkg)
    notes: list[str] = []

    is_nx = (repo / "nx.json").exists() or "nx" in deps or "@nrwl/workspace" in deps
    has_angular_json = (repo / "angular.json").exists()
    if is_nx:
        notes.append("Nx workspace detected: out of MVP scope.")
    if "angular" in deps:
        notes.append("AngularJS (1.x) detected: out of MVP scope.")
    if not has_angular_json and not is_nx:
        notes.append("angular.json not found: not a standard Angular CLI app.")

    return DetectedVersions(
        angular=deps.get("@angular/core"),
        typescript=deps.get("typescript"),
        rxjs=deps.get("rxjs"),
        zone_js=deps.get("zone.js"),
        angular_cli=deps.get("@angular/cli"),
        is_standard_cli_app=has_angular_json and not is_nx and "angular" not in deps,
        is_nx=is_nx,
        notes=notes,
    )
