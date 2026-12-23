import os
import sqlite3
import time
from pathlib import Path

import pytest

from app.backup import (
    create_backup,
    database_path,
    pre_migration_backup,
    prune,
    backup_and_prune,
)


def _make_db(path: Path, rows: int = 3) -> None:
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT)")
    conn.executemany("INSERT INTO notes (body) VALUES (?)", [(f"n{i}",) for i in range(rows)])
    conn.commit()
    conn.close()


def _age(path: Path, days: float) -> None:
    then = time.time() - days * 86400
    os.utime(path, (then, then))


def test_database_path():
    assert database_path("sqlite+aiosqlite:///./data/nesto.db") == Path("./data/nesto.db")
    assert database_path("sqlite+aiosqlite:////app/data/nesto.db") == Path("/app/data/nesto.db")
    assert database_path("sqlite+aiosqlite:///:memory:") is None
    assert database_path("postgresql://x/y") is None


def test_backup_is_a_readable_copy(tmp_path):
    db = tmp_path / "nesto.db"
    _make_db(db)
    out = create_backup(db, tmp_path / "backups")
    assert out.name.startswith("nesto-") and out.suffix == ".db"
    assert sqlite3.connect(out).execute("SELECT count(*) FROM notes").fetchone()[0] == 3
    assert not list((tmp_path / "backups").glob(".*tmp"))


def test_backup_works_while_a_writer_holds_the_database_open(tmp_path):
    db = tmp_path / "nesto.db"
    _make_db(db)
    writer = sqlite3.connect(db)
    writer.execute("INSERT INTO notes (body) VALUES ('uncommitted')")  # open write transaction
    out = create_backup(db, tmp_path / "backups")
    writer.rollback()
    writer.close()
    assert sqlite3.connect(out).execute("SELECT count(*) FROM notes").fetchone()[0] == 3


def test_failed_backup_leaves_existing_backups_alone(tmp_path):
    dest = tmp_path / "backups"
    dest.mkdir()
    old = dest / "nesto-20200101-000000.db"
    old.write_bytes(b"x")
    _age(old, 30)
    with pytest.raises(FileNotFoundError):
        backup_and_prune(tmp_path / "missing.db", dest)
    assert old.exists()
    assert not list(dest.glob(".*tmp"))


def test_prune_by_age_never_removes_the_newest(tmp_path):
    for name, days in [("nesto-a.db", 30), ("nesto-b.db", 10), ("nesto-c.db", 2)]:
        (tmp_path / name).write_bytes(b"x")
        _age(tmp_path / name, days)
    prune(tmp_path, retention_days=7)
    assert sorted(p.name for p in tmp_path.glob("*.db")) == ["nesto-c.db"]

    # even if every backup is old (e.g. backups were failing for weeks)
    _age(tmp_path / "nesto-c.db", 40)
    prune(tmp_path, retention_days=7)
    assert (tmp_path / "nesto-c.db").exists()


def test_prune_keep_count(tmp_path):
    for i in range(5):
        p = tmp_path / f"pre-migration-{i}.db"
        p.write_bytes(b"x")
        _age(p, 5 - i)
    prune(tmp_path, prefix="pre-migration", keep=3)
    assert sorted(p.name for p in tmp_path.glob("*.db")) == [f"pre-migration-{i}.db" for i in (2, 3, 4)]


def test_pre_migration_backup_only_when_schema_is_behind(tmp_path):
    db = tmp_path / "nesto.db"
    assert pre_migration_backup(db) is None  # no database yet

    _make_db(db)
    assert pre_migration_backup(db) is None  # not an alembic-managed database yet

    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE alembic_version (version_num TEXT)")
    conn.execute("INSERT INTO alembic_version VALUES ('abf3d9fccb6b')")  # an old revision
    conn.commit()
    conn.close()
    snapshot = pre_migration_backup(db)
    assert snapshot is not None and snapshot.parent == tmp_path / "pre-migration"

    from alembic.config import Config
    from alembic.script import ScriptDirectory

    root = Path(__file__).resolve().parent.parent
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "alembic"))
    head = ScriptDirectory.from_config(cfg).get_current_head()
    conn = sqlite3.connect(db)
    conn.execute("UPDATE alembic_version SET version_num = ?", (head,))
    conn.commit()
    conn.close()
    assert pre_migration_backup(db) is None  # up to date: nothing to snapshot
