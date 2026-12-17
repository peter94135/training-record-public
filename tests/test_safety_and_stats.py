import sqlite3
import time
from datetime import date, timedelta
from unittest.mock import patch

from app import config
from app.models import today
from app.routers.reminders import dispatch_due
from app.services.backup import daily_backup


def test_password_rotation_invalidates_login(client, monkeypatch):
    old = client.headers['Authorization']
    monkeypatch.setenv('APP_PASSWORD', 'second-password')
    config.get_settings.cache_clear()
    assert client.get('/api/me').status_code == 401
    token = client.post('/api/login', json={'password':'second-password'}).json()['token']
    assert client.get('/api/me', headers={'Authorization':'Bearer '+token}).status_code == 200
    assert client.get('/api/me', headers={'Authorization':old}).status_code == 401


def test_backup_includes_wal_and_rotates(tmp_path):
    path = config.get_settings().db_path
    dest = tmp_path / 'copies'
    with sqlite3.connect(path) as conn:
        conn.execute("INSERT INTO setting VALUES ('example','verified')")
        conn.commit()
        for index in range(32):
            daily_backup(path, dest, today()-timedelta(days=31-index))
    copies = sorted(dest.glob('training-*.db'))
    assert len(copies) == 30
    assert copies[0].stem.endswith(str(today()-timedelta(days=29)))
    with sqlite3.connect(copies[-1]) as restored:
        assert restored.execute("PRAGMA integrity_check").fetchall() == [('ok',)]
        assert restored.execute("SELECT value FROM setting WHERE key='example'").fetchone() == ('verified',)


def test_weekly_goals_and_measurements(client):
    day = today()
    w = client.post('/api/workouts', json={}).json()
    ex = client.post('/api/exercises', json={'name':'臥推','muscle_group':'胸'}).json()
    block = client.post(f"/api/workouts/{w['id']}/exercises", json={'exercise_id':ex['id']}).json()['exercises'][0]
    for row, kind in zip(block['sets'], ['warmup','normal']):
        client.patch(f"/api/sets/{row['id']}",json={'set_type':kind,'weight':20,'reps':5,'done':True})
    client.post(f"/api/workouts/{w['id']}/finish")
    client.post('/api/bodyweight', json={'date':str(day),'weight_kg':65})
    week = client.get('/api/stats/weekly?weeks=1').json()[0]
    assert week['volume'] == 100 and week['muscle_sets']['胸'] == 1 and week['bodyweight'] == 65
    assert client.put('/api/stats/goals', json={'胸':12}).status_code == 200
    assert client.get('/api/stats/goals').json() == {'胸':12}


def test_rest_schedule_replace_cancel_and_dispatch(client):
    subscription = {'endpoint':'https://web.push.apple.com/test','keys':{'auth':'A'*22,'p256dh':'B'*87}}
    def schedule(due):
        return client.put('/api/reminders',json={'subscription':subscription,'due':due})
    assert len(client.get('/api/reminders/key').json()['key']) == 87
    now = int(time.time())
    with patch('app.routers.reminders.webpush') as send:
        assert schedule(now+20).is_success
        assert schedule(now+30).is_success
        assert schedule(None).is_success
        dispatch_due()
        send.assert_not_called()
        assert schedule(now).is_success
        dispatch_due()
        dispatch_due()
        send.assert_called_once()
    subscription['endpoint'] = 'http://localhost/test'
    assert schedule(now).status_code == 422


def test_completed_warmup_never_receives_workout_pr(client):
    ex = client.post('/api/exercises', json={'name':'推舉'}).json()
    w = client.post('/api/workouts', json={}).json()
    block = client.post(f"/api/workouts/{w['id']}/exercises", json={'exercise_id':ex['id']}).json()['exercises'][0]
    for row, kind in zip(block['sets'], ['normal', 'warmup']):
        result = client.patch(f"/api/sets/{row['id']}", json={'set_type':kind,'weight':20,'reps':5,'done':True}).json()
        if kind == 'warmup':
            assert result['prs'] == []
    rows = client.get('/api/workouts/active').json()['exercises'][0]['sets']
    assert any(p['type']=='max_workout_volume' for p in rows[0]['prs'])
    assert rows[1]['prs'] == []


def test_push_encryption_and_vapid_signature(client):
    import base64
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    from requests import Response
    public = ec.generate_private_key(ec.SECP256R1()).public_key()
    def encode(value):
        return base64.urlsafe_b64encode(value).decode().rstrip('=')
    sub = {'endpoint':'https://web.push.apple.com/example', 'keys':{
        'auth':encode(b'x'*16), 'p256dh':encode(public.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint))}}
    assert client.put('/api/reminders', headers={'Origin':'https://training.example.org'},
                      json={'subscription':sub,'due':int(time.time())}).is_success
    response = Response()
    response.status_code = 201
    with patch('requests.Session.post', return_value=response) as post:
        dispatch_due()
    args = post.call_args.kwargs
    headers = {k.lower():v for k,v in args['headers'].items()}
    assert headers['authorization'].lower().startswith('vapid ')
    assert headers['content-encoding'] == 'aes128gcm'
    assert args['data'] != b'rest' and len(args['data']) > 16


def test_period_series_clips_to_range_and_buckets_by_month(client):
    with patch('app.services.stats.today', return_value=date(2026, 11, 23)), \
         patch('app.routers.stats.today', return_value=date(2026, 11, 23)):
        for day in ('2026-09-30', '2026-10-01', '2026-10-31', '2026-11-02'):
            client.post('/api/workouts', json={'date': day})
        client.post('/api/bodyweight', json={'date': '2026-09-30', 'weight_kg': 70})
        quarter = client.get('/api/stats/weekly?from=2026-10-01&to=2026-12-31').json()
        # 跨季的第一週從 10/1 起算，9/30 的訓練與體重不算；未來的週不列出。
        assert quarter[0]['week'] == '2026-10-01' and quarter[0]['workouts'] == 1
        assert quarter[0]['bodyweight'] is None and quarter[-1]['week'] == '2026-11-23'
        assert sum(w['workouts'] for w in quarter) == 3
        full = client.get('/api/stats/weekly?from=2026-09-28&to=2026-10-04').json()
        assert [w['workouts'] for w in full] == [2]
        year = client.get('/api/stats/weekly?from=2026-01-01&to=2026-12-31&by=month').json()
        assert [w['week'] for w in year][-2:] == ['2026-10-01', '2026-11-01'] and len(year) == 11
        assert [w['workouts'] for w in year][8:] == [1, 2, 1]
