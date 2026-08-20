"""Tests for backend/main.py using FastAPI's TestClient (no live server needed)."""

import sys
sys.path.append(".")

from fastapi.testclient import TestClient
from backend.main import app

client = TestClient(app)


def auth_headers():
    r = client.post("/auth/login", json={"username": "admin", "password": "admin123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()["access_token"]}"}


def test_health_endpoint():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_students_endpoint_returns_4000_students():
    r = client.get("/students", headers=auth_headers())
    assert r.status_code == 200
    data = r.json()
    assert len(data["student_ids"]) == 4000


def test_forecast_valid_student():
    r = client.get("/forecast/STU0001", headers=auth_headers())
    assert r.status_code == 200
    data = r.json()
    required_keys = {
        "student_id", "month_1_attendance", "month_2_attendance",
        "month_3_attendance", "month_4_attendance", "month_5_attendance",
        "predicted_month_6_attendance", "risk_level",
    }
    assert required_keys.issubset(data.keys())
    assert data["risk_level"] in {"High Risk", "At Risk", "On Track"}
    assert 0 <= data["predicted_month_6_attendance"] <= 1


def test_forecast_invalid_student_returns_404():
    r = client.get("/forecast/NOT_A_REAL_STUDENT", headers=auth_headers())
    assert r.status_code == 404


def test_forecast_all_returns_up_to_4000():
    r = client.get("/forecast", headers=auth_headers())
    assert r.status_code == 200
    data = r.json()
    assert data["count"] <= 4000
    assert data["count"] > 0


def test_overview_endpoint():
    r = client.get("/overview", headers=auth_headers())
    assert r.status_code == 200
    data = r.json()
    assert data["n_students"] > 0
    assert data["high_risk_count"] + data["at_risk_count"] + data["on_track_count"] == data["n_students"]


def test_model_info_endpoint():
    r = client.get("/model-info", headers=auth_headers())
    assert r.status_code == 200
    data = r.json()
    assert "test_set_metrics" in data
    assert "cross_validation" in data