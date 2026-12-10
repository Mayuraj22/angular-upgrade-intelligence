# Angular Upgrade Intelligence

[![CI](https://github.com/Mayuraj22/angular-upgrade-intelligence/actions/workflows/ci.yml/badge.svg)](https://github.com/Mayuraj22/angular-upgrade-intelligence/actions/workflows/ci.yml)

Upgrade assistant for old Angular apps (13/14 → current). Point it at a repo and it gives you:

1. **A readiness report.** Detected versions, dependency blockers, every deprecated or removed API it finds in your code, and a risk score whose calculation you can see.
2. **A migration roadmap.** The upgrade steps in dependency order, for *your* repo rather than the generic update guide.
3. **"Why is this risky?" explanations.** An LLM answer grounded in the official Angular/RxJS docs. Every claim cites its source, and an answer with a missing or invalid citation is labelled *ungrounded* instead of shown as fact.
4. **Reviewable code fixes.** Codemods for mechanical patterns, shown as before/after diffs that you accept or reject one by one.
5. **Proof that the fixes work.** Accepted changes are built and tested inside a single-use Docker container, using your project's own `ng build` and `ng test`.
6. **A real upgrade run.** In the same kind of sandbox it runs `ng update` one Angular version at a time (13 → 14 → 15 → …), builds after every hop, and tells you exactly where it breaks, with the real compiler output. You get a downloadable patch for the last version that worked.

`ng update` bumps package versions and runs schematics. It doesn't tell you what *else* in your code will break, how risky the upgrade is, or whether a change actually compiles. This project focuses on those gaps.

## Screenshots

A real Angular 13 app ([bezkoder/angular-13-crud-example](https://github.com/bezkoder/angular-13-crud-example)):

| | |
|---|---|
| **1. Paste a public repo URL** and pick a target version. Recent analyses are grouped per repo<br>![Start page](docs/screenshots/01-start.png) | **2. Readiness report**: risk, where to start, and the steps to follow<br>![Readiness report](docs/screenshots/02-report.png) |
| **3. Fixes**: `*ngIf` → `@if` as a reviewable diff, then verify the accepted ones in a sandbox<br>![Fixes](docs/screenshots/03-fixes.png) | **4. "Why is this risky?"**: an answer grounded in the official docs, with its source<br>![Explanation](docs/screenshots/04-explanation.png) |

**5. Upgrade run**: the real `ng update` and build, one Angular version at a time, inside Docker. Tests that already failed before the upgrade are flagged as a warning, not blamed on it.

![Upgrade run](docs/screenshots/05-upgrade-run.png)

## How it works

```mermaid
flowchart LR
    A[GitHub URL / ZIP] --> B[Deterministic analysis<br/>TS Compiler API + rules]
    B --> C[Risk score + roadmap]
    B --> D[Codemod diffs]
    B --> E[RAG explanation<br/>docs retrieval + LLM]
    D --> F[Human review<br/>accept / reject]
    F --> G[Docker sandbox<br/>install → build before → build after → test]
    G --> H[Verdict]
    A --> I[Upgrade run in the sandbox<br/>ng update + build, one version per hop]
    I --> J[Where it breaks + patch to download]
```

### Design decisions
- **The LLM never decides what is wrong.** Detection runs on the TypeScript Compiler API (AST), with a comment-stripped regex fallback, plus versioned rule tables. That makes it deterministic, testable and repeatable. The LLM is used only to *explain* a finding that has already been detected.
- **Grounded or nothing.** Retrieval is anchored on the rule: the rule's own doc section always comes first, followed by the closest matches by embedding similarity. The model must return JSON that cites the retrieved chunks, and citations are checked in code.
- **Codemods before AI rewrites.** Fixes are offered only where a mechanical rewrite is safe. Fixes that need a newer library version, such as `@if` (Angular 17+) or `firstValueFrom` (RxJS 7+), are not blindly verified; they are skipped with a reason. A fix that needs an extra import gets that import as a companion change.
- **A verdict you can trust.** The sandbox builds the *untouched* code first. If the project never built in the first place, the result is "inconclusive", never "your change broke it".
- **Untrusted code stays contained.** Each verification runs in a fresh container with every Linux capability dropped except file-permission override (needed so `ng update` can edit files), `no-new-privileges`, and memory/CPU/PID limits. Dependencies install with lifecycle scripts disabled, and the network is cut before any project code runs. The browser only sends *which* diffs were approved; the server re-derives the code itself, so a request can't inject code into the build.
- **Nothing is written to your repo.** Changes are only ever applied inside the throwaway sandbox.
- **The network is only on while packages are fetched.** In an upgrade run it is on for `npm install` and `ng update`, and cut again before your project's code is built or tested. Hops that need a different Node version run in a fresh container that continues from the files exported so far.
- **A failure still gives you something.** After every good hop the files are copied out, so if the upgrade breaks at Angular 16 you still get a patch for 15. Unit tests run twice, on the starting version and on the final hop, so a failing suite is blamed on the upgrade only if it passed before.

## What it detects

| Rule | Severity | Auto-fix |
|---|---|---|
| `ModuleWithProviders` without a type argument | breaking | ✅ |
| `/deep/` and `>>>` shadow-piercing combinators | breaking | ✅ |
| Protractor imports | breaking | — |
| Deep `rxjs/add/…`, `rxjs/Rx` imports | breaking | — |
| `TestBed.get()` | deprecated | ✅ |
| `.toPromise()` | deprecated | ✅ (adds the `firstValueFrom` import; needs RxJS 7) |
| `*ngIf` / `*ngFor` → `@if` / `@for` control flow | deprecated | ✅ for simple forms (needs Angular 17) |
| `entryComponents` | deprecated | — |
| `HttpClientModule` | deprecated | — |
| `subscribe(next, error, complete)` | deprecated | — |
| Class-based router guards | recommended (no risk) | — |

It also checks the TypeScript, RxJS and Node versions against what the target Angular version requires, flags `@angular/*` and NgRx packages that have to move with it, and calls out packages that block the upgrade (Protractor, `rxjs-compat`) or are deprecated (TSLint, `node-sass`, Flex Layout).

## Tech stack

| Part | Tech |
|---|---|
| Analysis API | Python 3.12, FastAPI, TypeScript Compiler API (Node helper) |
| RAG | fastembed (`bge-small-en-v1.5`), versioned Markdown docs corpus, Gemini (free tier) or Claude |
| Sandbox | Docker, one image per Node version (16/18/20/22), matched to the project's Angular version |
| Frontend | Angular 18: standalone components, signals, built-in control flow |
| CI | GitHub Actions: Python tests, frontend build and tests, end-to-end Docker sandbox run on a real Angular 16 app |

## Repo layout

| Folder | What's in it | Status |
|---|---|---|
| [`python-analysis/`](python-analysis/) | Analyzers, RAG explainer, codemods, build sandbox, FastAPI service | Working |
| [`angular-frontend/`](angular-frontend/) | Report, roadmap, diff review and verification UI | Working |
| [`infra/`](infra/) | Sandbox Docker image | Working |
| [`rails-api/`](rails-api/) | Accounts, GitHub OAuth, saved history, job queue | Planned |

## Run it locally

**Requirements:** Python 3.10+, Node 20+, and Docker (only for the "Verify" button).

```bash
# 1. Analysis API (http://localhost:8000)
cd python-analysis
pip install -e ".[dev]"
(cd aui_analysis/analyzers/ts_helper && npm ci)   # optional: AST detection; regex fallback otherwise
export GEMINI_API_KEY=...                          # optional: free key from Google AI Studio, for explanations
uvicorn aui_analysis.api:app --port 8000

# 2. Frontend (http://localhost:4200)
cd angular-frontend
npm ci
npx ng serve

# 3. Optional: sandbox images for the Verify button
sh infra/sandbox/build-images.sh 18    # or 16, 20, 22, all
```

Without an LLM key, everything works except the "Why is this risky?" button. If `ANTHROPIC_API_KEY` is set, Claude is used instead of Gemini.

There's also a CLI: `aui-analyze path/to/angular-app --target 18`.
## Tests

```bash
cd python-analysis && pytest -q                                   # analyzers, RAG, codemods, sandbox logic
AUI_SANDBOX_INTEGRATION=1 pytest tests/test_sandbox_integration.py  # real npm install + ng build in Docker
cd angular-frontend && npx ng test --watch=false
```

## Not built yet
- GitHub OAuth connect (today you paste a public repo URL or upload a ZIP)
- Opening a pull request with the approved changes
- Accounts and saved analyses (`rails-api`)
- LLM-assisted rewrites for patterns that codemods can't safely handle
