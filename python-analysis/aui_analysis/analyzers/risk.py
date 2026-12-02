"""Transparent, deterministic risk scoring (0-100, higher = riskier)."""
from __future__ import annotations

from .dependencies import DepIssue
from .deprecations import Finding

W_BREAKING = 4
W_DEPRECATED = 1
W_BLOCKER = 15
W_WARNING = 4
W_JUMP = 10  # per major version beyond the first


def score(findings: list[Finding], deps: list[DepIssue], current: int, target: int) -> dict:
    breaking = sum(1 for f in findings if f.severity == "breaking")
    deprecated = sum(1 for f in findings if f.severity == "deprecated")
    # "recommended" findings are optional modernization and add no risk.
    blockers = sum(1 for d in deps if d.severity == "blocker")
    warnings = sum(1 for d in deps if d.severity == "warning")
    jumps = max(0, target - current - 1)

    raw = (breaking * W_BREAKING + deprecated * W_DEPRECATED + blockers * W_BLOCKER
           + warnings * W_WARNING + jumps * W_JUMP)
    value = min(100, raw)
    level = "low" if value < 25 else "medium" if value < 55 else "high"
    return {
        "score": value,
        "level": level,
        "breakdown": {
            "breaking_findings": breaking, "deprecated_findings": deprecated,
            "dependency_blockers": blockers, "dependency_warnings": warnings,
            "major_version_jumps": jumps,
        },
        "weights": {"breaking": W_BREAKING, "deprecated": W_DEPRECATED,
                    "blocker": W_BLOCKER, "warning": W_WARNING, "jump": W_JUMP},
    }
