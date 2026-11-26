# Tech inventory

Rule: a feature does not start until every technology it needs has status **Verified**.

Status values: `Unverified`, `Verified`, `Failed (using fallback)`.
"Familiar?" is for you to fill in: `yes`, `some`, `no`. Anything `some` or `no` gets a short walkthrough before we use it.

| Tech | Used for | Phase | Familiar? | Access check | Status | Fallback |
|---|---|---|---|---|---|---|
| Python 3.10+ | Everything | 1 | ? | `python --version` works (3.10.11 found) | Verified | `uv` can install a newer Python |
| uv | Project and dependency management | 1 | ? | `uv --version` works (0.11.26 found) | Verified | pip + venv |
| MySQL 8 | Storage (required, only database available) | 1 | ? | Connected as `mergeready_admin` and found the `mergeready` database | Verified (mysql:8.4 in Docker, host port 3307) | None, it's a requirement |
| Docker | Runs MySQL locally (and later the analyzer sandbox) | 1 | no (learning) | `docker compose up -d` starts MySQL and the healthcheck passes | Verified (29.9.2) | Install MySQL directly on Windows |
| GitHub App | Auth, reading PRs, creating Check Runs | 1 | yes | App JWT accepted by GitHub; installation token fetched for the test account | Verified (installed on account VR5233) | Personal access token (polling only, no Check Runs) |
| GitHub REST API | Listing repos and PRs, reading diffs | 1, 2 | ? | app/installations, access_tokens, installation/repositories, pulls and pulls/{n}/files all work on real data (incl. pagination) | Verified | None |
| httpx (sync) | HTTP client for the GitHub API | 1 | ? | Real calls to api.github.com succeed | Verified (0.28.1). Using the sync client: the poller is one sequential loop, so async adds complexity with no benefit | requests |
| pydantic-settings | Config from environment variables | 1 | ? | Installed and loads a `.env` | Verified | Plain `os.environ` |
| SQLAlchemy + Alembic | DB access (models, sessions) and schema migrations | 1 | no (learning) | Migration applies, rolls back, and re-applies against Docker MySQL | Verified (SQLAlchemy 2.1, Alembic 1.20, PyMySQL driver) | Raw SQL files with PyMySQL |
| pytest | Tests | 1 | ? | Runs one test | Verified (9.2.0; ETag tests run against a mocked GitHub via httpx.MockTransport) | unittest |
| PyJWT + cryptography | Sign the App JWT (RS256) with the .pem | 1 | ? | Signed JWT accepted by GitHub | Verified | None needed |
| GitHub Checks API | Post the Check Run summary on a PR (feature 2.6) | 2 | no (learning) | Installation has `checks: write` (confirmed via GET /app/installations/{id}). An actual write has not been made yet | Permission verified; write unverified until 2.6 | Post the summary as a PR comment instead (needs only `pull_requests: write`) |
| git (local CLI) | Diff fallback and sandboxed checkout, deferred to Phase 3 | 3 | ? | `git --version` works (2.52.0) | Verified | None needed |
| Unified diff parsing | Turn a patch into changed line ranges (feature 2.2). Our own function, no library | 2 | no (learning) | Tests on fixtures, plus real patches from the PRs | Not started | A diff library such as unidiff, adding file headers ourselves |
| Redis | Job queue | 4 | ? | Not needed until Phase 4 | Not needed yet | Decide in Phase 4: MySQL-backed queue |
| Static analyzers (ruff, bandit, eslint, semgrep, gitleaks) | Phase 3 findings | 3 | ? | Check each is installable on Windows/Docker | Not needed yet | Drop or swap per tool |
| LLM API (Anthropic) | Phase 4 review passes | 4 | ? | API key obtained and one call made | Not needed yet | Decide in Phase 4 |
| tree-sitter | Code context for LLM | 4 | ? | Not needed until Phase 4 | Not needed yet | Send whole changed files |

## Open decisions

- Redis is dropped from Phase 1. Nothing in Phase 1 needs a queue.
- Phase 1 is a single polling process plus MySQL. The `worker` container from the original plan is not needed yet.

## Database workflow (SQLAlchemy + Alembic)

- Tables are defined as Python classes in `src/mergeready/models.py`.
- After changing a model: `uv run alembic revision --autogenerate -m "what changed"`, **review the generated file in `migrations/versions/`**, then `uv run alembic upgrade head`.
- Undo the last migration: `uv run alembic downgrade -1`.
- MySQL cannot roll back schema changes (DDL) inside a transaction, so a migration that fails halfway can leave the schema partly changed. Keep migrations small.

## Running the tests

`uv run pytest` runs everything (about 3 seconds).

- Client tests (ETag, rate limits, retries) use `httpx.MockTransport`; no network or database.
- Sync tests run the real `sync_once` against a scriptable fake GitHub (`tests/fake_github.py`) and a real MySQL.
- They use a **separate database `mergeready_test`** in the same Docker MySQL, created and cleared automatically. Your dev data in `mergeready` is never touched (the fixtures refuse to clear any database whose name does not end in `_test`).
- One-time setup, in PowerShell (the app user needs rights on the test database):

```powershell
"GRANT ALL ON mergeready_test.* TO 'mergeready_admin'@'%';" | docker exec -i mergeready-mysql sh -c 'MYSQL_PWD=$MYSQL_ROOT_PASSWORD mysql -uroot'
```

- If MySQL is not running, the database tests are skipped (with a message). Any other setup problem, such as the missing grant, fails loudly.
- If you ever reset the MySQL volume (`docker compose down -v`), run the grant again.
