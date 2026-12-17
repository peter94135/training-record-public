import asyncio
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from app.config import get_settings
from app.routers.reminders import dispatch_due
from app.services.backup import daily_backup

log = logging.getLogger(__name__)


async def repeat(action, interval):
    while True:
        try:
            await asyncio.to_thread(action)
        except Exception:
            log.exception("背景工作失敗：%s", action.__name__)
        await asyncio.sleep(interval)


def backup_today():
    config = get_settings()
    directory = config.backup_dir or config.data_dir / "backups"
    daily_backup(config.db_path, directory, datetime.now(ZoneInfo(config.tz)).date())
