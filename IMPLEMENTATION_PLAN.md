# Smart Commute Assistant implementation plan

## Milestone 0 inspection · 27 December 2026

Inspection complete. Owner approved Milestone 1.

- E:\Telegram Bot was empty including hidden entries. No Git repository, application, dependency manifest, virtual environment, configuration, tests or existing code to preserve.
- Windows build 26300, PowerShell 7.6.11. The python command resolves to C:\Program Files\Python312\python.exe (3.12.4), with pip 24.2. The Windows launcher also runs Store versions 3.12.4 and 3.11.9 outside the sandbox. Use the explicit non-Store interpreter for a fresh project virtual environment. Prefer a current patched 3.12+ release before deployment.
- Available to the default interpreter are FastAPI 0.123.5, Uvicorn 0.38.0, Pydantic 2.12.5, httpx 0.28.1, python-dotenv 1.2.1 and tzdata 2024.2. These are ambient installations, not project pins.
- Missing from that environment are aiogram, pydantic-settings, SQLAlchemy, Alembic, psycopg/asyncpg, APScheduler, pytest, pytest-asyncio, Ruff and mypy. Git 2.45.2 and VS Code are available.
- Docker CLI 29.6.2 and Compose 5.3.1 respond. Docker Desktop service was stopped and the Linux engine pipe unavailable even outside the sandbox. No containers verified.
- PostgreSQL 18 service running. Bundled pg_isready reported localhost port 5432 accepting connections. Client 18.1 is under C:\Program Files\PostgreSQL\18\bin, outside PATH. No project database settings or relevant environment variable names detected. No login, role, database contents or permissions checked. Preserve the existing instance.

Verification used directory and Git inspection, version checks, pip list, service discovery and pg_isready. No application tests, lint or type checks apply to this documentation-only milestone.

## Milestone 1 verification · 27 December 2026

Foundation implemented. PostgreSQL 18 runs in a private project cluster on 55432. The existing password-protected server on 5432 was left untouched. Migration 0001 was applied to both databases and reversed and reapplied on commute_test. Both Uvicorn health endpoints responded successfully with offline mode enabled. The test suite covers concurrent reservations, failed calls, missing configuration and database outages. Compose configuration passed validation. Container startup remains untested because the Docker engine was unavailable.

## Milestone 2 · Telegram onboarding

Implemented aiogram dispatch, optional metered polling, private chats, confirmed pins, coordinates and local name lookup, resumable profiles and settings edits. Verified migration 0002 in both databases and rollback in commute_test. Verified process restart during office confirmation, mocked polling and sends, input handling and isolation. No Telegram token was configured, so live delivery remains unverified. General online address search is disabled.

## Milestone 3 · On-demand routing

Google Routes approved for up to 200 attempts per UTC month. Implemented /office, /home, /today, configurable departures, alternative ranking, directions links and persistent cooldowns. Verified revision 0003 and its test database downgrade, mocked HTTP behavior, the 200-request ceiling, private commands and the no-key fallback. Live two-wheeler requests succeeded. Verified three distinct route labels from one office-bound response using landmarks and roads. No automatic traffic polling. Milestone 4 covers scheduling.

## Milestone 4 · Automated briefings

Implemented independent lead times, workday filtering, pause/resume, scheduled traffic estimates, Telegram buttons, persistent reminders and a private command menu. Revision 0004 was tested through rollback and reapplication. Verified concurrent claims, recovery, missed windows, DST, callback ownership and uncertain delivery with simulated updates and PostgreSQL. All 48 tests passed. Live Telegram menu readback and scheduler startup were verified. The first scheduled live delivery has not yet been observed. Next is Milestone 5, holiday and event intelligence.

## Milestone 4.5 · Access, budgets and hosting preparation

Implemented owner administration, approval and revocation, /usage, per-user and shared category limits, daily backups and an optional standalone Docker Compose deployment with GitHub updates. Migration 0005 passed rollback and reapplication. Verified local archive restores before and after migration. Live owner and private menus verified. Docker engine unavailable for a full hosted run. No external host, paid subscription or remote data transfer activated. The laptop still needs to be awake until a host is selected and the worker is moved.

## Milestone 4.5 follow-up · Laptop-independent hosting

Prepared a Vercel FastAPI webhook, authenticated cron trigger, Neon transfer and operator commands. Revision 0006 was backed up and applied locally after rollback testing on commute_test. Local tests cover duplicate updates, authentication, an isolated schema transfer, credential export and preview isolation.

