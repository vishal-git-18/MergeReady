# Roadmap

Each feature is small enough to build, run, and check on its own. Each lists what it needs from [TECH.md](TECH.md). We do one feature at a time, and the status table at the bottom is the single source of truth for where we are.

## Phase 1: Connect to GitHub and poll PRs

Goal: the service detects open PRs and stores their details.

| # | Feature | Needs | Done when |
|---|---|---|---|
| 1.0 | Register GitHub App (no webhook; permissions: Contents read, Pull requests read/write, Checks read/write, Metadata read). Generate private key, note App ID, install on a test repo. | GitHub App | App ID and `.pem` exist locally (not committed), App shows as installed on the test repo |
| 1.1 | Project skeleton: `uv` project, config from env, `.env.example`, logging | uv, pydantic-settings | `uv run` prints config and a log line |
| 1.2 | MySQL 8.4 in Docker (host port 3307; a root user plus an app user `mergeready_admin`), and a connection check | Docker, MySQL | A script connects and runs `SELECT 1` |
| 1.3 | Schema and first migration: `repos`, `pull_requests`, `runs` (`UNIQUE(repo_id, pr_number, head_sha)`) | SQLAlchemy, Alembic | Migration applies and rolls back cleanly |
| 1.4 | GitHub auth: sign App JWT, exchange for installation token, cache until near expiry | GitHub App, httpx | A script prints the installation token's expiry time |
| 1.5 | List repos the App is installed on | GitHub REST API | Script prints the test repo's name |
| 1.6 | List open PRs for a repo, with pagination | GitHub REST API | Script prints the open PRs on the test repo |
| 1.7 | Store repos and PRs in MySQL (upsert) | MySQL | Rows appear, and running twice creates no duplicates |
| 1.8 | Create a `queued` run for every open, non-draft PR that has no run for its current head SHA (covers new PRs, new pushes, and drafts marked ready) | MySQL | New PR and new push each add one run; re-poll adds none |
| 1.9 | Handle closed PRs (mark closed, cancel queued runs) and cancel queued runs superseded by a newer push; requeue when a PR becomes reviewable again | MySQL | Closing a PR cancels its queued run; a new push cancels the older queued run |
| 1.10 | Poll loop with a configurable interval (default 60s) | none new | Process polls repeatedly and survives a GitHub error |
| 1.11 | In three steps: (1) ETag conditional requests, (2) rate-limit headers: log remaining budget and pause when exhausted, (3) retry with backoff on 5xx and network errors | GitHub REST API | A second poll gets 304 responses; rate-limit remaining is logged |
| 1.12 | Tests with a fake GitHub (ETag, pagination, errors) against a separate real MySQL test database: new PR, new push, draft, closed, duplicate poll, plus failure and edge cases | pytest | Tests pass |

Phase 1 exit: push to a PR on the test repo, and a `queued` run appears in MySQL within one poll interval. Re-polling creates no duplicates.

Decisions made for Phase 1 (change any of them if you disagree):
- Poll every repo the App is installed on. Scope is controlled in GitHub by choosing "selected repositories" at install time.
- Default interval 60 seconds, configurable.
- Draft PRs are skipped until marked ready for review.
- MySQL runs in Docker on host port 3307 (3306 is used by a local MySQL install). The app connects as `mergeready_admin`; root is for admin only.
- No Redis and no separate worker: one polling process plus MySQL.

## Phase 2: Diff ingestion
To be broken down when Phase 1 is done. Scope: fetch files and patches, parse hunks into line ranges, handle renames, deletions, binary and generated files, and post a basic Check Run summary.

## Phase 3: Static analysis
To be broken down later. Scope: sandboxed checkout at head SHA, run analyzers, normalize to a `Finding` schema, filter to changed lines, report as annotations.

## Phase 4: LLM pipeline
To be broken down later. Scope: code context builder, queue and workers, review passes, retries and cost cap.

## Phase 5: Aggregation and reporting
To be broken down later. Scope: dedupe, verification pass, confidence thresholds, batched inline review, `.mergeready.yml`.

## Phase 6: Evaluation, feedback, hardening
To be broken down later.

## Status

Phase 1 features are all built. Remaining: the Phase 1 exit check (see above), then breaking down Phase 2.

| Feature | Status |
|---|---|
| 1.0 | Done (App ID, client ID and .pem obtained; installation on test repo to be confirmed by 1.4) |
| 1.1 | Done |
| 1.2 | Done |
| 1.3 | Done |
| 1.4 | Done |
| 1.5 | Done |
| 1.6 | Done |
| 1.7 | Done (PR upsert verified with synthetic data; live PR check pending an open PR) |
| 1.8 | Done (verified live) |
| 1.9 | Done |
| 1.10 | Done |
| 1.11 | Done |
| 1.12 | Done |
