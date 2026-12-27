# Local diagnostics

- If slash suggestions are missing, reopen the private Telegram chat and type /. Check for menu_verified in the live worker log. Menu registration is separate from the simulator.
- For a missing briefing, check /settings, working days, local time zone, PostgreSQL, worker uptime and scheduler_started. The catch-up window lasts five minutes at most. A sleeping computer cannot send notifications. Inspect notification status before any manual resend. A sending or unconfirmed row can mean Telegram received the message.

- If Python cannot import commute, run from the project root and set the PowerShell PYTHONPATH shown in README. Use the virtual environment executables.
- If PostgreSQL is down after reboot, run scripts/local_db.py status and then start under the Windows account that initialized it. Inspect .local/postgres.log privately. Do not run init again.
- For HTTP 503, confirm the project port, database name and local password configuration. Check alembic current and apply upgrade head to the intended project database. Liveness can succeed while readiness fails.
- For Windows event loop errors, use scripts/serve.py. The default Windows event loop may be incompatible with async psycopg.
- If tests fail on missing tables, migrate commute_test separately. Use pytest -rs to see any skipped integration checks.
- Docker engine errors do not block the native path. No daemon is needed for local development.
