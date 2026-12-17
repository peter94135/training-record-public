"""所有指標皆為純函式；暖身與未完成組不參與 PR / 容量。"""
from datetime import date
from typing import Iterable

LB_KG = 0.45359237

def to_kg(weight, unit):
    if weight is None:
        return None
    if unit not in ("kg", "lb"):
        raise ValueError("重量單位必須是 kg 或 lb")
    return weight * LB_KG if unit == "lb" else weight

def bodyweight_on(day: date, records: Iterable):
    records = sorted(records, key=lambda r: r.date)
    before = [r for r in records if r.date <= day]
    row = before[-1] if before else (records[0] if records else None)
    return row.weight_kg if row else None

def effective_load(weight_kg, kind="weight_reps", bodyweight=None):
    if weight_kg is None:
        return None
    if kind == "assisted":
        return None if bodyweight is None else max(0, bodyweight - weight_kg)
    return weight_kg

def e1rm(weight_kg, reps):
    if weight_kg is None or reps is None or not 1 <= reps <= 12:
        return None
    return weight_kg if reps == 1 else weight_kg * (1 + reps / 30)

def set_metrics(s, kind="weight_reps", bodyweight=None):
    load = effective_load(s.weight_kg, kind, bodyweight)
    valid = s.done and s.set_type != "warmup" and s.reps is not None and s.reps >= 1 and s.weight_kg is not None
    return {"load": load if valid else None,
            "volume": load * s.reps if valid and load is not None else None,
            "e1rm": e1rm(load, s.reps) if valid else None}

def records(sets, kind="weight_reps", bodyweight=None):
    valid = [s for s in sets if s.done and s.set_type != "warmup" and s.weight_kg is not None and s.reps is not None and s.reps >= 1]
    values = [set_metrics(s, kind, bodyweight) for s in valid]
    maximum = lambda key: max((v[key] for v in values if v[key] is not None), default=None)
    if kind == "assisted":
        by_weight = {}
        for s in valid:
            key = str(round(s.weight_kg, 6))
            by_weight[key] = max(by_weight.get(key, 0), s.reps)
        return {"min_assistance": min((s.weight_kg for s in valid), default=None),
                "reps_at_assistance": by_weight, "max_set_volume": maximum("volume")}
    return {"max_weight": max((s.weight_kg for s in valid), default=None), "max_e1rm": maximum("e1rm"),
            "max_set_volume": maximum("volume"),
            "max_workout_volume": sum(v["volume"] for v in values if v["volume"] is not None) if valid else None}

def merge_records(items, kind="weight_reps"):
    result = records([], kind)
    for item in items:
        for key, val in item.items():
            if key == "reps_at_assistance":
                for weight, reps in val.items():
                    result[key][weight] = max(result[key].get(weight, 0), reps)
            elif val is not None:
                old = result.get(key)
                result[key] = val if old is None else (min(old, val) if key == "min_assistance" else max(old, val))
    return result

def broken_records(current, previous):
    result = []
    for key, value in current.items():
        old = previous.get(key)
        if key == "reps_at_assistance":
            for weight, reps in value.items():
                if reps > (old or {}).get(weight, 0):
                    result.append({"type": key, "assistance_kg": float(weight), "value": reps})
        elif value is not None and (old is None or (value < old if key == "min_assistance" else value > old)):
            result.append({"type": key, "value": value})
    return result

def incomplete(s, kind):
    # 自重動作只有次數便完整；其餘只填一半仍出現在補填頁。
    return s.done and (s.reps is None or (s.weight is None and kind != "bodyweight_reps"))
