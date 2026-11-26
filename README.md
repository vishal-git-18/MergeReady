# MergeReady

An automated pull request reviewer. It polls GitHub for open PRs, reads the diff, runs static analysis and LLM review, and posts findings back to the PR as a Check Run and inline comments.

## Goals

- Detect open PRs on repos where the GitHub App is installed, and detect new pushes.
- Review only what changed, and report findings on the changed lines.
- Run with outbound calls only: polling, no webhooks, no public endpoint.

## Non-goals (for now)

- Webhooks or any inbound network access.
- Auto-fixing or auto-merging.
- Databases other than MySQL.

## How we build it

- One small feature at a time, not a whole phase at once.
- Only technologies we understand and have chosen on purpose.
- Before starting a feature, verify access to everything it needs (see [docs/TECH.md](docs/TECH.md)). If access fails, we switch to the fallback listed there.
- Docs are updated in the same change as the code.

## Docs

- [docs/ROADMAP.md](docs/ROADMAP.md): phases broken into small features, with a "done when" check for each.
- [docs/TECH.md](docs/TECH.md): each technology, why it's used, access status, and fallback.

## Status

Phase 1 (connect to GitHub, poll PRs, queue a run per push) is complete. Phase 2 (diff ingestion) is planned; see the roadmap for the current feature.

## Setup

```
uv sync
cp .env.example .env   # then fill in GITHUB_APP_ID, MYSQL_PASSWORD, MYSQL_ROOT_PASSWORD, and place your .pem at the path given
docker compose up -d   # starts MySQL in Docker on localhost:3307
uv run python -m mergeready.db_check   # verifies the DB connection
uv run alembic upgrade head   # creates/updates the tables
uv run python -m mergeready.auth_check   # verifies GitHub App authentication
uv run python -m mergeready.repos_check   # lists repos the App can access
uv run python -m mergeready.prs_check   # lists open PRs on those repos
uv run python -m mergeready.sync_check   # one pass: GitHub -> MySQL
uv run mergeready   # starts the poller; Ctrl+C to stop
uv run pytest   # run the tests (see docs/TECH.md for the one-time test-database grant)
```
