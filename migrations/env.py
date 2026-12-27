from alembic import context
from sqlalchemy import create_engine

from commute.config import Settings
from commute.database import Base

settings = Settings()
if not settings.db_password.get_secret_value():
    raise RuntimeError("Set COMMUTE_DB_PASSWORD before migrating")
engine = create_engine(settings.url(), hide_parameters=True)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
