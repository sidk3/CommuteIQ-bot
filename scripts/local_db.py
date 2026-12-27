"""Manage only this checkout's private PostgreSQL cluster."""

import argparse
import os
import secrets
import subprocess
from pathlib import Path

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
DATA = LOCAL / "pgdata"
BIN = Path(os.environ.get("PG_BIN", r"C:\Program Files\PostgreSQL\18\bin"))
PORT = 55432


def run(tool: str, *args: str) -> None:
    subprocess.run([str(BIN / f"{tool}.exe"), "-D", str(DATA), *args], check=True)


def start() -> None:
    run("pg_ctl", "-l", str(LOCAL / "postgres.log"), "-w", "start")


def init() -> None:
    env = ROOT / ".env"
    if env.exists() or LOCAL.exists():
        raise SystemExit("Refusing to overwrite .env or .local")
    LOCAL.mkdir(mode=0o700)
    password = secrets.token_hex(32)
    admin = secrets.token_hex(32)
    key = LOCAL / "admin.secret"
    key.write_text(admin + "\n", encoding="ascii")
    run(
        "initdb",
        "-U",
        "commute_admin",
        "-A",
        "scram-sha-256",
        "--pwfile",
        str(key),
        "-E",
        "UTF8",
        "--locale=C",
    )
    with (DATA / "postgresql.conf").open("a", encoding="ascii") as config:
        config.write(f"\nlisten_addresses = '127.0.0.1'\nport = {PORT}\n")
    start()
    with psycopg.connect(
        host="127.0.0.1",
        port=PORT,
        user="commute_admin",
        password=admin,
        dbname="postgres",
        autocommit=True,
    ) as conn:
        conn.execute(sql.SQL("CREATE ROLE commute LOGIN PASSWORD {}").format(sql.Literal(password)))
        for name in ("commute_dev", "commute_test"):
            conn.execute(sql.SQL("CREATE DATABASE {} OWNER commute").format(sql.Identifier(name)))
    with env.open("x", encoding="ascii") as file:
        file.write(f"COMMUTE_DB_PASSWORD={password}\nCOMMUTE_DB_PORT={PORT}\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["init", "start", "stop", "status"])
    action = parser.parse_args().action
    if action == "init":
        init()
    elif action == "start":
        start()
    else:
        run("pg_ctl", action)
