"""從 HealthAll 的 Apple 健康匯出（HealthExportCSV）同步每日體重。

規則與 2026-11-13 首次匯入相同：每天（台北時間）取最早的一筆，四捨五入到 0.1 kg，
備註寫「Apple 健康（來源）」。HealthAll 的匯出資料夾依匯出日命名，重疊的日子以較新的匯出為準。
只同步體重表最早一筆以後的日期，不會帶回更早的歷史。HealthAll 只讀，不寫入。
"""
import csv
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from sqlmodel import select
from app.models import BodyWeight

PATTERN = '*/04_身體組成/HKQuantityTypeIdentifierBodyMass_*.csv'
LB = 0.45359237


def read_bodymass(root: Path, tz='Asia/Taipei'):
    """回傳 {日期: (公斤, 來源)}；後面的匯出資料夾覆蓋前面的同一天。"""
    zone = ZoneInfo(tz)
    days = {}
    for path in sorted(root.glob(PATTERN)):
        earliest = {}
        with path.open(encoding='utf-8-sig', newline='') as fh:
            lines = [line for line in fh if not line.startswith('sep=')]
        for row in csv.DictReader(lines):
            try:
                at = datetime.strptime(row['startDate'], '%Y-%m-%d %H:%M:%S %z').astimezone(zone)
                kg = float(row['value']) * (LB if row.get('unit') == 'lb' else 1)
            except (KeyError, TypeError, ValueError):
                continue
            day = at.date()
            if kg > 0 and (day not in earliest or at < earliest[day][0]):
                earliest[day] = (at, round(kg, 1), row.get('sourceName') or '健康')
        days.update({day: (kg, source) for day, (_, kg, source) in earliest.items()})
    return days


def plan(session, root: Path):
    if not root.is_dir():
        raise FileNotFoundError(root)
    existing = {r.date: r for r in session.exec(select(BodyWeight))}
    start = min(existing, default=date.min)
    health = read_bodymass(root)
    add, update = [], []
    for day in sorted(health):
        kg, source = health[day]
        note = f'Apple 健康（{source}）'
        current = existing.get(day)
        if day < start:
            continue
        if current is None:
            add.append({'date': str(day), 'weight_kg': kg, 'note': note})
        elif abs(current.weight_kg - kg) >= 0.05 or current.note != note:
            update.append({'date': str(day), 'weight_kg': kg, 'note': note,
                           'old_weight_kg': current.weight_kg, 'old_note': current.note})
    return {'latest': str(max(health)) if health else None, 'add': add, 'update': update}


def apply(session, changes):
    rows = {str(r.date): r for r in session.exec(select(BodyWeight))}
    for item in changes['add'] + changes['update']:
        row = rows.get(item['date']) or BodyWeight(date=date.fromisoformat(item['date']), weight_kg=0)
        row.weight_kg, row.note = item['weight_kg'], item['note']
        session.add(row)
    session.commit()
