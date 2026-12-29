# Smart Commute Assistant architecture

Milestone 5 uses cached HolidayProvider and EventProvider implementations for the Hyderabad deployment. The scheduler checks holiday eligibility before queueing and again before delivery. RouteCommands applies the same policy to /today. Route geometry is used in memory to evaluate reported restrictions, then build Google Maps buttons in the same order as the descriptions. A closure takes priority over ETA only under the documented [notice rules](API_INTEGRATIONS.md#local-notices). The deployed scheduler invokes the same briefing logic via an authenticated HTTP request.

Milestone 4 uses an APScheduler tick every 30 seconds and on live worker startup. It checks the local departure date and the following date for leads crossing midnight. Lead times are subtracted in UTC. A nonexistent local departure is skipped and a repeated departure uses its first occurrence. A paused or incomplete profile is excluded. Edits retain previously confirmed values until saved.

PostgreSQL serializes concurrent preparation with a row lock. Pending work is recoverable for five minutes after the scheduled alert, ending at departure if earlier. The worker commits sending before contacting Telegram, then records sent or unconfirmed. A crash during sending can lose a message. This deliberate trade-off avoids duplicate sends.

Milestone 3 routes private commands through RouteCommands. It checks the saved profile and reserves the direction cooldown under a row lock. After commit, the injected provider fetches alternatives and normalizes them into Route values. Ranking uses duration first and distance only for ties. GoogleRoutes uses the shared database gateway. SampleRoutes is limited to offline development.

Milestone 2 adds a separate bot process. scripts/bot.py injects a local geocoder and PostgreSQL-backed onboarding service into aiogram. The simulator and live worker share dispatcher logic. The live worker alone calls Telegram through the usage gateway. Incoming private messages update state in a transaction before any reply is sent.

Milestone 1 implements the FastAPI entry point, settings, SQLAlchemy database and usage gateway in src/commute. The layout below describes future layers as they become necessary. See [README](README.md) for the current run commands.

Use one Python application and local PostgreSQL. Start with a single scheduler owner. Keep FastAPI for health and administration, aiogram for conversation, and APScheduler for due work. All three invoke the same application services. Inject adapters at startup using Pydantic settings. No cloud hosting, Redis, Celery, PostGIS or AI service is needed initially.

## Proposed layout

    src/commute/
      main.py           startup and dependency wiring
      config.py         validated settings and offline defaults
      domain/           preferences, routes, events, history and ranking rules
      application/      onboarding, briefings, recommendations and provider protocols
      interfaces/       FastAPI, Telegram handlers and scheduled entry points
      providers/        fixtures, local datasets and optional external adapters
      infrastructure/   SQLAlchemy repositories, usage ledger, cache and logging
    migrations/         Alembic revisions
    data/               sourced public data and clearly labelled sample records
    tests/              unit, integration and offline fixtures
    pyproject.toml
    compose.yaml
    .env.example

## Local operation

Prefer the installed PostgreSQL service with a dedicated non-superuser role and separate development and test databases. Use SQLAlchemy 2 async sessions and Alembic. Keep Compose optional on a different host port such as 5433 with its own volume. Never migrate an unrelated database. Use an ignored local .env and placeholder examples only.

Offline mode accepts simulated Telegram updates, captures outgoing messages locally and returns explicitly labelled sample responses. No external requests even if keys are present. In live mode a failed optional provider yields an unavailable status or a permitted, dated fallback. Never substitute synthetic facts into a real briefing.

## Data flow and reliability

1. Resolve Telegram identity to an internal user. Persist onboarding progress, confirmed locations, preferences and IANA time zone. Default suggestion for Hyderabad is Asia/Kolkata. Scope all private reads and writes by user.
2. Calculate schedule windows in local time, persist instants in UTC and reconstruct due work on restart. Reserve a unique notification key per user, direction, type and scheduled occurrence before sending. Record ambiguous delivery for reconciliation and avoid blind retries.
3. Fetch through replaceable routing, geocoding, holiday, event, weather, calendar and notification interfaces. Normalise source, observation time and availability. Apply the [usage policy](COST_ESTIMATE.md) to every external attempt including SDK calls.
4. Rank returned routes and departure candidates with reasons. Separate live estimates, historical summaries and predictions. Require sourced, relevant events. Store user-reported durations separately from provider data. Default to no provider content retention without documented permission.
5. Keep encrypted OAuth credentials separate from application logs and aggregate usage. Redact tokens, addresses, coordinates, calendar content and request URLs. Plan export, deletion and expiry for private records.

## Credentials by stage

No external credentials for development. Foundation needs local database access. Real Telegram requires a [BotFather token](https://core.telegram.org/bots/faq). Production Google routing or geocoding would require restricted credentials and approved billing. Optional Calendar needs an OAuth client, consent, minimum read scopes and a separately managed encryption key. Local holidays, curated events and sample weather require no keys. Recheck official documentation before implementing each adapter.
