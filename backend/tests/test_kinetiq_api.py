import os
import time
import pytest
from fastapi.testclient import TestClient

from app.analytics.diagnostics import detect_anomalies, generate_diagnostic_report
from app.core.security import redact_headers
from app.core.url_guard import TargetValidationError, validate_target_url
from app.db.database import Base, engine
from app.engine.load_runner import compute_target_vus
from app.main import app


@pytest.fixture(scope="module")
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as c:
        yield c
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    if os.path.exists("test_kinetiq.db"):
        os.remove("test_kinetiq.db")


def test_health_endpoints(client: TestClient):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "healthy"
    assert data["database"] == "connected"
    assert "guardrails" in data

    ready = client.get("/api/health/ready")
    assert ready.status_code == 200
    assert ready.json()["ready"] is True


def test_auth_register_login_me(client: TestClient):
    reg = client.post(
        "/api/auth/register",
        json={
            "email": "architect@kinetiq.dev",
            "full_name": "Lead Architect",
            "password": "StrongPassword123!",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    assert token

    # Duplicate email rejected
    dup = client.post(
        "/api/auth/register",
        json={
            "email": "architect@kinetiq.dev",
            "full_name": "Duplicate",
            "password": "StrongPassword123!",
        },
    )
    assert dup.status_code == 409

    # Wrong password rejected
    bad_login = client.post(
        "/api/auth/login",
        json={"email": "architect@kinetiq.dev", "password": "WrongPassword"},
    )
    assert bad_login.status_code == 401

    # Valid login
    login = client.post(
        "/api/auth/login",
        json={"email": "architect@kinetiq.dev", "password": "StrongPassword123!"},
    )
    assert login.status_code == 200

    # Protected /me
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == "architect@kinetiq.dev"


def test_url_guard_blocks_restricted_targets():
    blocked = [
        "http://localhost:8000/api",
        "http://127.0.0.1:8080/health",
        "http://[::1]:8000/health",
        "http://[::ffff:127.0.0.1]/api",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/internal",
        "http://192.168.1.10/admin",
        "ftp://example.com/resource",
    ]
    for url in blocked:
        with pytest.raises(TargetValidationError):
            validate_target_url(url, allow_private=False)

    # Public URL passes
    assert validate_target_url("https://api.github.com/zen", allow_private=False).startswith("https://")
    # Local allowed only when explicitly enabled
    assert validate_target_url("http://127.0.0.1:8000/api/health", allow_private=True).startswith("http://127.0.0.1")


def test_redact_headers():
    raw = {
        "Authorization": "Bearer super-secret-token",
        "X-API-Key": "secret-key",
        "Content-Type": "application/json",
    }
    redacted = redact_headers(raw)
    assert redacted["Authorization"] == "***REDACTED***"
    assert redacted["X-API-Key"] == "***REDACTED***"
    assert redacted["Content-Type"] == "application/json"


def test_load_profiles():
    assert compute_target_vus("constant", 20, 5, 20) == 20
    assert compute_target_vus("gradual", 20, 0, 20) == 1
    assert compute_target_vus("gradual", 20, 18, 20) == 20
    assert compute_target_vus("stress", 20, 1, 20) == 5
    assert compute_target_vus("stress", 20, 19, 20) == 20
    assert compute_target_vus("spike", 20, 1, 20) == 4
    assert compute_target_vus("spike", 20, 10, 20) == 20


def test_anomaly_detection_and_diagnostics():
    snapshots = [
        {"elapsed_sec": 1, "active_vus": 10, "rps": 45.0, "avg_latency_ms": 22.0, "p50_ms": 20.0, "p95_ms": 35.0, "p99_ms": 42.0, "error_rate": 0.0, "request_count": 45, "error_count": 0},
        {"elapsed_sec": 2, "active_vus": 10, "rps": 46.0, "avg_latency_ms": 23.0, "p50_ms": 21.0, "p95_ms": 36.0, "p99_ms": 44.0, "error_rate": 0.0, "request_count": 46, "error_count": 0},
        {"elapsed_sec": 3, "active_vus": 10, "rps": 44.0, "avg_latency_ms": 24.0, "p50_ms": 22.0, "p95_ms": 37.0, "p99_ms": 45.0, "error_rate": 0.0, "request_count": 44, "error_count": 0},
        {"elapsed_sec": 4, "active_vus": 10, "rps": 45.0, "avg_latency_ms": 21.0, "p50_ms": 19.0, "p95_ms": 34.0, "p99_ms": 41.0, "error_rate": 0.0, "request_count": 45, "error_count": 0},
        {"elapsed_sec": 5, "active_vus": 10, "rps": 12.0, "avg_latency_ms": 480.0, "p50_ms": 300.0, "p95_ms": 820.0, "p99_ms": 950.0, "error_rate": 25.0, "request_count": 12, "error_count": 3},
        {"elapsed_sec": 6, "active_vus": 10, "rps": 45.0, "avg_latency_ms": 23.0, "p50_ms": 20.0, "p95_ms": 36.0, "p99_ms": 43.0, "error_rate": 0.0, "request_count": 45, "error_count": 0},
    ]
    anomalies = detect_anomalies(snapshots)
    assert len(anomalies) >= 1
    assert any(a["elapsed_sec"] == 5 for a in anomalies)

    report = generate_diagnostic_report(
        {
            "total_requests": 237,
            "failed_requests": 3,
            "avg_rps": 39.5,
            "peak_rps": 46.0,
            "avg_latency_ms": 98.8,
            "p50_latency_ms": 22.0,
            "p95_latency_ms": 820.0,
            "p99_latency_ms": 950.0,
            "error_rate": 1.27,
            "status_distribution": {"200": 234, "503": 3},
        },
        snapshots,
        anomalies,
    )
    assert 0 <= report["health_score"] <= 100
    assert report["tail_amplification_ratio"] > 10.0
    assert len(report["findings"]) >= 1
    assert "score_breakdown" in report
    assert report["score_breakdown"]["final_score"] == report["health_score"]
    for finding in report["findings"]:
        assert finding["classification"] in ("confirmed_symptom", "statistical_anomaly")
        assert finding["observed_behaviour"]
        assert finding["possible_explanation"]
