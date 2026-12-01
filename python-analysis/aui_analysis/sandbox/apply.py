"""Apply approved codemod diffs to file contents, in memory.

A diff is only applied if the lines at its position still read exactly like
its `before` text - if the file doesn't match what the analyzer saw, the diff
is skipped rather than guessed at. Nothing here writes to disk; the caller
decides where the patched files go (always a sandbox copy, never the repo).
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ApplyResult:
    files: dict[str, str] = field(default_factory=dict)  # rel path -> patched text
    applied: list[dict] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)    # each with a "reason"


def _key(diff: dict) -> dict:
    return {"rule_id": diff["rule_id"], "file": diff["file"], "line": diff["line"]}


def apply_diffs(repo: Path, diffs: list[dict]) -> ApplyResult:
    result = ApplyResult()
    by_file: dict[str, list[dict]] = defaultdict(list)
    for d in diffs:
        by_file[d["file"]].append(d)

    for rel_path, file_diffs in by_file.items():
        path = (repo / rel_path).resolve()
        if not path.is_relative_to(repo.resolve()) or not path.is_file():
            result.skipped += [{**_key(d), "reason": "file not found"} for d in file_diffs]
            continue

        # read_bytes, not read_text: text mode would silently turn \r\n into \n
        raw = path.read_bytes().decode("utf-8", errors="replace")
        newline = "\r\n" if "\r\n" in raw else "\n"
        lines = raw.split(newline)
        changed = False
        last_start = None  # start line of the previous (lower) applied diff

        # Bottom-up, so applying one diff never shifts the line numbers of
        # the diffs still waiting above it.
        for d in sorted(file_diffs, key=lambda d: d["line"], reverse=True):
            before = d["before"].split("\n")
            start = d["line"] - 1
            end = start + len(before)
            if last_start is not None and end > last_start:
                result.skipped.append({**_key(d), "reason": "overlaps another change"})
                continue
            if lines[start:end] != before:
                result.skipped.append({**_key(d), "reason": "file changed since analysis"})
                continue
            lines[start:end] = d["after"].split("\n")
            last_start = start
            changed = True
            result.applied.append(_key(d))

        if changed:
            result.files[rel_path] = newline.join(lines)

    return result
