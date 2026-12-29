# Local operation and optional host

Use the [Windows instructions](README.md) by default. The native instance on 55432 is independent of the existing Windows service on 5432. The launchers use a selector event loop for async psycopg on Windows. Install requirements.lock and apply migration 0009 before running the updated worker. Keep polling disabled for any token served by a webhook.

## Free hosting

Use a personal [Vercel Hobby](https://vercel.com/new) workspace, [Neon Free](https://console.neon.tech/) and [cron-job.org](https://console.cron-job.org/). Stay on free plans and skip all trials and upgrades. Review [costs](COST_ESTIMATE.md) and [data handling](PRIVACY.md) before moving the private database. No laptop process is required after cutover.

1. Link a dedicated empty Neon PostgreSQL 18 database using [Neon's existing-project workflow](https://neon.com/get-started/prompt.md). Use the production branch. The preparation command reads DATABASE_URL_UNPOOLED from .env when NEON_BRANCH is production. An explicit COMMUTE_HOSTED_URL containing a direct PostgreSQL URI takes precedence. Keep local COMMUTE_DB_* unchanged. Use the smallest compute size available. The app uses [verified TLS](https://neon.com/docs/connect/connect-securely) and short-lived connections. Neon CLI tooling uses npm and neon.ts only during administration. The bot itself remains Python. The selected database is in Oregon, so vercel.json selects the matching pdx1 region. Revisit this if the database moves.
2. From the README PowerShell environment run `.venv\Scripts\python -m commute.cutover prepare`. This writes a new, private .local/vercel.env with two independent secrets, provider settings and limits. It refuses to overwrite an existing export. Keep it private for subsequent commands. Local tests and polling ignore the hosted URI.
3. Deploy develop using the CLI instructions below or connect the GitHub repository through the [FastAPI preset](https://vercel.com/docs/frameworks/backend/fastapi) and set the [production branch](https://vercel.com/docs/git#production-branch) to develop. Keep credentials in **Production only**. Keep Vercel system variables enabled. Use the stable project HTTPS origin. Preview routes are disabled. The public homepage and /health/live verify application liveness without database or external calls. The separate authenticated /health/ready checks the database revision.
4. Prepare two disabled cron-job.org jobs. Use POST to `https://PROJECT.vercel.app/briefings` with custom header `Authorization` set to `Bearer <COMMUTE_CRON_SECRET value>`. Disable response saving and redirects where available. Use Asia/Kolkata with `26-39 8 * * 1-5` and `56-59 17 * * 1-5`. Start one minute early to allow for cold starts. The app evaluates due times independently for each commuter. Keep the scheduler windows aligned with working days, departures, lead times and requested reminders. Avoid 24-hour polling.
5. Once deployment succeeds, stop the local live worker outside a commute window. Run `.venv\Scripts\python -m commute.cutover copy`. It creates a backup, checks the owner and revision, migrates an empty target, copies the profiles, approvals, notifications and usage ledger in one target transaction, verifies row counts and resets sequences. It refuses an occupied target. Keep only one active database for usage enforcement.
6. Run `.venv\Scripts\python -m commute.cutover enable --origin https://PROJECT.vercel.app` with the real production origin. It checks authenticated readiness and webhook rejection of malformed data, verifies the menu, sets one Telegram delivery connection, preserves queued updates and reads back the webhook. Enable both jobs. Expect HTTP 204. Test /settings, /usage and a single route, then verify the next scheduled message. The reminder button only appears when more than ten minutes remain before departure. Check the free dashboards regularly. Cold starts or a timeout can delay delivery.

### CLI deployment

For a Vercel project linked from a checkout of develop, check the team and project before uploading. Run `vercel deploy --dry --prod` and check that .env files, .neon, .local and node_modules are excluded. After approval, set secrets once with `vercel env set --file .local/vercel.env --type secret --environment production` and run `vercel deploy --prod`. Use the stable production alias for the webhook. A CLI link alone does not deploy Git pushes. Run a new deployment after a reviewed change unless Git integration is configured. Do not run the Vercel deployment from an untrusted checkout.

### Maintenance and recovery

For the upgrade from 0007, back up first, then use `python -m commute.cutover upgrade --revision 0008`, deploy the new code, verify the homepage, then run `python -m commute.cutover upgrade` to finish 0009. The revision check expects the final schema. Do not deploy the old code against 0009 without first restoring compatible columns. During a fresh cutover, enable both scheduler jobs after webhook activation.

Future pushes to develop can deploy automatically once linked. Back up production before schema changes. Run `.venv\Scripts\python -m commute.cutover upgrade` against the saved production configuration for compatible future migrations. Refresh the Telegram menu with enable if commands change. Hosted execution has no local daily backup worker. Neon Free has a limited restore window. Keep independent encrypted offsite backups using a direct pg_dump connection and verify restoration to an isolated database.

To revert, disable the cron job and run `.venv\Scripts\python -m commute.cutover disable --origin https://PROJECT.vercel.app`. Confirm deletion before restarting polling. If activation failed, check webhook state before resuming. If hosted data has changed, restore a current hosted archive to a fresh local database and verify usage, notifications and profiles first. Never start from stale counters. If the hosted database is unreachable, repair access before using the metered cutover commands. Do not run a poller alongside a webhook.

## Local polling

Run one [live polling worker](API_INTEGRATIONS.md) per token. It owns APScheduler and logs menu_verified and scheduler_started on successful startup. FastAPI and the offline simulator do not own scheduled jobs. After a reboot, restart PostgreSQL and scripts/bot.py --live. No system startup service is installed. A five-minute catch-up window ends at departure if earlier.

## Optional Docker Compose database

On a fresh checkout with Docker running, prepare .env from .env.example instead of running local_db.py init. Set COMMUTE_DB_PORT=5433, a unique COMMUTE_DB_PASSWORD and a separate random COMMUTE_ADMIN_PASSWORD. Run docker compose config --quiet then docker compose up -d --wait. Apply both migrations and start the application as in README, skipping native cluster commands. The image runs scripts/bootstrap.sql only on first initialization. Changing .env later does not rotate stored passwords.

Use docker compose down to stop while preserving the named volume. Avoid printing expanded configuration containing secrets. Compose syntax was checked locally. Container startup remains unverified.

## Backups

From the README environment, run `.venv\Scripts\python -m commute.backup` to create a PostgreSQL archive. The live worker also checks hourly and at startup for a daily backup, retaining seven daily archives. Manual archives remain until removed by the operator. Backups in .local/backups are private and unencrypted. Store any off-machine copy securely. Same-disk backups cannot protect against disk loss.

## Dedicated Linux host with Docker Compose

This optional path needs a running host and Git access. It exposes no database or HTTP ports. Use a dedicated checkout of develop. Create a private .env there with Telegram, Google and owner settings, a unique database password and a separate COMMUTE_ADMIN_PASSWORD. Set the host firewall and any Google key IP restrictions appropriately. Validate with `docker compose -f compose.host.yaml config --quiet`. Do not run two pollers for the same bot.

1. Build with `docker compose -f compose.host.yaml build worker` and start only PostgreSQL with `docker compose -f compose.host.yaml up -d --wait db`.
2. Stop the old worker. Create a final manual backup. Transfer it securely to the host outside Git. For a fresh, empty database, restore using `docker compose -f compose.host.yaml exec -T db pg_restore --exit-on-error --no-owner --no-acl -U commute -d commute_dev < /private/path/backup.dump`. Verify profiles and request counts before cutover.
3. Run `docker compose -f compose.host.yaml up -d`. The worker applies migrations and starts polling. Inspect startup events and /usage. Enable Docker at boot. The unless-stopped policy restarts containers after failures. If startup fails, stop the hosted worker before returning to the local one.
4. From the host, run `sh scripts/update-host.sh` to pull reviewed develop changes from GitHub, build, back up and deploy. This command is independent of the laptop. Compose configuration and shell syntax were checked, but the Docker engine was unavailable for a container smoke test.
