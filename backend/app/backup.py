"""SQLite backups.

    python -m app.backup loop            # backup service: one backup a day, forever
    python -m app.backup once            # take one backup now
    python -m app.backup pre-migration   # backend start-up: snapshot before a schema change

Uses SQLite's online backup API, which is safe while the app is writing (a
plain file copy of a WAL-mode database is not). Each backup is written to a
temporary file, integrity-checked, then renamed; old backups are pruned only
after a new one has succeeded, so a run of failures can never empty the folder.
"""

import logging
import os
import sqlite3
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

logger = logging.getLogger("nesto.backup")

DAY = 24 * 60 * 60
RETRY_AFTER_FAILURE = 10 * 60
PRE_MIGRATION_KEEP = 3


def database_path(database_url: str) -> Path | None:
    """File path of a SQLite URL (sqlite+aiosqlite:///./data/nesto.db); None for anything else."""
    if not database_url.startswith("sqlite") or ":///" not in database_url:
        return None
    path = database_url.split(":///", 1)[1].split("?", 1)[0]
    if not path or path == ":memory:":
        return None
    return Path(path)


def create_backup(db_path: Path, dest_dir: Path, prefix: str = "nesto") -> Path:
    """Write a verified copy of the database into dest_dir and return its path."""
    if not db_path.exists():
        raise FileNotFoundError(f"Database not found: {db_path}")
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    final = dest_dir / f"{prefix}-{stamp}.db"
    tmp = dest_dir / f".{prefix}-{stamp}.tmp"
    try:
        source = sqlite3.connect(db_path, timeout=30)
        try:
            target = sqlite3.connect(tmp)
            try:
                source.backup(target)
                result = target.execute("PRAGMA integrity_check").fetchone()
                if not result or result[0] != "ok":
                    raise RuntimeError(f"Backup failed its integrity check: {result}")
            finally:
                target.close()
        finally:
            source.close()
        os.replace(tmp, final)
    finally:
        tmp.unlink(missing_ok=True)
    return final


def prune(dest_dir: Path, prefix: str = "nesto", retention_days: int | None = 7, keep: int | None = None) -> list[Path]:
    """Delete old backups. Never deletes the newest one."""
    backups = sorted(dest_dir.glob(f"{prefix}-*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    doomed: list[Path] = []
    if keep is not None:
        doomed = backups[max(keep, 1):]
    elif retention_days is not None:
        cutoff = (datetime.now() - timedelta(days=retention_days)).timestamp()
        doomed = [p for p in backups[1:] if p.stat().st_mtime < cutoff]
    for path in doomed:
        path.unlink(missing_ok=True)
    return doomed


def backup_and_prune(db_path: Path, dest_dir: Path, retention_days: int = 7) -> Path:
    path = create_backup(db_path, dest_dir)
    removed = prune(dest_dir, retention_days=retention_days)
    logger.info("Backup written: %s (%d bytes), %d old backup(s) removed",
                path.name, path.stat().st_size, len(removed))
    return path


def _latest_age_seconds(dest_dir: Path, prefix: str = "nesto") -> float | None:
    backups = list(dest_dir.glob(f"{prefix}-*.db"))
    if not backups:
        return None
    return time.time() - max(p.stat().st_mtime for p in backups)


def run_loop(db_path: Path, dest_dir: Path, retention_days: int = 7) -> None:
    """Take a backup whenever the newest one is more than a day old."""
    logger.info("Backup service started: %s -> %s (keeping %d days)", db_path, dest_dir, retention_days)
    while True:
        age = _latest_age_seconds(dest_dir) if dest_dir.exists() else None
        if age is not None and age < DAY:
            time.sleep(min(DAY - age, 60 * 60))
            continue
        try:
            backup_and_prune(db_path, dest_dir, retention_days)
        except Exception:
            logger.exception("BACKUP FAILED; existing backups were left untouched, retrying in 10 minutes")
            time.sleep(RETRY_AFTER_FAILURE)


def _pending_migration(db_path: Path) -> bool:
    """True when the database exists and is not at the newest schema revision."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    root = Path(__file__).resolve().parent.parent
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "alembic"))
    heads = set(ScriptDirectory.from_config(cfg).get_heads())
    conn = sqlite3.connect(db_path, timeout=30)
    try:
        rows = conn.execute("SELECT version_num FROM alembic_version").fetchall()
    except sqlite3.OperationalError:
        return False  # brand-new database: nothing to protect yet
    finally:
        conn.close()
    return {r[0] for r in rows} != heads


def pre_migration_backup(db_path: Path) -> Path | None:
    """Snapshot the database next to itself if a migration is about to run."""
    if not db_path.exists() or not _pending_migration(db_path):
        return None
    dest = db_path.parent / "pre-migration"
    path = create_backup(db_path, dest, prefix="pre-migration")
    prune(dest, prefix="pre-migration", keep=PRE_MIGRATION_KEEP)
    logger.info("Schema change pending: database snapshot saved to %s", path)
    return path


def main(argv: list[str]) -> int:
    from app.logging_config import configure_logging

    configure_logging()
    command = argv[1] if len(argv) > 1 else "once"
    db_url = os.environ.get("DATABASE_URL", "sqlite+aiosqlite:///./data/nesto.db")
    db_path = database_path(db_url)
    if db_path is None:
        logger.error("DATABASE_URL is not a SQLite file; nothing to back up")
        return 1
    dest = Path(os.environ.get("BACKUP_DIR", "./backups"))
    retention = int(os.environ.get("BACKUP_RETENTION_DAYS", "7"))

    if command == "pre-migration":
        try:
            pre_migration_backup(db_path)
        except Exception:
            # Refuse to migrate without a snapshot: the container restarts and retries
            logger.exception("Could not snapshot the database before migrating")
            return 1
        return 0
    if command == "loop":
        run_loop(db_path, dest, retention)
        return 0
    if command == "once":
        backup_and_prune(db_path, dest, retention)
        return 0
    logger.error("Unknown command %r (expected: loop, once, pre-migration)", command)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
