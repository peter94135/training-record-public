"""資料完整性：隨機操作後檢查資料庫規則、統計對帳、匯出入往返、遷移與連鎖刪除。"""
import random
import sqlite3
from collections import Counter
from datetime import date, timedelta

import pytest
from sqlmodel import SQLModel, Session, create_engine, func, select

from app import config, db
from app.models import BodyWeight, RoutineExercise, Workout, WorkoutExercise, WorkoutSet, today
from app.services.exporter import export_csv
from app.services.importer import import_csv
from app.services.metrics import LB_KG

NAMES = [('臥推', '胸', 'weight_reps', 'kg'), ('深蹲', '股四頭', 'weight_reps', 'kg'), ('划船', '背', 'weight_reps', 'lb'),
         ('引體向上 (輔助)', '背', 'assisted', 'lb'), ('雙槓撐體 (輔助)', '胸', 'assisted', 'kg'), ('伏地挺身', '胸', 'bodyweight_reps', 'kg')]


def raw(conn_path, sql, *args):
    with sqlite3.connect(conn_path) as conn:
        return conn.execute(sql, args).fetchall()


def build_history(client, seed, workouts=25, keep_active=False):
    """以 API 建出隨機歷史（含補登、進行中、換動作、排序、刪組、單位切換、合併）。"""
    rng = random.Random(seed)
    exercises = [client.post('/api/exercises', json={'name': n, 'muscle_group': m, 'kind': k, 'default_unit': u}).json()
                 for n, m, k, u in NAMES]
    for days in rng.sample(range(1, 400), 12):
        client.post('/api/bodyweight', json={'date': str(today() - timedelta(days=days)), 'weight_kg': round(rng.uniform(65, 80), 1)})
    days = sorted(rng.sample(range(1, 380), workouts), reverse=True)
    for i, ago in enumerate(days + [0]):
        w = client.post('/api/workouts', json={'date': str(today() - timedelta(days=ago)), 'name': f'訓練{i}'}).json()
        assert w['status'] == ('active' if ago == 0 else 'done')
        for ex in rng.sample(exercises, rng.randint(1, 4)):
            w = client.post(f"/api/workouts/{w['id']}/exercises", json={'exercise_id': ex['id']}).json()
        for block in w['exercises']:
            for _ in range(rng.randint(0, 2)):
                client.post(f"/api/workout-exercises/{block['id']}/sets")
        detail = client.get(f"/api/workouts/{w['id']}").json()
        for block in detail['exercises']:
            for n, s in enumerate(block['sets']):
                patch = {'reps': rng.choice([None, 0, 1, 5, 8, 12, 15]), 'done': rng.random() < .8,
                         'set_type': 'warmup' if n == 0 and rng.random() < .4 else rng.choice(['normal', 'normal', 'drop', 'failure'])}
                if block['exercise']['kind'] != 'bodyweight_reps':
                    patch |= {'weight': rng.choice([None, 0, 20, 22.5, 40, 61.25, 100]), 'unit': rng.choice(['kg', 'lb'])}
                assert client.patch(f"/api/sets/{s['id']}", json=patch).status_code == 200
            if len(block['sets']) > 2 and rng.random() < .3:
                assert client.delete(f"/api/sets/{block['sets'][1]['id']}").status_code == 200
        blocks = detail['exercises']
        if len(blocks) > 1 and rng.random() < .5:
            client.patch(f"/api/workout-exercises/{blocks[-1]['id']}", json={'position': 1})
        if len(blocks) > 1 and rng.random() < .3:
            client.patch(f"/api/workout-exercises/{blocks[0]['id']}", json={'exercise_id': rng.choice(exercises)['id']})
        if blocks and rng.random() < .2:
            client.put(f"/api/workout-exercises/{blocks[0]['id']}/unit", params={'unit': rng.choice(['kg', 'lb'])})
        if ago and rng.random() < .1:
            assert client.delete(f"/api/workouts/{w['id']}").status_code == 200
            continue
        if ago == 0 and keep_active:
            continue
        assert client.post(f"/api/workouts/{w['id']}/finish").status_code == 200
    extra = client.post('/api/exercises', json={'name': '槓鈴臥推', 'muscle_group': '胸'}).json()
    some = client.get('/api/workouts?limit=3').json()
    if some:
        client.post(f"/api/workouts/{some[0]['id']}/exercises", json={'exercise_id': extra['id']})
        client.post(f"/api/workouts/{some[0]['id']}/finish")
    assert client.post(f"/api/exercises/{extra['id']}/merge", json={'into_id': exercises[0]['id']}).status_code == 200
    return exercises


