"""LLM explanation of one deterministic finding, grounded in retrieved docs.

The finding itself always comes from the analyzers - the model is only asked
to explain why it matters for this specific code and what the change involves.
Grounding is enforced, not hoped for: the model must cite the chunk ids it
used, and an answer that cites nothing (or cites ids we never gave it) is
returned as ungrounded instead of being shown as fact.

Privacy: only the single matched source line is sent, never the file path or
surrounding file contents.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from .corpus_loader import Chunk
from .llm import GenerateJson
from .retrieve import Retriever

SYSTEM_PROMPT = (
    "You explain Angular upgrade findings to developers. A static analyzer has "
    "already detected the issue; do not question whether it exists. Using only "
    "the documentation excerpts provided, explain in 2-4 sentences why this "
    "specific code is a risk for the target upgrade, then give a one or two "
    "sentence migration hint for this code. If the excerpts do not support a "
    "point, leave it out rather than relying on outside knowledge. List the ids "
    "of the excerpts you relied on in citations."
)

OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "explanation": {"type": "string"},
        "migration_hint": {"type": "string"},
        "citations": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["explanation", "migration_hint", "citations"],
    "additionalProperties": False,
}


@dataclass
class Explanation:
    grounded: bool
    explanation: str = ""
    migration_hint: str = ""
    citations: list[dict] = field(default_factory=list)  # {id, title, source}

    def to_dict(self) -> dict:
        return {
            "grounded": self.grounded,
            "explanation": self.explanation,
            "migration_hint": self.migration_hint,
            "citations": self.citations,
        }


def _build_prompt(finding: dict, target_major: int, chunks: list[Chunk]) -> str:
    excerpts = "\n\n".join(
        f'<excerpt id="{c.id}" title="{c.title}">\n{c.text}\n</excerpt>' for c in chunks
    )
    return (
        f"Target: Angular {target_major}\n"
        f"Finding: {finding['title']} (rule {finding['rule_id']}, "
        f"{finding['severity']}, applies from v{finding['introduced_in']})\n"
        f"Code: {finding['snippet']}\n\n"
        f"Documentation excerpts:\n{excerpts}"
    )


def _check_grounding(data: dict, chunks: list[Chunk]) -> Explanation:
    by_id = {c.id: c for c in chunks}
    cited = [by_id[cid] for cid in dict.fromkeys(data.get("citations", [])) if cid in by_id]
    if not cited or not data.get("explanation", "").strip():
        return Explanation(grounded=False)
    return Explanation(
        grounded=True,
        explanation=data["explanation"].strip(),
        migration_hint=data.get("migration_hint", "").strip(),
        citations=[{"id": c.id, "title": c.title, "source": c.source} for c in cited],
    )


class Explainer:
    def __init__(self, retriever: Retriever, generate: GenerateJson):
        self._retriever = retriever
        self._generate = generate

    def explain(self, finding: dict, target_major: int) -> Explanation:
        chunks = self._retriever.retrieve(finding["rule_id"], finding["title"], finding["snippet"])
        text = self._generate(SYSTEM_PROMPT, _build_prompt(finding, target_major, chunks), OUTPUT_SCHEMA)
        if not text:
            return Explanation(grounded=False)
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return Explanation(grounded=False)
        return _check_grounding(data, chunks)
