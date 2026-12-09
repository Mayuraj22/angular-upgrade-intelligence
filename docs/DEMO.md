# Demo script (about 5 minutes)

What you show: **find the problems → explain them → propose fixes → actually run the upgrade and show where it breaks.**

## Before you start (10 minutes, once)

| Check | How |
|---|---|
| Docker Desktop is running | `docker --version` |
| Sandbox images exist | `sh infra/sandbox/build-images.sh 18` (build `16` too if you demo an older app) |
| API is up | `cd python-analysis && uvicorn aui_analysis.api:app --port 8000` |
| Frontend is up | `cd angular-frontend && npx ng serve` (add `--port 4201` if 4200 is taken; CORS allows any localhost port) |
| Explanations work | `GEMINI_API_KEY` is set in the shell that starts the API (free key from Google AI Studio) |
| Both demo repos are ready | see below |

### The two repos

1. **Report repo:** `https://github.com/bezkoder/angular-13-crud-example`, target **v18**. A real Angular 13 app: risk 66 (high), a TypeScript blocker, 11 deprecated usages. It works well for the report, explanations, roadmap and diffs.
2. **Upgrade repo:** make your own small public repo from `python-analysis/tests/fixtures/buildable_ng16_app` (fix the one deliberate error in `src/shared.module.ts` first: `ModuleWithProviders` → `ModuleWithProviders<SharedModule>`). Use target **v17**. CI proves this exact path works end to end (real `ng update` 16 → 17, then a build), and it takes about 4-5 minutes locally.

Do **not** demo the Upgrade run on a repo you haven't tried before. Real projects often fail at `ng update` because of third-party libraries. That is a fine thing to show once you've seen it, but not a surprise to have on stage.

Rehearse the whole flow once with the clock running.

## The script

**0:00 The problem (20 seconds)**
> "Upgrading an old Angular app is scary because you don't know what will break or how big the job is. `ng update` bumps versions, but it doesn't tell you that."

**0:20 Analyze (report repo, v18)**
- Paste the URL, pick v18, click **Analyze**. Point at the progress text ("Fetching repository…").
- On the report: the **66 / HIGH RISK** score, then the breakdown tiles.
> "The score is plain arithmetic: weights per finding type. It's shown in the response, so it's not a black box."
- Point at the **TypeScript blocker**: Angular 18 needs TS 5.4+, the project has 4.4.

**1:00 "Why is this risky?" (the grounded AI)**
- Click it on the `*ngIf` rule. Wait about 3 seconds.
> "Everything on this page was found by deterministic code: the TypeScript compiler API and a rules table. The AI only explains a finding that already exists, and it must cite the official docs. If the citation is missing or invalid, the answer is labelled ungrounded."
- Click the source link to show the citation is real.

**1:40 Roadmap (20 seconds)**
- Blockers first, then breaking changes, then deprecations, with effort pills and the schematic to run.

**2:00 Diff review (45 seconds)**
- Show the `*ngIf` → `@if` diff, click **Accept**.
> "Nothing is applied without a human accepting it, and never to your repo. I only offer rewrites that are mechanical and safe; the rest stay manual."
- Optional: mention that `@if` needs Angular 17+, so the tool refuses to "verify" it on an Angular 13 project instead of giving a false failure.

**2:45 The part that does real work: Upgrade run (upgrade repo, v17)**
- Analyze the upgrade repo with target v17, open the **Upgrade run** tab, click **Run upgrade**.
- While it runs (about 4-5 minutes), talk about how it's built:
  - "It runs in a fresh Docker container, with install scripts off, and the network is cut before any of the project's own code is built."
  - "It builds the project as it is **first**. If it never compiled, I say so, instead of blaming the upgrade."
  - "It goes one Angular version at a time, so a failure points at one specific hop."
  - "Old Angular needs old Node, so the sandbox image changes with the version."
- When it finishes: the **verdict**, the per-step times, and **Download patch**.
> "If it had broken at 17, I'd show the real compiler output for that hop and still hand back a patch for the last version that worked."

**4:30 Close (30 seconds)**
> "It's tested in CI, including a real `ng update` inside Docker on every push. What I'd build next is a repair loop: when a hop fails, the AI proposes a fix from the compiler error and the build decides whether it's good."

## If something goes wrong

| What you see | What it means | What to say or do |
|---|---|---|
| "Docker is not available on this server." | Docker isn't running | Start Docker Desktop. Fall back to the screenshots in the README |
| "AI explanations are not configured" | No `GEMINI_API_KEY` | Skip the explanation step and show the citation in the README screenshot |
| "Could not clone repo" | No internet, or the repo is private | Use the saved analysis in **Recent analyses** |
| Upgrade run ends with `stopped` | `ng update` or the build failed on that hop | Show it. This is the product working: it names the hop and shows the real error |
| Upgrade run takes too long | Normal: several minutes per hop | Play a pre-recorded GIF or video of a finished run |

Two limits to know when presenting:
- If you leave the Upgrade run tab while it is running, the live view is lost. Stay on it until it finishes.
- Verify and Upgrade run need a GitHub URL, not a ZIP upload.

## Answers to the questions you'll get

| Question | Answer |
|---|---|
| "So it mostly reports problems?" | "Mostly detection, plus a few safe fixes, plus a real upgrade run that shows where it breaks. The next step is AI-proposed fixes that the build checks." |
| "Why not just use ChatGPT?" | "A chat answer can invent problems and can't run your build. Here detection is deterministic and every change is tested in a sandbox." |
| "Why Docker?" | "Verifying means running someone else's `npm install` and build. A throwaway container with no network keeps that away from the host." |
| "Does it work on any repo?" | "Standard Angular CLI apps from 13/14 upwards. Not Nx or AngularJS. Third-party libraries can make `ng update` fail, and the report shows exactly where." |
| "Would anyone pay for it?" | "I haven't validated that yet. I built it to explore the technical problem." |

## Don't say
- "It upgrades your app automatically." It runs the upgrade in a sandbox and gives you a patch to review.
- "AI-powered upgrade." The AI only explains. Rules find problems and the build judges fixes.
- "Production-ready." There are no accounts, no saved history on the server, and no GitHub login.
