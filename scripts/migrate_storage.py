"""Run after stopping the old service. python -m scripts.migrate_storage SOURCE DEST"""
import argparse
import os
import shutil
from pathlib import Path

from app.services.backup import snapshot


def migrate(source, destination, database=None):
    target = destination / "training.db"
    if any(destination.glob("training.db*")):
        raise SystemExit(f"目的地已有資料庫，停止搬移：{target}")
    destination.mkdir(parents=True, exist_ok=True)
    secret = source / ".app_secret"
    if secret.exists():
        shutil.copy2(secret, destination / ".app_secret")
        os.chmod(destination / ".app_secret", 0o600)
    snapshot(database or source / "training.db", target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--database", type=Path, help="用指定的完整 SQLite 備份還原到新位置")
    args = parser.parse_args()
    migrate(args.source, args.destination, args.database)
