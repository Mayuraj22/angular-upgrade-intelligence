# infra

Docker sandbox container definitions (one fresh, single-use container per
analysis/migration run — see blueprint §16) and CI config.

## Not yet initialized
Scaffold only. Needs: a sandbox Dockerfile (Node + Angular CLI + git, network
restricted to package registries and the LLM API), docker-compose for local dev
across rails-api/python-analysis/postgres, and CI pipeline config.
