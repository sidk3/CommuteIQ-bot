"""Create a private PostgreSQL archive and check it before publishing."""

import logging
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from commute.config import Settings

ROOT = Path(__file__).resolve().parents[2]


def backup(daily: bool = False) -> Path:
    settings = Settings()
    if settings.db_name != "commute_dev" or not settings.db_password.get_secret_value():
        raise SystemExit("Development database configuration required")
    folder = ROOT / ".local" / "backups"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")
    target = folder / (f"daily-{stamp[:8]}.dump" if daily else f"commute-{stamp}.dump")
    if daily and target.is_file():
        return target
    partial = folder / f"{stamp}.dump.partial"
    binary = Path(
        os.environ.get(
            "PG_BIN", r"C:\Program Files\PostgreSQL\18\bin" if os.name == "nt" else "/usr/bin"
        )
    )
    env = dict(os.environ, PGPASSWORD=settings.db_password.get_secret_value())
    with partial.open("xb") as out:
        subprocess.run(
            [
                str(binary / "pg_dump"),
                "--no-password",
                "-Fc",
                "--no-owner",
                "--no-acl",
                "-h",
                settings.db_host,
                "-p",
                str(settings.db_port),
                "-U",
                settings.db_user,
                settings.db_name,
            ],
            check=True,
            stdout=out,
            env=env,
        )
    subprocess.run(
        [str(binary / "pg_restore"), "--list", str(partial)], check=True, stdout=subprocess.DEVNULL
    )
    partial.rename(target)
    if daily:
        for old in sorted(folder.glob("daily-????????.dump"))[:-7]:
            if old.stem[6:].isdigit() and not old.is_symlink():
                old.unlink()
    return target


def daily_backup() -> None:
    try:
        backup(daily=True)
    except Exception as exc:
        logging.getLogger(__name__).warning(
            '{"event":"backup_failed","type":"%s"}', type(exc).__name__
        )


if __name__ == "__main__":
    print(backup().name)
