"""Turn raw findings + dependency issues into an ordered migration roadmap.

Ordering logic (deterministic, no LLM):
1. Dependency blockers first - nothing else can proceed until these clear
   (e.g. you can't bump Angular if TypeScript is too old).
2. Breaking changes next, earliest-introduced-version first - these will
   actually fail a build if left alone.
3. Deprecated-but-working usages last - safe to defer, but still tracked
   so nothing gets forgotten.

Findings/issues are grouped by rule/package so one step covers every
occurrence of the same issue, rather than one step per line.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict

from .dependencies import DepIssue
from .deprecations import Finding

EFFORT_THRESHOLDS = (3, 10)  # <=3 occurrences: small, <=10: medium, else: large


def _effort(count: int) -> str:
    small, medium = EFFORT_THRESHOLDS
    if count <= small:
        return "small"
    if count <= medium:
        return "medium"
    return "large"


@dataclass
class RoadmapStep:
    order: int
    kind: str  # "dependency" | "breaking" | "deprecated" | "recommended"
    id: str
    title: str
    file_count: int
    occurrence_count: int
    effort: str
    codemod: str | None
    source: str | None

    def to_dict(self) -> dict:
        return asdict(self)


def build_roadmap(findings: list[Finding], deps: list[DepIssue]) -> list[RoadmapStep]:
    steps: list[RoadmapStep] = []

    blockers = sorted((d for d in deps if d.severity == "blocker"), key=lambda d: d.package)
    for d in blockers:
        steps.append(RoadmapStep(
            order=0, kind="dependency", id=f"dep-{d.package}",
            title=f"Resolve blocker: {d.package}", file_count=1, occurrence_count=1,
            effort="small", codemod=None, source=None,
        ))

    def _group(kind: str, items: list[Finding]) -> list[RoadmapStep]:
        by_rule: dict[str, list[Finding]] = {}
        for f in items:
            by_rule.setdefault(f.rule_id, []).append(f)
        grouped = sorted(
            by_rule.values(),
            key=lambda fs: (fs[0].introduced_in, fs[0].title),
        )
        out = []
        for fs in grouped:
            files = {f.file for f in fs}
            out.append(RoadmapStep(
                order=0, kind=kind, id=fs[0].rule_id, title=fs[0].title,
                file_count=len(files), occurrence_count=len(fs),
                effort=_effort(len(fs)), codemod=fs[0].codemod, source=fs[0].source,
            ))
        return out

    steps.extend(_group("breaking", [f for f in findings if f.severity == "breaking"]))
    steps.extend(_group("deprecated", [f for f in findings if f.severity == "deprecated"]))
    steps.extend(_group("recommended", [f for f in findings if f.severity == "recommended"]))

    for i, step in enumerate(steps):
        step.order = i + 1
    return steps
