from datetime import date

from propdesk.config import get_as_of


def test_health_exact_json(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok", "application": "PropDesk"}


def test_home_shows_synthetic_data_banner(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"Demo data is synthetic. No real clients or transactions." in response.data


def test_get_as_of_default_and_environment(monkeypatch):
    monkeypatch.delenv("AS_OF_DATE", raising=False)
    assert get_as_of() == date(2026, 12, 1)
    monkeypatch.setenv("AS_OF_DATE", "2025-04-03")
    assert get_as_of() == date(2025, 4, 3)
