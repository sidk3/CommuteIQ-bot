# CommuteIQ-bot

[Live project](https://commuteiq-bot.vercel.app/) · [Telegram bot](https://t.me/CommuteIQ_bot) · [API status](https://commuteiq-bot.vercel.app/health/live)

CommuteIQ supports resumable Telegram onboarding, route comparisons and automatic workday briefings. No external account is needed for the simulator.

The [CommuteIQ interview handbook](INTERVIEW_GUIDE.md) covers 200 questions and answers, architecture diagrams, request limits, SQL exercises and mock interviews.

See [how CommuteIQ talks to PostgreSQL](DATABASE_GUIDE.md) for an introduction to SQLAlchemy, Psycopg and Alembic using the briefing settings as an example.

## Private access

Live startup requires COMMUTE_ADMIN_ID in the ignored .env. Use the owner's numeric Telegram ID. The owner can view /usage and approve or revoke access. Ask a second user to open the bot, send /id and share their number privately with you. Verify it with them before sending `/approve 123456789` in your own bot chat, substituting their ID. They can then run /start. Use `/revoke 123456789` to disable access and automatic checks. Revocation preserves saved preferences.

Each user gets up to 15 route attempts per UTC day and 400 per UTC month across modes. The bot separately limits two-wheelers and traffic-aware cars to 800 attempts each over 31 days. The [cost estimate](COST_ESTIMATE.md) explains why Google billing can differ.

## Workday briefings

Type `/` in the bot's private Telegram chat to see command suggestions. Briefings are due **three minutes before each person's own departure** by default. The bot estimates traffic for departure time. Use the buttons to open Maps, refresh traffic or check settings. A single ten-minute reminder is available when more than ten minutes remain. It uses no route request.

Hosted checks currently run each weekday during 08:26–08:39 and 17:56–17:59 IST. A user leaving at 08:30 is due a briefing at 08:27. Someone leaving at 08:40 is due one at 08:37. For other schedules, the operator must cover the due times in [cron-job.org](DEPLOYMENT.md#free-hosting). Manual commands work at any hour.

| Command | Effect |
|---|---|
| /settings | Show the schedule and current status |
| /edit morning_lead | Change the office briefing lead time in minutes (1–180) |
| /edit evening_lead | Change the home briefing lead time in minutes (1–180) |
| /pause | Suspend automatic messages and keep manual route checks |
| /resume | Re-enable automatic messages |

Local polling needs an awake computer. The [free hosting guide](DEPLOYMENT.md#free-hosting) covers Vercel webhooks, Neon and cron-job.org for use with the laptop off. The simulator never schedules live deliveries.

## Holidays and alerts

Use `/holidays` to see upcoming dates, sources and your setting. The Hyderabad calendar applies to India time zones. Automatic briefings and reminders use the local departure date. Manual /office and /home still work.

| Command | Automatic briefings |
|---|---|
| /holidays national | Skip Republic Day, Independence Day and Gandhi Jayanti by default |
| /holidays telangana | Also skip Telangana general holidays and configured organisation closures |
| /holidays notify | Keep the normal schedule and show holiday notes |

Optional and school dates are informational. Office calendars can differ. Check [regional coverage and sources](API_INTEGRATIONS.md#local-notices). Events only appear alongside relevant routes. Missing notices do not imply clear roads.

## Route checks

The star marks the quickest option without a matching high-confidence closure, with distance breaking exact ties. Each option has a corresponding numbered Google Maps button. Main roads and up to three selected turns or landmarks appear in travel order. Distances are measured from the start. Extra traffic time appears when the estimate exceeds the baseline by at least two minutes.

| Command | Trip |
|---|---|
| /office | Home to office now |
| /home | Office to home now |
| /home 18:00 | Leave the office at 18:00 today, if still in the future |
| /today | Next scheduled departure today on a configured workday |

Car and motorized two-wheeler modes are supported. The simulator labels synthetic estimates. If estimates are unavailable the bot can still open directions. Alternative links use points along distinct stretches where possible. Maps may show them as stops, ignore them or recalculate. “Auto route” opens just the endpoints. Check the preview before leaving.

## Try onboarding

Start PostgreSQL as described below. When upgrading, install the updated lockfile and migrate both databases. The console bot runs independently of FastAPI.

```powershell
$env:PYTHONPATH = "$PWD\src"
.venv\Scripts\python -m pip install -r requirements.lock
.venv\Scripts\alembic upgrade head
$env:COMMUTE_DB_NAME = "commute_test"
try { .venv\Scripts\alembic upgrade head } finally { Remove-Item Env:COMMUTE_DB_NAME }
.venv\Scripts\python scripts/bot.py
```

Enter one line per prompt. The bundled locations are synthetic. Use sample data only.

```text
/start
Sample Home
Yes
Sample Office
Yes
08:30
18:00
Car
Weekdays
09:30
Asia/Kolkata
/settings
```

Use Skip instead of an arrival time, or enter working days like Mon, Wed, Fri. Type /quit to exit the simulator. Restart it and use /start to resume. The simulator uses one persistent demo profile in commute_test.

After setup, try /edit morning, /edit home or /edit buffer. Use /cancel to abandon an edit. /help lists commands.

See [optional Telegram setup](API_INTEGRATIONS.md) for live polling.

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
