import json
import zlib
from types import SimpleNamespace

import numpy as np
import pytest
from google.genai import errors
from fastapi.testclient import TestClient

from aui_analysis import api
from aui_analysis.analyzers.deprecations import RULES
from aui_analysis.rag.corpus_loader import load_corpus
from aui_analysis.rag.explain import Explainer
from aui_analysis.rag.llm import GEMINI_MODELS, LLMError, claude_generator, gemini_generator, generator_from_env
from aui_analysis.rag.retrieve import Retriever

FINDING = {
    "rule_id": "rx-to-promise",
    "title": "Observable.toPromise() deprecated (use firstValueFrom/lastValueFrom)",
    "severity": "deprecated",
    "file": "src/app/secret-internal-path/data.service.ts",
    "line": 12,
    "snippet": "return this.http.get('/api/items').toPromise();",
    "introduced_in": 14,
}


def fake_embed(texts):
    """Deterministic bag-of-words embedding - no model download in tests."""
    vectors = np.zeros((len(texts), 64))
    for row, text in enumerate(texts):
        for word in text.lower().split():
            vectors[row, zlib.crc32(word.encode()) % 64] += 1
    return vectors


class FakeLLM:
    """Stands in for a provider; records the last prompt it was sent."""

    def __init__(self, reply):
        self.reply = reply if reply is None or isinstance(reply, str) else json.dumps(reply)
        self.last_prompt = None

    def __call__(self, system, prompt, schema):
        self.last_prompt = prompt
        return self.reply


def make_explainer(reply):
    llm = FakeLLM(reply)
    return Explainer(Retriever(fake_embed), llm), llm


def test_every_detection_rule_has_a_corpus_chunk():
    covered = {c.rule_id for c in load_corpus()}
    missing = {r.id for r in RULES} - covered
    assert not missing, f"rules with no grounding docs: {missing}"


def test_retriever_puts_the_rules_own_chunk_first():
    chunks = Retriever(fake_embed).retrieve(FINDING["rule_id"], FINDING["title"], FINDING["snippet"], k=3)
    assert chunks[0].rule_id == "rx-to-promise"
    assert len(chunks) == 3
    assert len({c.id for c in chunks}) == 3


def test_grounded_explanation_maps_citations_to_sources():
    explainer, _ = make_explainer({
        "explanation": "lastValueFrom rejects on empty streams.",
        "migration_hint": "Use lastValueFrom(this.http.get(...)).",
        "citations": ["rx-to-promise"],
    })
    result = explainer.explain(FINDING, 18)
    assert result.grounded
    assert result.citations == [{
        "id": "rx-to-promise",
        "title": "toPromise replaced by firstValueFrom and lastValueFrom",
        "source": "https://rxjs.dev/deprecations/to-promise",
    }]


def test_only_the_snippet_is_sent_not_the_file_path():
    explainer, llm = make_explainer({"explanation": "x", "migration_hint": "", "citations": ["rx-to-promise"]})
    explainer.explain(FINDING, 18)
    prompt = llm.last_prompt
    assert FINDING["snippet"] in prompt
    assert "secret-internal-path" not in prompt


def test_answer_citing_unknown_chunks_is_ungrounded():
    explainer, _ = make_explainer({"explanation": "Trust me.", "migration_hint": "", "citations": ["made-up-doc"]})
    assert not explainer.explain(FINDING, 18).grounded


def test_answer_with_no_citations_is_ungrounded():
    explainer, _ = make_explainer({"explanation": "Trust me.", "migration_hint": "", "citations": []})
    assert not explainer.explain(FINDING, 18).grounded


def test_declined_answer_is_ungrounded():
    explainer, _ = make_explainer(None)  # provider returned nothing (refusal / safety block)
    assert not explainer.explain(FINDING, 18).grounded


def test_claude_refusal_returns_none():
    response = SimpleNamespace(stop_reason="refusal", content=[])
    fake_client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: response)))
    assert claude_generator(fake_client)("sys", "prompt", {}) is None


class FakeGemini:
    """Raises a 504 for the first `failures` calls, then answers."""

    def __init__(self, failures):
        self.failures = failures
        self.models_tried = []
        self.models = SimpleNamespace(generate_content=self._generate)

    def _generate(self, model, contents, config):
        self.models_tried.append(model)
        if len(self.models_tried) <= self.failures:
            raise errors.ServerError(504, {"error": {"code": 504, "message": "Deadline expired", "status": "DEADLINE_EXCEEDED"}})
        return SimpleNamespace(text='{"ok": true}')


def test_gemini_falls_back_to_next_model_when_overloaded():
    fake = FakeGemini(failures=1)
    assert gemini_generator(fake)("sys", "prompt", {}) == '{"ok": true}'
    assert fake.models_tried == list(GEMINI_MODELS[:2])


def test_gemini_gives_clear_error_when_every_model_is_busy():
    fake = FakeGemini(failures=len(GEMINI_MODELS))
    with pytest.raises(LLMError) as exc:
        gemini_generator(fake)("sys", "prompt", {})
    assert exc.value.status_code == 504


def test_provider_is_picked_from_environment(monkeypatch):
    for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "GEMINI_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    assert generator_from_env() is None
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    assert generator_from_env().__qualname__.startswith("gemini_generator")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    assert generator_from_env().__qualname__.startswith("claude_generator")


def test_malformed_json_is_ungrounded():
    explainer, _ = make_explainer("not json")
    assert not explainer.explain(FINDING, 18).grounded


client = TestClient(api.app)
REQUEST = {"finding": {k: FINDING[k] for k in ("rule_id", "title", "severity", "snippet", "introduced_in")},
           "target_major": 18}


def test_explain_endpoint_without_credentials_returns_503(monkeypatch):
    for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "GEMINI_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(api, "_explainer", None)
    monkeypatch.setattr(api, "_explain_cache", {})
    r = client.post("/explain", json=REQUEST)
    assert r.status_code == 503


def test_explain_endpoint_returns_and_caches_result(monkeypatch):
    explainer, llm = make_explainer({"explanation": "Because.", "migration_hint": "", "citations": ["rx-to-promise"]})
    monkeypatch.setattr(api, "_explainer", explainer)
    monkeypatch.setattr(api, "_explain_cache", {})

    first = client.post("/explain", json=REQUEST)
    assert first.status_code == 200
    assert first.json()["grounded"] is True

    llm.last_prompt = None
    second = client.post("/explain", json=REQUEST)
    assert second.json() == first.json()
    assert llm.last_prompt is None  # served from cache, no second LLM call
