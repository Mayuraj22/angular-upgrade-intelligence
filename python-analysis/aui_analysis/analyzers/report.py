from __future__ import annotations

from pathlib import Path

from .codemods import build_diffs
from .dependencies import check_dependencies
from .deprecations import scan_deprecations
from .risk import score
from .roadmap import build_roadmap
from .versions import detect_versions, parse_version


def analyze_repo(repo: Path | str, target_major: int) -> dict:
    repo = Path(repo)
    versions = detect_versions(repo)
    ng = parse_version(versions.angular)
    if ng is None:
        raise ValueError("Could not detect @angular/core version.")
    current = ng[0]
    if target_major <= current:
        raise ValueError(f"Target {target_major} must be greater than current {current}.")

    findings = scan_deprecations(repo, current, target_major)
    deps = check_dependencies(repo, current, target_major)
    roadmap = build_roadmap(findings, deps)
    diffs = build_diffs(repo, findings)
    return {
        "versions": versions.to_dict(),
        "current_major": current,
        "target_major": target_major,
        "in_mvp_scope": versions.is_standard_cli_app and current in (13, 14),
        "risk": score(findings, deps, current, target_major),
        "dependency_issues": [d.to_dict() for d in deps],
        "findings": [f.to_dict() for f in findings],
        "roadmap": [s.to_dict() for s in roadmap],
        "diffs": [d.to_dict() for d in diffs],
    }
