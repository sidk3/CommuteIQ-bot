FROM postgres:18-trixie
RUN apt-get update && apt-get install -y --no-install-recommends python3-venv ca-certificates \
    && apt-get clean && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.lock .
RUN python3 -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir -r requirements.lock \
    && mkdir -p /app/.local/backups && chown -R postgres:postgres /app/.local
ENV PATH="/opt/venv/bin:${PATH}" PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1 PG_BIN=/usr/lib/postgresql/18/bin
COPY alembic.ini .
COPY migrations migrations
COPY src/commute src/commute
COPY scripts/bot.py scripts/routes.py scripts/
USER postgres
ENTRYPOINT []
CMD ["sh","-ec","alembic upgrade head && exec python scripts/bot.py --live"]
