import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.db.database import Base, engine
from app.main import app


class _MockTargetHandler(BaseHTTPRequestHandler):
    """Lightweight local HTTP target for integration testing."""

    counter = 0
    lock = threading.Lock()

    def do_GET(self):
        if self.path == "/mixed":
            with self.lock:
                _MockTargetHandler.counter += 1
                idx = _MockTargetHandler.counter
            if idx % 4 == 0:
                self.send_response(500)
                self.end_headers()
                self.wfile.write(b'{"error":"simulated_failure"}')
                return
            time.sleep(0.015)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')
            return

        if self.path == "/slow":
            time.sleep(0.05)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")
            return

        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, format, *args):
        # Suppress HTTP server logs during pytest
        return


@pytest.fixture(scope="module")
def mock_target_url():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _MockTargetHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{port}"
    server.shutdown()
    server.server_close()


@pytest.fixture(scope="module")
def integration_client():
    os.environ["ALLOW_PRIVATE_TARGETS"] = "true"
    get_settings.cache_clear()

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as c:
        yield c
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    if os.path.exists("test_kinetiq.db"):
        os.remove("test_kinetiq.db")
    os.environ["ALLOW_PRIVATE_TARGETS"] = "false"
    get_settings.cache_clear()


def test_full_load_test_websocket_metrics_and_reports(integration_client: TestClient, mock_target_url: str):
    # 1. Register user
    reg = integration_client.post(
        "/api/auth/register",
        json={
            "email": "qa@kinetiq.dev",
            "full_name": "QA Engineer",
            "password": "SecureQaPassword123!",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 2. Launch a 3-second test against /mixed (25% 500 errors) with sensitive auth header
    create_resp = integration_client.post(
        "/api/tests",
        headers=headers,
        json={
            "name": "Integration Mixed Endpoint",
            "target_url": f"{mock_target_url}/mixed",
            "method": "GET",
            "headers": {"Authorization": "Bearer secret-target-token", "X-Trace": "qa-1"},
            "test_type": "constant",
            "virtual_users": 4,
            "duration_seconds": 3,
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    test_id = created["id"]
    # Verify secret header was redacted before persistence
    assert created["headers_redacted"]["Authorization"] == "***REDACTED***"
    assert created["headers_redacted"]["X-Trace"] == "qa-1"

    # 3. Connect WebSocket, authenticate via first message, and collect live telemetry until completed
    ws_messages = []
    with integration_client.websocket_connect(f"/ws/tests/{test_id}") as ws:
        ws.send_json({"type": "auth", "token": token})
        for _ in range(20):
            msg = ws.receive_json()
            ws_messages.append(msg)
            if msg.get("type") in ("completed", "error"):
                break

    msg_types = [m.get("type") for m in ws_messages]
    assert "init" in msg_types
    assert "telemetry" in msg_types
    assert "completed" in msg_types

    # 4. Verify persisted detail & metric accuracy
    detail_resp = integration_client.get(f"/api/tests/{test_id}", headers=headers)
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["status"] == "completed"
    assert detail["total_requests"] > 0
    assert detail["failed_requests"] > 0
    assert 0.0 < detail["error_rate"] < 100.0
    assert detail["avg_rps"] > 0
    assert detail["p50_latency_ms"] <= detail["p95_latency_ms"] <= detail["p99_latency_ms"]
    assert len(detail["snapshots"]) >= 1
    assert sum(s["request_count"] for s in detail["snapshots"]) == detail["total_requests"]
    assert sum(s["error_count"] for s in detail["snapshots"]) == detail["failed_requests"]
    assert detail["diagnostic_report"] is not None
    assert 0 <= detail["diagnostic_report"]["health_score"] <= 100

    # 5. Verify JSON, CSV, and Markdown report exports
    for fmt, expected_ct in [
        ("json", "application/json"),
        ("csv", "text/csv"),
        ("markdown", "text/markdown"),
    ]:
        rep = integration_client.get(f"/api/tests/{test_id}/report?format={fmt}", headers=headers)
        assert rep.status_code == 200
        assert expected_ct in rep.headers["content-type"]
        assert len(rep.text) > 20


def test_cooperative_cancellation_and_comparison(integration_client: TestClient, mock_target_url: str):
    login = integration_client.post(
        "/api/auth/login",
        json={"email": "qa@kinetiq.dev", "password": "SecureQaPassword123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    # Launch a 20-second test and cancel it early
    create_resp = integration_client.post(
        "/api/tests",
        headers=headers,
        json={
            "name": "Cancellation Check",
            "target_url": f"{mock_target_url}/slow",
            "method": "GET",
            "test_type": "gradual",
            "virtual_users": 4,
            "duration_seconds": 20,
        },
    )
    assert create_resp.status_code == 201
    test_id = create_resp.json()["id"]

    # Wait briefly for worker loop to start and send requests
    time.sleep(1.5)
    stop_resp = integration_client.post(f"/api/tests/{test_id}/stop", headers=headers)
    assert stop_resp.status_code == 200
    assert stop_resp.json()["stop_requested"] is True

    # Poll until finalized (should finish well under 20s)
    final_detail = None
    for _ in range(15):
        r = integration_client.get(f"/api/tests/{test_id}", headers=headers)
        data = r.json()
        if data["status"] in ("stopped", "completed", "failed"):
            final_detail = data
            break
        time.sleep(0.3)

    assert final_detail is not None
    assert final_detail["status"] == "stopped"
    assert final_detail["total_requests"] > 0

    # Compare the two runs
    runs_resp = integration_client.get("/api/tests", headers=headers)
    assert runs_resp.status_code == 200
    runs = runs_resp.json()
    assert len(runs) >= 2

    cmp_resp = integration_client.get(
        f"/api/tests/compare?ids={runs[0]['id']},{runs[1]['id']}",
        headers=headers,
    )
    assert cmp_resp.status_code == 200
    assert len(cmp_resp.json()["runs"]) == 2
