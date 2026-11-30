# Angular Upgrade Intelligence (AUI)

AI-assisted Angular version-upgrade SaaS: connects to a repo, builds a risk-scored
readiness report, generates a repo-specific migration roadmap, proposes reviewable
AI-assisted diffs, and verifies every change by running the project's own build/test
suite. See the full product blueprint doc for vision, competitor research, architecture,
feature catalog, and phased roadmap.

## Repo layout

- `rails-api/` — system of record and orchestrator: auth, billing, GitHub OAuth,
  job queue, Postgres models. Never touches customer source code directly.
- `python-analysis/` — all Angular-specific analysis: AST parsing, dependency graph,
  RxJS pattern detection, RAG retrieval, LLM-assisted diffs, sandboxed git/build/test
  execution. The only service that touches a cloned customer repo.
- `angular-frontend/` — repo connect, readiness report, roadmap, diff review,
  progress tracking UI.
- `infra/` — Docker/sandbox container definitions, CI config.

## Current phase

**Phase 0 — Validate** (see blueprint §20): no code commitments yet beyond this
scaffold. Before building further, talk to 5+ Angular agencies/teams about this
exact pain and confirm at least 3 would pay for it.

## Chosen MVP scope

Angular 13/14 → current LTS, standard Angular CLI apps (not Nx, not AngularJS).
See blueprint §6 and §18 for the full must-have / should-have / later breakdown.
