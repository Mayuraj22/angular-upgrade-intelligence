# rails-api (planned, not built yet)

Today the frontend talks directly to the analysis API, with no accounts and nothing stored on the server. This service is where that would go once the project needs it:

- user/organization accounts and billing
- a GitHub OAuth app, with read-only access for analysis and branch-write access only after the user approves applying changes
- saved analyses, roadmaps and verification results in Postgres
- a job queue (Sidekiq) that hands analysis and verification work to `python-analysis`

It would never touch customer source code itself; only `python-analysis` does that, inside its sandbox.
