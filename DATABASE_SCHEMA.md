# Local schema

Revision 0001 creates api_attempt with a bigint primary key, operation (provider and action), timezone-aware start, outcome and nullable latency in milliseconds. The operation/start index supports budget checks. Alembic tracks the revision in alembic_version.

The gateway serializes reservations for each operation via a transaction-level PostgreSQL advisory lock. Reserved, failed and successful attempts consume quota. Denied rows do not. A process crash may leave a reserved row, which conservatively counts. Do not purge current budget windows.

Run alembic from the project root using the virtual environment. For future changes import models in migrations/env.py, generate a revision with alembic revision --autogenerate, review SQL and downgrade behavior, update the readiness revision in main.py and verify against commute_test before development. Downgrading 0001 drops the usage ledger. Never do this against an active budget.
