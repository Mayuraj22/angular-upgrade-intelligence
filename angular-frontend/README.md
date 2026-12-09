# angular-frontend

The UI for the analysis service, built with Angular 18 using standalone components, signals and built-in control flow (`@if` / `@for`). It contains no analysis logic: everything comes from the API in [`python-analysis/`](../python-analysis/).

## Screens

| Feature | Where | What it shows |
|---|---|---|
| Analyze | `app.component` | Paste a public GitHub URL or upload a ZIP, then pick a target Angular version |
| Readiness report | `features/analyze/readiness-report/` | Risk score with its breakdown, dependency issues, and findings grouped by rule (breaking / deprecated / recommended). Each rule has a "Why is this risky?" explanation with citations and its locations grouped by file |
| Roadmap | `features/analyze/roadmap/` | Ordered upgrade steps with effort estimates and the schematic to run, where one exists |
| Diff review | `features/analyze/diff-review/` | GitHub-style before/after diffs. Accept or reject each one, then **Verify** the accepted changes in the sandbox and watch each step live |
| Upgrade run | `features/analyze/upgrade-run/` | Runs the real upgrade one Angular version at a time in the sandbox, with live per-hop steps, the failing hop's real output, and a **Download patch** button for the last version that worked |
| History | `history.service.ts` | Your last 10 analyses, kept in `localStorage` |

All API calls go through `features/analyze/analysis.service.ts`. Verification and upgrade runs are background jobs that the UI polls every 2 s (`timer` + `switchMap` + `takeWhile`).

## Run

```bash
npm ci
npx ng serve          # http://localhost:4200, expects the API on http://localhost:8000
```

## Test

```bash
npx ng build
npx ng test --watch=false --browsers=ChromeHeadless
```
