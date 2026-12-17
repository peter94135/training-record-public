"""API 邊界：每支資料 API 都要登入、輸入驗證一致、找不到的 ID 不留下半套資料。"""
import re
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from sqlmodel import func, select

from app import auth, config
from app.main import app
from app.models import Routine, Workout, today

PUBLIC = {('/api/login', 'POST')}


def api_routes():
    # OpenAPI 清單涵蓋所有掛上的路由（FastAPI 會把 include_router 包起來，app.routes 看不到）。
    for path, operations in app.openapi()['paths'].items():
        for method in operations:
            if path.startswith('/api') and (path, method.upper()) not in PUBLIC:
                yield method.upper(), re.sub(r'\{[^}]+\}', '1', path)


def test_route_inventory_is_complete():
    # 新增 API 時這裡會提醒：確認它也在下方的登入檢查範圍內。
    assert len(list(api_routes())) >= 45


@pytest.mark.parametrize('method,path', sorted(api_routes()))
def test_every_data_route_requires_login(client, method, path):
    client.headers.pop('Authorization')
    assert client.request(method, path).status_code == 401
    client.headers['Authorization'] = 'Bearer not-a-token'
    assert client.request(method, path).status_code == 401


def test_forged_expired_and_foreign_tokens_are_rejected(client):
    good = client.headers['Authorization'].split()[1]
    now = datetime.now(UTC)
    forged = [
        good[:-2] + ('AA' if not good.endswith('AA') else 'BB'),
        jwt.encode({'sub': 'owner', 'iat': now - timedelta(days=2), 'exp': now - timedelta(days=1)}, auth.token_key(), 'HS256'),
        jwt.encode({'sub': 'owner', 'iat': now, 'exp': now + timedelta(days=1)}, b'other-secret', 'HS256'),
        jwt.encode({'sub': 'owner', 'iat': now, 'exp': now + timedelta(days=1)}, None, 'none'),
    ]
    for token in forged:
        assert client.get('/api/me', headers={'Authorization': 'Bearer ' + token}).status_code == 401
    assert client.get('/api/me').status_code == 200


def test_login_rate_limit_uses_proxy_appended_address(client):
    for i in range(5):
        # 最左邊可被偽造；限流以 Funnel 附加的最右邊位址為準。
        r = client.post('/api/login', json={'password': 'wrong'}, headers={'X-Forwarded-For': f'10.0.0.{i}, 203.0.113.9'})
        assert r.status_code == 401
    blocked = client.post('/api/login', json={'password': 'test-pass'}, headers={'X-Forwarded-For': '10.9.9.9, 203.0.113.9'})
    assert blocked.status_code == 429
    other = client.post('/api/login', json={'password': 'test-pass'}, headers={'X-Forwarded-For': '203.0.113.10'})
    assert other.status_code == 200


def test_empty_password_disables_login(client, monkeypatch):
    monkeypatch.setenv('APP_PASSWORD', '')
    config.get_settings.cache_clear()
    assert client.post('/api/login', json={'password': ''}).status_code == 503


def test_security_headers_on_api_and_static(client):
    for path in ('/api/me', '/', '/healthz'):
        r = client.get(path)
        assert r.headers['cache-control'] == 'no-store' and r.headers['x-content-type-options'] == 'nosniff'


@pytest.mark.parametrize('body', [
    b'{"weight": NaN}', b'{"weight": Infinity}', b'{"weight": -1}', b'{"reps": 1.5}', b'{"reps": -1}',
    b'{"unit": "stone"}', b'{"set_type": "giant"}', b'{"rpe": 11}', b'{"mystery": 1}', b'{"done": null}',
])
def test_set_patch_rejects_invalid_values(client, body):
    ex = client.post('/api/exercises', json={'name': '臥推'}).json()
    w = client.post('/api/workouts', json={}).json()
    sid = client.post(f"/api/workouts/{w['id']}/exercises", json={'exercise_id': ex['id']}).json()['exercises'][0]['sets'][0]['id']
    before = client.get(f"/api/workouts/{w['id']}").json()['exercises'][0]['sets'][0]
    r = client.patch(f'/api/sets/{sid}', content=body, headers={'content-type': 'application/json'})
    assert r.status_code == 422
    assert client.get(f"/api/workouts/{w['id']}").json()['exercises'][0]['sets'][0] == before


