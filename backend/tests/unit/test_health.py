from fastapi.testclient import TestClient

from app import main


def test_health_ok(monkeypatch):
    monkeypatch.setattr(main, "_check_database", lambda: True)
    monkeypatch.setattr(main, "_check_redis", lambda: True)
    response = TestClient(main.app).get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok", "redis": "ok"}


def test_health_reports_unavailable_dependency(monkeypatch):
    monkeypatch.setattr(main, "_check_database", lambda: True)
    monkeypatch.setattr(main, "_check_redis", lambda: False)
    response = TestClient(main.app).get("/health")
    assert response.status_code == 503
    assert response.json()["redis"] == "unavailable"
