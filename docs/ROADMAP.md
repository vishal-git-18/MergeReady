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

Goal: for each queued run, know exactly which files and which lines the PR changed, and prove the write path by posting a basic Check Run ("N files, M lines") on the PR.

What GitHub gives us (verified on real PRs): `GET /pulls/{n}/files` returns, per file, `filename`, `status`, `additions`, `deletions`, `changes` and `patch`. The patch contains only the hunks (`@@ -56,5 +56,6 @@ ...`), with no `diff --git` file header. Statuses seen so far are `added` and `modified`; per GitHub's docs there are also `removed`, `renamed` (with `previous_filename`), `copied`, `changed` and `unchanged`. `patch` is omitted for binary files and for very large diffs. Limits: 100 files per page and at most 3000 files per PR. The App's installation already has `checks: write`, `contents: read` and `pull_requests: write`.

| # | Feature | Needs | Done when |
|---|---|---|---|
| 2.0 | Access check: installation permissions and the files endpoint | GitHub REST API | Done: permissions confirmed, real PR files read |
| 2.1 | Fetch a PR's changed files (all pages, ETag-cached) into a `ChangedFile` type | GitHub REST API | Script prints the files of a real PR; test with a fake of 120 files across 2 pages |
| 2.2 | Hunk parser: patch text to hunks and the new-file line ranges that were added or changed (pure function, no I/O) | none new | Tests pass on tricky fixtures: several hunks, `@@ -1 +1 @@` without lengths, `\ No newline at end of file`, deleted lines only, a content line that starts with `---`, CRLF |
| 2.3 | Classify files: added, removed, renamed, binary or no patch; skip lockfiles and generated files, recording a skip reason | none new | Tests pass for each status and each skip pattern |
| 2.4 | Assemble a `PullRequestDiff`: reviewable files with changed line ranges, skipped files with reasons, totals | none new | Script prints a real PR's diff summary; totals match GitHub's additions and deletions |
| 2.5 | Store per-run file stats (no patch text) in a new `run_files` table | SQLAlchemy, Alembic | Migration applies and rolls back; ingesting the same run twice leaves one set of rows |
| 2.6 | Create a Check Run on a PR's head commit (a standalone script, run by hand) | GitHub Checks API | The check appears on the test PR on GitHub |
| 2.7 | Run processor: after each sync, take queued runs one at a time (claim, ingest the diff, post the Check Run, mark done or failed) | MySQL, GitHub Checks API | Push to the test PR: within one poll interval the Check Run "N files, M lines" appears; re-polling posts no second check |

Not built in Phase 2 (decision proposed, please confirm): the original plan had a fallback to a local `git diff` for files with no `patch`. That needs a checkout of the repo at the head commit, which is exactly what Phase 3 builds (a sandboxed shallow checkout). I recommend building the fallback there, and in Phase 2 recording such files as skipped with the reason "patch unavailable". Nothing is lost: the information is stored, and the files can be picked up later.

Decisions proposed for Phase 2 (change any of them if you disagree):
- The parser is our own small function, not a library. GitHub sends bare hunks without file headers, which diff libraries expect, and the format is simple enough to understand and test completely.
- Files skipped by default: lockfiles (`package-lock.json`, `yarn.lock`, `pnpm-lock.yaml`, `uv.lock`, `poetry.lock`, `Cargo.lock` and similar), minified files (`*.min.js`, `*.min.css`), source maps, and common generated or vendored paths (`dist/`, `build/`, `node_modules/`, `vendor/`, `*.pb.go`). A `.mergeready.yml` to customize this arrives in Phase 5.
- The Check Run uses the conclusion `neutral`, so it can never block a merge.
- A PR with more than 3000 files is recorded as "too large" for now. Chunking is Phase 6.
- Run statuses in Phase 2: `queued` to `running` to `succeeded` or `failed`. Later phases add their stages inside `running`.

## Phase 3: Static analysis
To be broken down later. Scope: sandboxed checkout at head SHA, run analyzers, normalize to a `Finding` schema, filter to changed lines, report as annotations.

## Phase 4: LLM pipeline
To be broken down later. Scope: code context builder, queue and workers, review passes, retries and cost cap.

## Phase 5: Aggregation and reporting
To be broken down later. Scope: dedupe, verification pass, confidence thresholds, batched inline review, `.mergeready.yml`.

## Phase 6: Evaluation, feedback, hardening
To be broken down later.

## Status

Phase 1 is complete: all features built, and the exit check was verified by hand. Phase 2 is broken down above and starts at 2.1, pending your confirmation of the proposed decisions.

| Feature | Status |
|---|---|
| 1.0 | Done (App ID, client ID and .pem obtained; installation on test repo to be confirmed by 1.4) |
| 1.1 | Done |
| 1.2 | Done |
| 1.3 | Done |
| 1.4 | Done |
| 1.5 | Done |
| 1.6 | Done |
| 1.7 | Done |
| 1.8 | Done (verified live) |
| 1.9 | Done |
| 1.10 | Done |
| 1.11 | Done |
| 1.12 | Done |
| 2.0 | Done |
| 2.1 | Not started (next) |
| 2.2 to 2.7 | Not started |