On 28 December 2026 the production database was linked using Neon CLI for Codex. Verified PostgreSQL 18, client TLS and hostname checking, the Free plan and the Vercel Hobby workspace. Stopped polling, backed up, transferred records and verified profile, location, settings and access equality. Telegram acknowledged the switch and returned the expected webhook URL. Vercel rejected anonymous POSTs and malformed updates. Authenticated readiness and an off-window briefing check both returned HTTP 204. A scheduled live delivery still needs verification. Do not restart local polling against this token. See [deployment](DEPLOYMENT.md#free-hosting).

The recurring cron-job.org POST was created and read back with matching authentication, weekday hours and Asia/Kolkata time zone. Response saving is disabled. The temporary scheduler administration key can be revoked independently of the saved callback secret. The hosted deployment passed 57 local regression tests, Ruff, mypy and the Alembic schema check.

## Milestone 5 · Holidays, events and route selection

Verified hosted sends for 28 December 2026 evening and 29 December morning. Added sourced national and Telangana holiday calendars, dated overrides and per-user /holidays controls. Selected HITEX notices use distance, time, freshness, confidence and reported restrictions. Continuous citywide event coverage remains unavailable. Numbered Google Maps buttons use route geometry from the same request. Main roads and distinctive turns take priority over minor business names.

Verified migration 0007 rollback and reapplication on commute_test, schema consistency and backups before updating development and production. One metered Hyderabad sample returned three alternatives with three distinct URLs. A local console encoding error interrupted printing the live sample's description after link verification. Fixture tests verified rendering, order, alternative selection, holiday suppression, overrides and alerts. Updated an old test expecting a single directions button. All 62 tests passed with Ruff and mypy. Map behavior on individual phones can vary and has not been observed. The next milestone is permitted historical commute observations.

## Milestone 5 follow-up · 29 December 2026

Published a public homepage with an example commute, Telegram and source links, and a lightweight API liveness check. Readiness still requires authentication. Three-minute briefings are calculated per commuter. The two weekday scheduler windows cover the requested morning and evening trips with 18 checks per weekday.

Backed up local and hosted data. Tested migrations 0008 and 0009 forward and backward on commute_test, verified schema consistency and deployed the staged changes. A test assertion needed a row-to-tuple conversion for mypy. All 65 tests, Ruff and mypy passed. Verified production homepage, liveness, protected endpoints, readiness and an off-window scheduler request. Live delivery during the upcoming windows remains to be observed. See the [database guide](DATABASE_GUIDE.md).

## Delivery order and exit checks

| Milestone | Scope | Evidence required |
|---|---|---|
| 1 Foundation | Isolated dependencies, settings, local PostgreSQL via psycopg 3, migrations, FastAPI health, optional Compose, offline defaults and usage controls | Start without provider keys, migrate a disposable database, test readiness and denied outbound calls |
| 2 Telegram | aiogram 3, resumable onboarding, location confirmation, preferences, start/help/settings | Replay updates, restart halfway, check isolation and validation |
| 3 Routing | Mock routes, alternatives, ranking, links, gated Google adapter after approval | Mock failures, limits, missing alternatives and accurate ETA labels |
| 4 Scheduling | APScheduler, morning/evening, working days, pause/resume, delivery log | Restart, missed windows, concurrent duplicate attempts and time zones |
| 5 Holidays and events | Versioned India/Telangana records, overrides, source links, spatial and temporal filtering | Test observances, closures and absent or stale coverage |
| 6 History | Permitted observations, weekday/time buckets, variability and stats | Synthetic samples, minimum counts, retention and deletion |
| 7 Departure advice | Arrival target, buffers, bounded candidates and material-change alerts | Test infeasible targets, exhausted budgets and sparse history |
| 8 Calendar and weather | Optional OAuth, meeting relevance and forecast adapters | Revocation, missing permissions, outages and fallback |
| 9 Hardening | Access, export, deletion, secrets, quota, reliability and index review | Full regression and privacy checks |
| 10 Deployment | Persistent storage, backups, scheduler, polling or webhook, production configuration | Restore drill and end-to-end smoke test |

Review the relevant docs and files before each milestone. Run pytest, Ruff and mypy after code changes, review the diff, document failures and manual setup, and stop on critical failures. Keep live tests opt-in. Update this plan and add README, integration, schema, privacy, deployment and troubleshooting guides as functionality lands.

See [architecture](ARCHITECTURE.md) and [budget](COST_ESTIMATE.md). Approval for foundation work does not authorise paid integrations.
