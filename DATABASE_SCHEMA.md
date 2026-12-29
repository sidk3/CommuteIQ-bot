# PostgreSQL schema

See [How CommuteIQ talks to PostgreSQL](DATABASE_GUIDE.md) for an explanation of the ORM, driver and migrations.

Revision 0009 removes the unused commuter.created_at, commuter.updated_at and location.display_name fields. The pending-notification index only includes rows awaiting delivery. Restoring the exact old column contents requires the pre-upgrade backup.

Revision 0008 changes both lead defaults from 30 to 3 minutes, updates each existing 30-minute value and preserves other selections. Checks enforce 1–180 minutes. A temporary location label default allows old and new app versions to coexist during rollout. A downgrade restores the old defaults and leaves per-user choices in place.

Revision 0007 adds commute_preference.holiday_policy, defaulting to national. Other supported preferences are telangana and notify. Calendars and venue notices are versioned JSON files. No Google route geometry is retained.

Revision 0006 adds webhook_receipt. The Telegram update ID is the primary key. A timestamp allows cleanup of entries older than 48 hours when another update arrives. No messages or coordinates are stored here. Polling does not use this table.

Revision 0005 adds approved Telegram IDs and nullable internal user and SKU fields to api_attempt. The owner is held in configuration. A single operation-level transaction lock protects both personal and shared reservations. Unknown historical SKUs count against both shared ceilings. On the original single-user installation, previously known two-wheeler checks were attributed to the owner during cutover.

Revision 0004 adds morning_lead and evening_lead in minutes to commute_preference. Both default to 30. The enabled flag controls automatic delivery. The notification table records the local commute date, UTC due and departure instants, delivery status and sent timestamp. A unique constraint permits one briefing and one optional reminder per user, direction and departure date. The due index supports pending job recovery. No message bodies are stored. Downgrading removes this ledger and both lead times.

Revision 0003 adds two nullable timestamps on commuter for the last office-bound and home-bound route attempts. They prevent repeated checks across restarts. No Google route content is persisted. The existing api_attempt ledger tracks google.computeRoutes.

Revision 0002 adds commuter, location and commute_preference. The unique Telegram ID identifies each commuter. A row lock serializes changes. The pending JSON field holds one candidate during confirmation. Confirmed locations are keyed by commuter and kind. Preference times are local wall times in the saved IANA zone. Working days run from Monday (0) to Sunday (6). The default buffer is 10 minutes. Fields may be empty during setup. Both dependent tables cascade on commuter deletion. Downgrading to 0001 removes all profiles.

Revision 0001 creates api_attempt with a bigint primary key, operation (provider and action), timezone-aware start, outcome and nullable latency in milliseconds. The operation/start index supports budget checks. Alembic tracks the revision in alembic_version.

The gateway serializes reservations for each operation via a transaction-level PostgreSQL advisory lock. Reserved, failed and successful attempts consume quota. Denied rows do not. A process crash may leave a reserved row, which conservatively counts. Do not purge current budget windows.

Run alembic from the project root using the virtual environment. For future changes import models in migrations/env.py, generate a revision with alembic revision --autogenerate, review SQL and downgrade behavior, update the readiness revision in main.py and verify against commute_test before development. Downgrading 0001 drops the usage ledger. Never do this against an active budget.
