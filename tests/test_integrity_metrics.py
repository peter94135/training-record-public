"""計算公式的性質測試：用大量隨機組驗證 PR、容量、輔助與體重選擇的不變條件。"""
import random
from datetime import date, timedelta
from types import SimpleNamespace as Row

import pytest

from app.services.metrics import (LB_KG, bodyweight_on, broken_records, e1rm, effective_load, incomplete,
                                  merge_records, records, set_metrics, to_kg)


def random_set(rng):
    weight = rng.choice([None, 0, 2.5, 20, 45, 61.25, 100, 140])
    return Row(weight_kg=weight, reps=rng.choice([None, 0, 1, 3, 8, 12, 13, 20]), done=rng.random() < .8,
               set_type=rng.choice(['normal', 'normal', 'warmup', 'drop', 'failure']), weight=weight)


def valid(s):
    return s.done and s.set_type != 'warmup' and s.weight_kg is not None and s.reps is not None and s.reps >= 1


SEEDS = range(40)


@pytest.mark.parametrize('seed', SEEDS)
def test_weight_records_match_brute_force(seed):
    rng = random.Random(seed)
    sets = [random_set(rng) for _ in range(rng.randint(0, 12))]
    good = [s for s in sets if valid(s)]
    pr = records(sets)
    assert pr['max_weight'] == max((s.weight_kg for s in good), default=None)
    assert pr['max_set_volume'] == max((s.weight_kg * s.reps for s in good), default=None)
    assert pr['max_workout_volume'] == (sum(s.weight_kg * s.reps for s in good) if good else None)
    best = [e1rm(s.weight_kg, s.reps) for s in good if 1 <= s.reps <= 12]
    assert pr['max_e1rm'] == max(best, default=None)
    # 暖身、未打勾或缺值的組加進去，紀錄不變。
    noise = [Row(weight_kg=999, reps=10, done=False, set_type='normal', weight=999),
             Row(weight_kg=999, reps=10, done=True, set_type='warmup', weight=999),
             Row(weight_kg=999, reps=None, done=True, set_type='normal', weight=999),
             Row(weight_kg=999, reps=0, done=True, set_type='normal', weight=999)]
    assert records(sets + noise) == pr


@pytest.mark.parametrize('seed', SEEDS)
def test_assisted_records_and_effective_load(seed):
    rng = random.Random(seed)
    bodyweight = rng.choice([None, 55.0, 74.0, 90.0])
    sets = [random_set(rng) for _ in range(rng.randint(0, 12))]
    good = [s for s in sets if valid(s)]
    pr = records(sets, 'assisted', bodyweight)
    assert pr['min_assistance'] == min((s.weight_kg for s in good), default=None)
    for weight, reps in pr['reps_at_assistance'].items():
        assert reps == max(s.reps for s in good if str(round(s.weight_kg, 6)) == weight)
    for s in sets:
        load = effective_load(s.weight_kg, 'assisted', bodyweight)
        if s.weight_kg is None or bodyweight is None:
            assert load is None
        else:
            assert load == max(0, bodyweight - s.weight_kg) and load >= 0
        m = set_metrics(s, 'assisted', bodyweight)
        assert (m['volume'] is None) or (m['volume'] >= 0 and valid(s))


@pytest.mark.parametrize('seed', SEEDS)
def test_merging_two_sessions_equals_records_of_union(seed):
    rng = random.Random(seed)
    kind = rng.choice(['weight_reps', 'assisted'])
    a = [random_set(rng) for _ in range(rng.randint(0, 8))]
    b = [random_set(rng) for _ in range(rng.randint(0, 8))]
    merged = merge_records([records(a, kind, 70), records(b, kind, 70)], kind)
    union = records(a + b, kind, 70)
    keys = ['min_assistance', 'reps_at_assistance', 'max_set_volume'] if kind == 'assisted' else ['max_weight', 'max_e1rm', 'max_set_volume']
    for key in keys:
        assert merged[key] == union[key], key
    # 合併次序不影響結果；和自己比不會有新紀錄。
    assert merged == merge_records([records(b, kind, 70), records(a, kind, 70)], kind)
    assert broken_records(merged, merged) == []
    assert all(p['type'] for p in broken_records(records(a, kind, 70), records([], kind)))


def test_broken_records_direction():
    assert broken_records({'max_weight': 101}, {'max_weight': 100}) == [{'type': 'max_weight', 'value': 101}]
    assert broken_records({'max_weight': 100}, {'max_weight': 100}) == []
    assert broken_records({'min_assistance': 20}, {'min_assistance': 23}) == [{'type': 'min_assistance', 'value': 20}]
    assert broken_records({'min_assistance': 0}, {'min_assistance': 23})[0]['value'] == 0
    assert broken_records({'min_assistance': 30}, {'min_assistance': 23}) == []
    assert broken_records({'reps_at_assistance': {'20.0': 9}}, {'reps_at_assistance': {'20.0': 8}})[0]['value'] == 9


def test_unit_conversion_and_e1rm_bounds():
    assert to_kg(100, 'lb') == pytest.approx(45.359237)
    assert to_kg(0, 'lb') == 0 and to_kg(None, 'lb') is None
    with pytest.raises(ValueError):
        to_kg(10, 'stone')
    assert e1rm(100, 1) == 100 and e1rm(100, 12) == pytest.approx(140)
    assert e1rm(100, 0) is None and e1rm(100, 13) is None and e1rm(None, 5) is None
    for reps in range(2, 13):
        assert e1rm(100, reps) > e1rm(100, reps - 1)


def test_bodyweight_selection_prefers_same_or_earlier_day():
    rows = [Row(date=date(2026, 1, 10), weight_kg=70), Row(date=date(2026, 1, 20), weight_kg=72)]
    assert bodyweight_on(date(2026, 1, 10), rows) == 70
    assert bodyweight_on(date(2026, 1, 19), rows) == 70
    assert bodyweight_on(date(2026, 1, 25), rows) == 72
    assert bodyweight_on(date(2026, 1, 1), rows) == 70  # 都在之後：取最近的下一筆
    assert bodyweight_on(date(2026, 1, 1), []) is None
    assert bodyweight_on(date(2026, 1, 25), list(reversed(rows))) == 72


def test_incomplete_rule_by_kind():
    s = lambda **kw: Row(**{'done': True, 'weight': None, 'reps': None, **kw})
    assert incomplete(s(reps=10), 'bodyweight_reps') is False
    assert incomplete(s(reps=10), 'weight_reps') is True
    assert incomplete(s(weight=0, reps=10), 'assisted') is False  # 0 是有效值
    assert incomplete(s(weight=20), 'weight_reps') is True
    assert incomplete(s(done=False), 'weight_reps') is False
