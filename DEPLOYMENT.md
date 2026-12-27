# Local deployment only

Use the [Windows instructions](README.md) by default. The native instance on 55432 is independent of the existing Windows service on 5432. The launchers use a selector event loop for async psycopg on Windows. Optional [Telegram polling](API_INTEGRATIONS.md) runs separately with one worker per token. No scheduler or webhook is running. Scheduling belongs to Milestone 4 and production deployment to Milestone 10.

## Optional Docker Compose database

On a fresh checkout with Docker running, prepare .env from .env.example instead of running local_db.py init. Set COMMUTE_DB_PORT=5433, a unique COMMUTE_DB_PASSWORD and a separate random COMMUTE_ADMIN_PASSWORD. Run docker compose config --quiet then docker compose up -d --wait. Apply both migrations and start the application as in README, skipping native cluster commands. The image runs scripts/bootstrap.sql only on first initialization. Changing .env later does not rotate stored passwords.

Use docker compose down to stop while preserving the named volume. Avoid printing expanded configuration containing secrets. Compose syntax was checked locally. Container startup remains unverified.
