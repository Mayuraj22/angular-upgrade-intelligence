"""Retrieve the docs chunks that ground an explanation for one finding.

Ranking:
1. The chunk written for the finding's own rule always comes first - the
   detection rule already tells us exactly which guidance applies, so there is
   no reason to let similarity search second-guess it.
2. Remaining slots are filled by embedding similarity between the finding
   (title + code snippet) and every other chunk, so related guidance (e.g. the
   general "one major at a time" note) can be pulled in.

The embedding function is injected so tests can use a tiny deterministic
fake instead of downloading a model.
"""
from __future__ import annotations

from typing import Callable, Sequence

import numpy as np

from .corpus_loader import Chunk, load_corpus

EmbedFn = Callable[[Sequence[str]], np.ndarray]

EMBED_MODEL = "BAAI/bge-small-en-v1.5"


def fastembed_embedder() -> EmbedFn:
    """Local ONNX embedding model - no API key, no per-call cost."""
    from fastembed import TextEmbedding

    model = TextEmbedding(EMBED_MODEL)

    def embed(texts: Sequence[str]) -> np.ndarray:
        return np.array(list(model.embed(list(texts))))

    return embed


def _normalize(vectors: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return vectors / norms


class Retriever:
    def __init__(self, embed: EmbedFn, chunks: list[Chunk] | None = None):
        self._embed = embed
        self.chunks = chunks if chunks is not None else load_corpus()
        texts = [f"{c.title}\n{c.text}" for c in self.chunks]
        self._vectors = _normalize(embed(texts))

    def retrieve(self, rule_id: str, title: str, snippet: str, k: int = 3) -> list[Chunk]:
        query = _normalize(self._embed([f"{title}\n{snippet}"]))[0]
        scores = self._vectors @ query

        own = [i for i, c in enumerate(self.chunks) if c.rule_id == rule_id]
        others = sorted(
            (i for i in range(len(self.chunks)) if i not in own),
            key=lambda i: scores[i],
            reverse=True,
        )
        return [self.chunks[i] for i in (own + others)[:k]]