def assert_database_rules(path):
    assert raw(path, 'PRAGMA integrity_check') == [('ok',)]
    assert raw(path, 'PRAGMA foreign_key_check') == []
    assert raw(path, "SELECT count(*) FROM workout WHERE status='active'")[0][0] <= 1
    assert raw(path, "SELECT count(*) FROM workout WHERE status NOT IN ('active','done')")[0][0] == 0
    assert raw(path, 'SELECT count(*) FROM workout WHERE date > ?', str(today()))[0][0] == 0
    # 原始重量與換算公斤必須一致；有重量就一定有單位。
    for weight, unit, kg in raw(path, 'SELECT weight, unit, weight_kg FROM workoutset'):
        if weight is None:
            assert kg is None
        else:
            assert unit in ('kg', 'lb') and kg == pytest.approx(weight * (LB_KG if unit == 'lb' else 1))
    # 完成時間跟著打勾狀態。
    assert raw(path, 'SELECT count(*) FROM workoutset WHERE done AND completed_at IS NULL')[0][0] == 0
    assert raw(path, 'SELECT count(*) FROM workoutset WHERE NOT done AND completed_at IS NOT NULL')[0][0] == 0
    # 結束後的訓練：動作順序與組序都是 1..n 連續不重複。
    for (wid,) in raw(path, "SELECT id FROM workout WHERE status='done'"):
        blocks = raw(path, 'SELECT id, position FROM workoutexercise WHERE workout_id=? ORDER BY position', wid)
        assert [p for _, p in blocks] == list(range(1, len(blocks) + 1)), wid
        for bid, _ in blocks:
            positions = [p for (p,) in raw(path, 'SELECT position FROM workoutset WHERE workout_exercise_id=? ORDER BY position', bid)]
            assert positions == list(range(1, len(positions) + 1)), (wid, bid)


@pytest.mark.parametrize('seed', [1, 7, 42])
def test_random_history_keeps_database_rules(client, seed):
    build_history(client, seed)
    assert_database_rules(config.get_settings().db_path)


@pytest.mark.parametrize('seed', [3, 11])
def test_statistics_reconcile_across_endpoints(client, seed):
    build_history(client, seed)
    workouts = client.get('/api/workouts').json()
    summary = client.get('/api/stats/summary').json()
    muscles = client.get('/api/stats/muscles').json()
    assert summary['workouts'] == len(workouts)
    assert summary['sets'] == sum(w['set_count'] for w in workouts) == sum(m['sets'] for m in muscles)
    assert summary['volume'] == pytest.approx(sum(w['volume'] for w in workouts))
    assert summary['volume'] == pytest.approx(sum(m['volume'] for m in muscles))
    assert summary['duration_seconds'] == sum(w['duration_seconds'] or 0 for w in workouts)
    # 每一段期間：分桶加總 = 期間總計（週、月兩種分桶都要對得上）。
    first = min(w['date'] for w in workouts)
    ranges = [(first, str(today())), (str(today() - timedelta(days=90)), str(today())),
              (str(date(today().year, 1, 1)), str(date(today().year, 12, 31)))]
    for start, end in ranges:
        period = client.get(f'/api/stats/summary?from={start}&to={end}').json()
        for by in ('week', 'month'):
            buckets = client.get(f'/api/stats/weekly?from={start}&to={end}&by={by}').json()
            assert sum(b['workouts'] for b in buckets) == period['workouts'], (start, end, by)
            assert sum(b['volume'] for b in buckets) == pytest.approx(period['volume'])
            assert sum(b['duration_seconds'] for b in buckets) == period['duration_seconds']
            labels = [b['week'] for b in buckets]
            assert labels == sorted(labels) and len(set(labels)) == len(labels)
            assert labels[0] == start and labels[-1] <= min(end, str(today()))
        in_range = [w for w in workouts if start <= w['date'] <= end]
        assert period['workouts'] == len(in_range)
    # 動作清單的次數與歷史一致；歷史 PR 等於各次最佳值。
    exercises = client.get('/api/exercises').json()
    for ex in exercises:
        history = client.get(f"/api/exercises/{ex['id']}/history").json()
        assert ex['workout_count'] == len(history['history'])
        assert ex['last_date'] == (history['history'][0]['date'] if history['history'] else None)
        if ex['kind'] == 'weight_reps':
            best = [h['max_weight'] for h in history['history'] if h['max_weight'] is not None]
            assert history['pr']['max_weight'] == (max(best) if best else None)
        if ex['kind'] == 'assisted':
            least = [h['min_assistance'] for h in history['history'] if h['min_assistance'] is not None]
            assert history['pr']['min_assistance'] == (min(least) if least else None)


def test_last_sets_come_strictly_from_earlier_done_workouts(client):
    build_history(client, 5)
    by_id = {w['id']: w for w in client.get('/api/workouts').json()}
    for w in by_id.values():
        for block in client.get(f"/api/workouts/{w['id']}").json()['exercises']:
            if block['last_date'] is not None:
                assert block['last_date'] < w['date']
    active = client.get('/api/workouts/active').json()
    if active:
        for block in active['exercises']:
            assert block['last_date'] is None or block['last_date'] < active['date']


