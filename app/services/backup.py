"""Create a consistent, independently restorable SQLite file before publishing it."""
import os
import sqlite3
import shutil
import tempfile
from contextlib import closing
from pathlib import Path


def snapshot(source: Path, target: Path):
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=target.parent, prefix=".training-", suffix=".partial")
    os.close(fd)
    temporary = Path(name)
    try:
        with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as src:
            with closing(sqlite3.connect(temporary)) as dst:
                src.backup(dst)
                dst.execute("PRAGMA journal_mode=DELETE")
                if dst.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise ValueError("SQLite 完整性檢查失敗")
                if dst.execute("PRAGMA foreign_key_check").fetchone():
                    raise ValueError("SQLite 外鍵檢查失敗")
                dst.execute("SELECT 1 FROM workout LIMIT 1")
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def daily_backup(source, directory, day):
    target = directory / f"training-{day.isoformat()}.db"
    if not target.exists():
        directory.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as staging:
            finished = Path(staging) / 'verified.db'
            snapshot(source, finished)
            with tempfile.NamedTemporaryFile(dir=directory, prefix='.publish-', suffix='.partial', delete=False) as partial:
                try:
                    with finished.open('rb') as contents:
                        shutil.copyfileobj(contents, partial)
                    partial.flush()
                    os.fsync(partial.fileno())
                    partial.close()
                    os.replace(partial.name, target)
                finally:
                    Path(partial.name).unlink(missing_ok=True)
    pattern = "training-" + "[0-9]" * 4 + "-" + "[0-9]" * 2 + "-" + "[0-9]" * 2 + ".db"
    for expired in sorted(directory.glob(pattern))[:-30]:
        expired.unlink(missing_ok=True)
