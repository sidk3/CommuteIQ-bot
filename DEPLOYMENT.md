# Local operation and optional host

Use the [Windows instructions](README.md) by default. The native instance on 55432 is independent of the existing Windows service on 5432. The launchers use a selector event loop for async psycopg on Windows. Install requirements.lock and apply migration 0005 before running the updated worker.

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
