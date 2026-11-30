"""Load the curated, version-tagged docs corpus from corpus/*.md.

Each file is one chunk: a small front-matter block (title, rule_id, since,
source) followed by a short plain-text summary of the official guidance.
Kept as Markdown in the repo so every chunk is reviewable in a PR.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

CORPUS_DIR = Path(__file__).parent / "corpus"


@dataclass(frozen=True)
class Chunk:
    id: str
    title: str
    rule_id: str   # detection rule this chunk explains, or "general"
    since: int     # version the guidance applies from (Angular or RxJS major)
    source: str    # official doc URL - shown to the user as the citation
    text: str


def _parse(path: Path) -> Chunk:
    raw = path.read_text(encoding="utf-8")
    _, header, body = raw.split("---", 2)
    meta = {}
    for line in header.strip().splitlines():
        key, value = line.split(":", 1)
        meta[key.strip()] = value.strip()
    return Chunk(
        id=path.stem,
        title=meta["title"],
        rule_id=meta["rule_id"],
        since=int(meta["since"]),
        source=meta["source"],
        text=body.strip(),
    )


def load_corpus(corpus_dir: Path = CORPUS_DIR) -> list[Chunk]:
    return [_parse(p) for p in sorted(corpus_dir.glob("*.md"))]
