"""FitFit CSV：整份交易、原始單位、穩定去重與列號錯誤。"""
import csv
import hashlib
import io
import math
import re
from datetime import date
from sqlmodel import select
from app.models import Exercise, Workout, WorkoutExercise, WorkoutSet, BodyWeight, Setting
from app.services.metrics import to_kg, incomplete
from app.services.seed import defaults

HEADERS = ['Date', 'Workout Name', 'Exercise Name', 'Set Order', 'Weight', 'Weight Unit', 'Reps', 'Distance', 'Distance Unit', 'Seconds', 'Notes', 'Workout Note', 'Workout Duration Secs']

def duration(text):
    if not text.strip():
        return None
    parts = re.findall(r"(\d+)\s*(h|min|s)", text)
    if not parts or re.sub(r"\d+\s*(h|min|s)|[\s,]", "", text):
        raise ValueError("時長格式錯誤")
    return sum(int(n) * {"h":3600,"min":60,"s":1}[u] for n,u in parts)

def number(text, integer=False):
    if not text.strip():
        return None
    n = float(text)
    if not math.isfinite(n) or n < 0 or (integer and not n.is_integer()):
        raise ValueError("數字必須為非負有效值；次數與組序須為整數")
    return int(n) if integer else n

def import_csv(session, data: bytes):
    result = dict(workouts_added=0, workouts_skipped=0, sets_added=0, exercises_added=0, warnings=[])
    line = 1
    try:
        reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
        if reader.fieldnames != HEADERS:
            raise ValueError("CSV 欄位不符 FitFit 格式")
        workouts, blocks, skipped, latest, missing = {}, {}, set(), {}, 0
        for row in reader:
            line = reader.line_num
            if None in row or any(v is None for v in row.values()):
                raise ValueError("欄位數不正確")
            day = date.fromisoformat(row['Date'])
            secs = duration(row['Workout Duration Secs'])
            weight = number(row['Weight']); reps = number(row['Reps'], True)
            position = number(row['Set Order'], True)
            if position is None or position < 1:
                raise ValueError("組序必須大於 0")
            units = {"metric": "kg", "us": "lb", "": None}
            if row['Weight Unit'] not in units:
                raise ValueError("未知重量單位")
            unit = units[row['Weight Unit']]
            kg = to_kg(weight, unit)
            distance = number(row['Distance']); seconds = number(row['Seconds'])
            name = row['Exercise Name'].strip()
            if not name:
                raise ValueError("動作名稱不能空白")
            key = hashlib.sha1(f"{row['Date']}|{row['Workout Name']}|{row['Workout Duration Secs']}".encode()).hexdigest()
            if key in skipped:
                continue
            if key not in workouts:
                if session.exec(select(Workout).where(Workout.import_key == key)).first():
                    skipped.add(key); result['workouts_skipped'] += 1; continue
                w = Workout(date=day, name=row['Workout Name'], status="done", duration_seconds=secs, import_key=key)
                session.add(w); session.flush(); workouts[key] = w
                result['workouts_added'] += 1
            w = workouts[key]
            ex = session.exec(select(Exercise).where(Exercise.name == name)).first()
            if not ex:
                ex = Exercise(name=name, **defaults(name)); session.add(ex); session.flush()
                result['exercises_added'] += 1
            if unit and (ex.id not in latest or day >= latest[ex.id][0]):
                latest[ex.id] = (day, unit)
            block_key = (key, ex.id)
            if block_key not in blocks:
                we = WorkoutExercise(workout_id=w.id, exercise_id=ex.id, position=1+sum(k[0] == key for k in blocks))
                session.add(we); session.flush(); blocks[block_key] = we
            we = blocks[block_key]
            note = row['Workout Note'].strip()
            if note and note not in we.note.split('\n'):
                we.note = '\n'.join(filter(None, [we.note, note])); session.add(we)
            bw = re.search(r"體重[：:]\s*(\d+(?:\.\d+)?)\s*kg", note)
            if bw and not session.exec(select(BodyWeight).where(BodyWeight.date == day)).first():
                session.add(BodyWeight(date=day, weight_kg=float(bw.group(1)))); session.flush()
            s = WorkoutSet(workout_exercise_id=we.id, position=position, weight=weight, unit=unit, weight_kg=kg, reps=reps,
                           distance=distance, distance_unit=row['Distance Unit'] or None, seconds=seconds, note=row['Notes'], done=True)
            session.add(s); result['sets_added'] += 1
            missing += incomplete(s, ex.kind)
        for ex_id, (day, unit) in latest.items():
            # Compare dates against all persisted records, not file order or import order.
            recent = session.exec(select(WorkoutSet.unit).join(WorkoutExercise).join(Workout).where(
                WorkoutExercise.exercise_id == ex_id, WorkoutSet.unit.is_not(None)).order_by(Workout.date.desc(), WorkoutSet.id.desc())).first()
            ex = session.get(Exercise, ex_id); ex.default_unit = recent or unit; session.add(ex)
        baseline = session.get(Setting, "missing_total")
        if not baseline:
            baseline = Setting(key="missing_total", value="0")
        baseline.value = str(int(baseline.value) + missing); session.add(baseline)
        session.commit()
        if missing:
            result['warnings'].append({"message": f"有 {missing} 組缺少數字，已保留完成組數，請補填。", "sets": missing, "href": "#missing"})
        return result
    except (ValueError, UnicodeError, csv.Error) as exc:
        session.rollback()
        raise ValueError(f"第 {line} 列：{exc}") from exc
    except Exception:
        session.rollback()
        raise