def test_finish_ends_active_workout_and_drops_unticked_sets(client):
    build_history(client, 9, workouts=8, keep_active=True)
    active = client.get('/api/workouts/active').json()
    assert active is not None
    ticked = sum(s['done'] for b in active['exercises'] for s in b['sets'])
    done = client.post(f"/api/workouts/{active['id']}/finish").json()
    assert done['status'] == 'done' and done['duration_seconds'] is not None
    assert sum(len(b['sets']) for b in done['exercises']) == ticked
    assert all(s['done'] for b in done['exercises'] for s in b['sets'])
    assert client.get('/api/workouts/active').json() is None
    assert client.post('/api/workouts', json={}).status_code == 201


def test_csv_export_import_roundtrip_preserves_done_sets(client, session, tmp_path):
    build_history(client, 13)
    content = client.get('/api/export/csv').content
    rows = lambda s: Counter(
        (str(w.date), w.name, e, st.weight, st.unit, st.reps)
        for w, e, st in s.exec(select(Workout, WorkoutExercise.exercise_id, WorkoutSet)
                               .join(WorkoutExercise, WorkoutExercise.workout_id == Workout.id)
                               .join(WorkoutSet, WorkoutSet.workout_exercise_id == WorkoutExercise.id)
                               .where(Workout.status == 'done', WorkoutSet.done)))
    names = lambda s: {e.id: e.name for e in s.exec(select(__import__('app.models', fromlist=['Exercise']).Exercise))}
    engine = create_engine('sqlite:///' + str(tmp_path / 'copy.db'))
    SQLModel.metadata.create_all(engine)
    with Session(engine) as target:
        result = import_csv(target, content)
        assert result['workouts_skipped'] == 0
        source_names, target_names = names(session), names(target)
        expected = Counter({(d, n, source_names[e], wt, u, r): c for (d, n, e, wt, u, r), c in rows(session).items()})
        actual = Counter({(d, n, target_names[e], wt, u, r): c for (d, n, e, wt, u, r), c in rows(target).items()})
        assert actual == expected
        # 再匯入同一份不會重複。
        assert import_csv(target, content)['workouts_added'] == 0
    engine.dispose()


def test_full_backup_is_a_consistent_copy(client, tmp_path):
    build_history(client, 17, workouts=10)
    path = tmp_path / 'backup.db'
    path.write_bytes(client.get('/api/export/backup').content)
    live = config.get_settings().db_path
    for table in ('workout', 'workoutexercise', 'workoutset', 'exercise', 'bodyweight'):
        assert raw(path, f'SELECT * FROM {table} ORDER BY 1') == raw(live, f'SELECT * FROM {table} ORDER BY 1')
    assert_database_rules(path)


def test_deletes_cascade_without_orphans(client, session):
    build_history(client, 21, workouts=10)
    for w in client.get('/api/workouts').json():
        assert client.delete(f"/api/workouts/{w['id']}").status_code == 200
    active = client.get('/api/workouts/active').json()
    if active:
        client.delete(f"/api/workouts/{active['id']}")
    assert session.exec(select(func.count(WorkoutExercise.id))).one() == 0
    assert session.exec(select(func.count(WorkoutSet.id))).one() == 0
    r = client.post('/api/routines', json={'name': '課表', 'exercises': [{'exercise_id': 1}, {'exercise_id': 2}]}).json()
    client.delete(f"/api/routines/{r['id']}")
    assert session.exec(select(func.count(RoutineExercise.id))).one() == 0
    # 體重與動作不受訓練刪除影響。
    assert session.exec(select(func.count(BodyWeight.id))).one() == 12
    assert len(client.get('/api/exercises').json()) == len(NAMES)


def test_only_one_active_workout_even_on_direct_insert(session):
    session.add(Workout(status='active'))
    session.commit()
    session.add(Workout(status='active'))
    with pytest.raises(Exception):
        session.commit()
    session.rollback()


def test_startup_migration_adds_missing_columns_and_keeps_rows(client):
    path = config.get_settings().db_path
    client.post('/api/bodyweight', json={'date': '2026-01-01', 'weight_kg': 70, 'note': '舊資料'})
    db.reset_engine()
    with sqlite3.connect(path) as conn:
        conn.execute('ALTER TABLE workoutset DROP COLUMN rpe')
        conn.execute('ALTER TABLE bodyweight DROP COLUMN note')
    db.init_db()
    columns = {row[1] for row in raw(path, 'PRAGMA table_info(workoutset)')}
    assert 'rpe' in columns
    assert raw(path, 'SELECT date, weight_kg, note FROM bodyweight') == [('2026-01-01', 70.0, '')]
