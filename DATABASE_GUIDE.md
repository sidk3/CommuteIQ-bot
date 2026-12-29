# How CommuteIQ talks to PostgreSQL

If you change the morning departure in Telegram, only your settings row should change. If the application needs to store a new setting for everyone, the database structure may need to change too. Those two operations use different tools.

## Following one request

1. Telegram forwards the update to FastAPI on Vercel. The bot verifies access and looks up the commuter using the sender's Telegram ID.
2. [SQLAlchemy's ORM](https://docs.sqlalchemy.org/en/20/orm/quickstart.html) maps the Python class `Preference` to the table `commute_preference`. One instance represents one row. Its `user_id` is both a primary key and a foreign key to `commuter.id`. This gives each commuter at most one preference row. The internal key is distinct from their Telegram ID.
3. SQLAlchemy's session tracks changes. Its PostgreSQL dialect renders SQL for PostgreSQL. The [Psycopg 3 driver](https://docs.sqlalchemy.org/en/20/dialects/postgresql.html#module-sqlalchemy.dialects.postgresql.psycopg) talks to the server, sends parameters separately from SQL and converts database values into Python types. A PostgreSQL `time` comes back as a Python `datetime.time`.
4. PostgreSQL runs queries, checks constraints, maintains indexes and stores committed data. Development uses local PostgreSQL. Production uses Neon over a verified TLS connection.

For example, here is a simplified change to an existing commuter's morning notice period, assuming an authenticated internal user ID and an async session factory.

```python
async with sessions.begin() as session:
    preference = await session.get(Preference, user_id)
    if preference is not None:
        preference.morning_lead = 3
```

The lookup normally runs a SELECT. If the value changes, the session flushes an UPDATE like the one below before committing. An exception exiting the block rolls the transaction back.

```sql
UPDATE commute_preference
SET morning_lead = :minutes
WHERE user_id = :user_id;
```

The placeholders stand for bound values. The ORM handles repetitive work and transaction state. You can also write SQL directly using a driver. In either case, the database enforces the rule that the lead must be between 1 and 180 minutes.

## Changing the schema safely

A schema describes tables, columns, types, relationships, constraints and indexes. A migration is a versioned change to that structure or its existing data. Moving the project from a laptop to Neon involved copying data as well. Routine migrations can run in the same database without moving it.

[Alembic](https://alembic.sqlalchemy.org/en/latest/tutorial.html) reads the current revision from `alembic_version`. Each migration points back to its predecessor with `down_revision`. Running `alembic upgrade head` follows that chain and executes pending `upgrade()` functions. Editing the Python model alone leaves existing PostgreSQL tables untouched.

| Revision | What happened | Why |
| --- | --- | --- |
| [0008](migrations/versions/0008_briefing_defaults.py) | Set both defaults to 3 minutes, update existing 30-minute values, enforce the allowed range and temporarily default the old location label. | Defaults only affect future inserts that omit the field. The separate update changed existing users too. Old and new code could run during deployment. |
| [0009](migrations/versions/0009_trim_profile.py) | Drop three unused columns and index only pending notifications by scheduled time. | The new code no longer needs those fields. Completed deliveries stay in the ledger without adding entries to the pending index. |

For a future change, compare [the models](src/commute/database.py) with the [schema history](DATABASE_SCHEMA.md), generate a candidate revision, review it and test on a disposable database with representative rows. Autogeneration cannot infer which existing preferences should change. Back up before deploying and follow the [rollout steps](DEPLOYMENT.md). A downgrade can recreate dropped columns, but only the backup preserves the old contents.
