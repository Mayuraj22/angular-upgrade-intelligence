# python-analysis

The analysis service. It's the only part of the system that ever touches a customer's code: it clones or extracts the repo into a temporary folder, analyzes it, and deletes it.

## Layout

```
aui_analysis/
  analyzers/     deterministic analysis (no LLM)
    versions.py        detect Angular / TypeScript / RxJS versions from package.json
    dependencies.py    compatibility tables per Angular major, risky/blocker packages
    deprecations.py    rule table + comment-stripped regex scan
    ts_helper/scan.mjs TypeScript Compiler API scan for the AST rules (regex fallback if Node is missing)
    risk.py            transparent 0-100 score with the weights returned alongside it
    roadmap.py         blockers -> breaking -> deprecated -> recommended, grouped per rule
    codemods.py        line-level fixes, version requirements, companion import diffs
    template_codemods.py  *ngIf/*ngFor -> @if/@for for unambiguous template forms
  rag/           "Why is this risky?" explanations
    corpus/*.md        one version-tagged doc chunk per rule, with its source URL
    retrieve.py        rule-anchored retrieval + fastembed cosine similarity
    explain.py         prompt, JSON schema, citation check (ungrounded answers are labelled)
    llm.py             Claude if ANTHROPIC_API_KEY is set, else Gemini free tier with model fallback
  sandbox/       build/test verification of approved diffs
    apply.py           apply diffs bottom-up; skip any whose lines changed since analysis
    runners.py         DockerSandbox (single-use, locked-down container); LocalSandbox for dev only
    verify.py          install -> baseline build -> build with changes -> tests -> verdict
    upgrade.py         real upgrade: ng update + build per Angular major, stops at the first failure
    patch.py           unified diff of what the upgrade changed (lockfiles left out)
    jobs.py            background jobs polled by the UI
  api.py         FastAPI app
  cli.py         aui-analyze <repo> --target 18
```

## API

| Endpoint | Does |
|---|---|
| `POST /analyze` | `{repo_url, target_major}`: shallow-clones a public GitHub repo and returns the full report |
| `POST /analyze-zip` | multipart `file` + `target_major`: same report from a ZIP upload (zip-slip safe) |
| `POST /explain` | `{finding, target_major}`: grounded explanation with citations (cached) |
| `POST /verify` | `{repo_url, target_major, approved: [{rule_id, file, line}]}`: starts a sandbox job, returns `job_id` |
| `GET /verify/{job_id}` | live step status, then the verdict |
| `POST /upgrade` | `{repo_url, target_major}`: starts a hop-by-hop upgrade job (up to 6 majors), returns `job_id` |
| `GET /upgrade/{job_id}` | live per-hop steps, then the verdict, the failing hop (if any), and the patch |
| `GET /health` | liveness |

`/verify` accepts only references to diffs, never code. The server re-clones the repo, re-runs the analysis, and builds only the diffs it generated itself.

### Upgrade verdicts
`upgraded`, `stopped` (works up to Angular N, fails at N+1; the report names the step and keeps its output), `tests_failed` (tests passed before the upgrade and fail now), `tests_already_failing` (builds on the target; the unit tests also failed before the upgrade, so the upgrade didn't cause it), `baseline_failed` (didn't build even before upgrading), `install_failed`.

### Verification verdicts
`passed`, `fixed_build` (didn't build before, does now), `broke_build`, `tests_failed`, `inconclusive` (didn't build even without the changes), `install_failed`, `nothing_to_apply`.

## Run

```bash
pip install -e ".[dev]"
(cd aui_analysis/analyzers/ts_helper && npm ci)
uvicorn aui_analysis.api:app --port 8000
```

| Env var | Effect |
|---|---|
| `GEMINI_API_KEY` | enables explanations via Gemini (free tier) |
| `ANTHROPIC_API_KEY` | enables explanations via Claude (takes priority) |
| `AUI_SANDBOX=local` | dev only: runs builds on the host without isolation. Never use it with code you don't trust |

The Verify button needs Docker and the sandbox image (see [`infra/`](../infra/)).

## Tests

```bash
pytest -q
AUI_SANDBOX_INTEGRATION=1 pytest tests/test_sandbox_integration.py   # real Docker build, a few minutes
```

Fixtures: `tests/fixtures/ng13_app` (an Angular 13 app full of upgrade problems) and `tests/fixtures/buildable_ng16_app` (a real Angular 16 app that fails to compile until the `ModuleWithProviders` codemod is applied, so the integration test expects `fixed_build`).
