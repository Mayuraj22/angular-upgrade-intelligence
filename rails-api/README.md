# rails-api

System of record and orchestrator. Owns:
- User/org accounts, billing
- GitHub OAuth App installation and encrypted token storage
- Job queue (Sidekiq) dispatching analysis work to `python-analysis`
- All persistent business data in Postgres (see blueprint §19 for schema)

Never touches customer source code directly — that's `python-analysis`'s job,
inside an isolated Docker sandbox per run.

## Planned structure
- `app/models/` — Organization, User, Repository, Analysis, Finding, Roadmap,
  RoadmapStep, Diff, BuildRun, Report
- `app/jobs/` — AnalysisDispatchJob, etc.
- `app/controllers/api/` — REST endpoints (see blueprint §19)

## Not yet initialized
This is a scaffold only — run `rails new .` (or equivalent) here when Phase 1 starts.
