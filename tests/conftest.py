import pytest
from app import config, db, auth

@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "test-pass")
    monkeypatch.setenv("APP_SECRET", "test-secret-" + "x" * 40)
    monkeypatch.setenv("API_KEY", "")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setitem(config.Settings.model_config, "env_file", None)
    config.get_settings.cache_clear(); db.reset_engine(); db.init_db(); auth._failures.clear()
    yield
    db.reset_engine(); config.get_settings.cache_clear()

@pytest.fixture
def session():
    from sqlmodel import Session
    with Session(db.get_engine()) as s:
        yield s

@pytest.fixture
def client(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    monkeypatch.setattr('app.main.dispatch_due', lambda: None)  # Reminder tests drive dispatch explicitly.
    with TestClient(app) as c:
        token = c.post('/api/login', json={'password':'test-pass'}).json()['token']
        c.headers['Authorization'] = 'Bearer ' + token
        yield c
