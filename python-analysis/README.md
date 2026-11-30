# python-analysis

All Angular-specific analysis work. Owns:
- Sandboxed clone/extract of customer repos (ephemeral Docker container per run)
- `analyzers/` — TypeScript Compiler API + Angular compiler AST parsing, dependency
  graph construction, RxJS/NgRx pattern detection, deprecated-API + breaking-change
  rule matching (all deterministic — never delegated to the LLM)
- `rag/` — embeddings + retrieval over official Angular/TS/RxJS docs (shared,
  version-indexed) and the customer's own repo code (per-customer, namespaced in
  pgvector); grounds every risk explanation and roadmap step with a source citation
- `diffs/` — codemod-first code transformation for mechanical patterns; LLM-assisted
  rewrites (RAG-grounded) only for context-dependent patterns codemods can't cover;
  every proposed diff is syntax-validated before it's shown for review
- `sandbox/` — isolated clone/build/test execution; nothing persists beyond the
  structured findings/diffs written back to Postgres

## Not yet initialized
Scaffold only. Phase 1 (blueprint §20) starts with `analyzers/` — AST parsing and
deprecated-API detection against a seeded Angular 13/14 test corpus — before any
LLM/RAG work.
