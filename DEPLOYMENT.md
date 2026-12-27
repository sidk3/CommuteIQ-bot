# Local deployment only

Use the [Windows instructions](README.md) by default. The native instance on 55432 is independent of the existing Windows service on 5432. The launchers use a selector event loop for async psycopg on Windows. Install requirements.lock and apply migration 0004 before running the updated worker.

Run one [live polling worker](API_INTEGRATIONS.md) per token. It owns APScheduler and logs menu_verified and scheduler_started on successful startup. FastAPI and the offline simulator do not own scheduled jobs. After a reboot, restart PostgreSQL and scripts/bot.py --live. No system startup service is installed. A five-minute catch-up window ends at departure if earlier.

## Optional Docker Compose database

On a fresh checkout with Docker running, prepare .env from .env.example instead of running local_db.py init. Set COMMUTE_DB_PORT=5433, a unique COMMUTE_DB_PASSWORD and a separate random COMMUTE_ADMIN_PASSWORD. Run docker compose config --quiet then docker compose up -d --wait. Apply both migrations and start the application as in README, skipping native cluster commands. The image runs scripts/bootstrap.sql only on first initialization. Changing .env later does not rotate stored passwords.

Use docker compose down to stop while preserving the named volume. Avoid printing expanded configuration containing secrets. Compose syntax was checked locally. Container startup remains unverified.