def test_input_rules_for_other_resources(client):
    future = str(today() + timedelta(days=1))
    assert client.post('/api/exercises', json={'name': '  '}).status_code == 422
    assert client.post('/api/exercises', json={'name': '深蹲', 'kind': 'yoga'}).status_code == 422
    assert client.post('/api/exercises', json={'name': '深蹲', 'muscle_group': '脖子'}).status_code == 422
    a = client.post('/api/exercises', json={'name': '深蹲'}).json()
    b = client.post('/api/exercises', json={'name': '輔助深蹲', 'kind': 'assisted'}).json()
    assert client.post('/api/exercises', json={'name': '深蹲'}).status_code == 409
    assert client.patch(f"/api/exercises/{b['id']}", json={'name': '深蹲'}).status_code == 409
    assert client.post(f"/api/exercises/{a['id']}/merge", json={'into_id': a['id']}).status_code == 422
    assert client.post(f"/api/exercises/{a['id']}/merge", json={'into_id': b['id']}).status_code == 422
    assert client.post('/api/bodyweight', json={'date': future, 'weight_kg': 70}).status_code == 422
    assert client.post('/api/bodyweight', json={'date': '2026-01-01', 'weight_kg': 0}).status_code == 422
    assert client.post('/api/workouts', json={'date': future}).status_code == 422
    w = client.post('/api/workouts', json={'date': '2026-01-01'}).json()
    assert client.patch(f"/api/workouts/{w['id']}", json={'date': future}).status_code == 422
    assert client.patch(f"/api/workouts/{w['id']}", json={'duration_seconds': -5}).status_code == 422
    assert client.patch('/api/settings', json={'default_unit': 'kg', 'rest_seconds': 99999, 'weight_step': 2.5}).status_code == 422
    assert client.put('/api/stats/goals', json={'翅膀': 3}).status_code == 422
    assert client.get('/api/stats/weekly?weeks=0').status_code == 422
    assert client.get('/api/stats/weekly?from=2026-01-01&by=day').status_code == 422
    assert client.get('/api/workouts?month=2026-1x').status_code == 422
    assert client.get('/api/workouts?limit=0').status_code == 422


@pytest.mark.parametrize('method,path,body', [
    ('GET', '/api/workouts/999', None), ('PATCH', '/api/workouts/999', {'name': 'x'}),
    ('POST', '/api/workouts/999/finish', None), ('DELETE', '/api/workouts/999', None),
    ('POST', '/api/workouts/999/exercises', {'exercise_id': 1}), ('PATCH', '/api/workout-exercises/999', {'note': 'x'}),
    ('DELETE', '/api/workout-exercises/999', None), ('POST', '/api/workout-exercises/999/sets', None),
    ('PUT', '/api/workout-exercises/999/unit?unit=kg', None), ('PATCH', '/api/sets/999', {'reps': 1}),
    ('DELETE', '/api/sets/999', None), ('GET', '/api/exercises/999/history', None),
    ('PATCH', '/api/exercises/999', {'note': 'x'}), ('POST', '/api/exercises/999/merge', {'into_id': 998}),
    ('PATCH', '/api/routines/999', {'name': 'x'}), ('DELETE', '/api/routines/999', None),
    ('POST', '/api/routines/from-workout/999', None), ('DELETE', '/api/bodyweight/999', None),
])
def test_unknown_ids_return_404(client, method, path, body):
    assert client.request(method, path, json=body).status_code == 404


def test_failed_creates_leave_nothing_behind(client, session):
    # 範本、來源訓練或動作不存在時，不能留下一筆空的進行中訓練或空範本。
    assert client.post('/api/workouts', json={'routine_id': 999}).status_code == 404
    assert client.post('/api/workouts', json={'copy_from_workout_id': 999}).status_code == 404
    assert client.post('/api/routines', json={'name': '壞範本', 'exercises': [{'exercise_id': 999}]}).status_code == 404
    assert session.exec(select(func.count(Workout.id))).one() == 0
    assert session.exec(select(func.count(Routine.id))).one() == 0
    assert client.post('/api/workouts', json={}).status_code == 201
    assert client.post('/api/workouts', json={'routine_id': 1, 'copy_from_workout_id': 1}).status_code == 422
