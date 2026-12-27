# CommuteIQ-bot

Smart Commute Assistant

Milestone 1 provides a local FastAPI service, PostgreSQL migrations and a metered provider boundary. Telegram onboarding begins in Milestone 2. No external account is needed.

## Run in this workspace

From PowerShell in the project root, use the project interpreter. The local cluster is already initialized. Check its status first and run the start command only if stopped.

```powershell
$env:PYTHONPATH = "$PWD\src"
.venv\Scripts\python scripts/local_db.py status
# Only if stopped
.venv\Scripts\python scripts/local_db.py start
```

Apply any pending development migrations and launch the service.

```powershell
.venv\Scripts\alembic upgrade head
.venv\Scripts\python scripts/serve.py
```

Open [liveness](http://127.0.0.1:8000/health/live) and [readiness](http://127.0.0.1:8000/health/ready). Expect alive with offline true and ready. Stop HTTP with Ctrl+C. Stop project PostgreSQL with `.venv\Scripts\python scripts/local_db.py stop`.

## Fresh Windows checkout only

Install Python 3.12 and PostgreSQL 18 binaries. Override PG_BIN if the binaries are outside the default Program Files location. Use a private directory and a free local port 55432. Run once before the commands above.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.lock
.venv\Scripts\python scripts/local_db.py init
```

Initialization generates .env and .local, starts a loopback-only server and creates commute_dev and commute_test. It refuses to replace existing files. See [deployment](DEPLOYMENT.md) for Compose instead.

## Verify

Run from the root. The test database must be migrated separately. Integration tests skip if no password is configured. All provider calls use mocks.

```powershell
$env:COMMUTE_DB_NAME = "commute_test"
try { .venv\Scripts\alembic upgrade head } finally { Remove-Item Env:COMMUTE_DB_NAME }
.venv\Scripts\pytest -q
.venv\Scripts\ruff check src tests migrations scripts
.venv\Scripts\ruff format --check src tests migrations scripts
.venv\Scripts\mypy
.venv\Scripts\alembic check
```

Read the [plan](IMPLEMENTATION_PLAN.md), [architecture](ARCHITECTURE.md), [schema](DATABASE_SCHEMA.md), [provider policy](API_INTEGRATIONS.md), [costs](COST_ESTIMATE.md), [privacy](PRIVACY.md) and [troubleshooting](TROUBLESHOOTING.md).
