import os
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.db.database import Base, SessionLocal, engine
from app.db.models import TestRun
from app.main import app


@pytest.fixture(scope="module")
def cmp_client():
    os.environ["ALLOW_PRIVATE_TARGETS"] = "false"
    get_settings.cache_clear()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as c:
        yield c
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    if os.path.exists("test_kinetiq.db"):
        os.remove("test_kinetiq.db")


def test_comparison_regressions_edge_cases_and_summary(cmp_client: TestClient):
    reg = cmp_client.post(
        "/api/auth/register",
        json={"email": "cmp@kinetiq.dev", "full_name": "Compare QA", "password": "StrongPassword123!"},
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    user_id = reg.json()["user"]["id"]
    headers = {"Authorization": f"Bearer {token}"}

    # Seed historical runs directly (without altering production traffic logic)
    db = SessionLocal()
    try:
        r_base_347 = TestRun(
            user_id=user_id,
            name="Run 4 Baseline",
            target_url="https://example.com/api",
            method="GET",
            test_type="constant",
            virtual_users=10,
            duration_seconds=10,
            status="completed",
            avg_rps=34.7,
            p50_latency_ms=195.0,
            p95_latency_ms=840.0,
            p99_latency_ms=990.0,
            error_rate=0.0,
            diagnostic_report={"health_score": 80},
        )
        r_cmp_343 = TestRun(
            user_id=user_id,
            name="Run 3 Compared",
            target_url="https://example.com/api",
            method="GET",
            test_type="gradual",
            virtual_users=10,
            duration_seconds=10,
            status="completed",
            avg_rps=34.3,
            p50_latency_ms=175.5,
            p95_latency_ms=756.0,
            p99_latency_ms=891.0,
            error_rate=0.0,
            diagnostic_report={"health_score": 85},
        )
        r_zero_base = TestRun(
            user_id=user_id,
            name="Zero Baseline",
            target_url="https://example.com/api",
            method="GET",
            test_type="constant",
            virtual_users=5,
            duration_seconds=5,
            status="failed",
            avg_rps=0.0,
            p50_latency_ms=0.0,
            p95_latency_ms=0.0,
            p99_latency_ms=0.0,
            error_rate=100.0,
            diagnostic_report=None,
        )
        r_partial_err = TestRun(
            user_id=user_id,
            name="Partial Error",
            target_url="https://example.com/api",
            method="GET",
            test_type="spike",
            virtual_users=15,
            duration_seconds=10,
            status="completed",
            avg_rps=25.0,
            p50_latency_ms=120.0,
            p95_latency_ms=400.0,
            p99_latency_ms=600.0,
            error_rate=25.0,
            diagnostic_report={"health_score": 45},
        )
        r_null_metrics = TestRun(
            user_id=user_id,
            name="Null Metrics",
            target_url="https://example.com/api",
            method="GET",
            test_type="stress",
            virtual_users=5,
            duration_seconds=5,
            status="stopped",
            avg_rps=None,
            p50_latency_ms=None,
            p95_latency_ms=None,
            p99_latency_ms=None,
            error_rate=None,
            diagnostic_report=None,
        )
        db.add_all([r_base_347, r_cmp_343, r_zero_base, r_partial_err, r_null_metrics])
        db.commit()
        for r in (r_base_347, r_cmp_343, r_zero_base, r_partial_err, r_null_metrics):
            db.refresh(r)
        ids = [r_base_347.id, r_cmp_343.id, r_zero_base.id, r_partial_err.id, r_null_metrics.id]
    finally:
        db.close()

    # 1. Exact Run #4 (34.7) vs Run #3 (34.3) -> -1.15% RPS delta, zero-error safe
    resp_4_3 = cmp_client.get(f"/api/tests/compare?ids={ids[0]},{ids[1]}", headers=headers)
    assert resp_4_3.status_code == 200
    data_4_3 = resp_4_3.json()
    assert data_4_3["baseline_id"] == ids[0]
    cmp_run = data_4_3["runs"][1]
    d = cmp_run["delta_vs_baseline"]
    assert d["avg_rps_pct"] == -1.15
    assert d["p50_latency_pct"] == -10.0
    assert d["p95_latency_pct"] == -10.0
    assert d["p99_latency_pct"] == -10.0
    assert d["error_rate_pp_diff"] == 0.0
    assert d["error_rate_rel_pct"] is None
    assert "summary" in data_4_3
    assert len(data_4_3["summary"]["improvements"]) >= 1
    assert "do not establish causation" in data_4_3["summary"]["methodology_note"]

    # 2. Zero-baseline + 100% error vs 25% error -> no ZeroDivisionError, -75.0 pp and -75.0% rel
    resp_zero = cmp_client.get(f"/api/tests/compare?ids={ids[2]},{ids[3]}", headers=headers)
    assert resp_zero.status_code == 200
    dz = resp_zero.json()["runs"][1]["delta_vs_baseline"]
    assert dz["avg_rps_pct"] is None
    assert dz["p95_latency_pct"] is None
    assert dz["error_rate_pp_diff"] == -75.0
    assert dz["error_rate_rel_pct"] == -75.0

    # 3. All 5 runs including null-metrics run
    resp_5 = cmp_client.get(f"/api/tests/compare?ids={','.join(map(str, ids))}", headers=headers)
    assert resp_5.status_code == 200
    assert len(resp_5.json()["runs"]) == 5
    null_run = resp_5.json()["runs"][4]
    assert null_run["avg_rps"] == 0.0
    assert null_run["delta_vs_baseline"]["error_rate_pp_diff"] == 0.0
