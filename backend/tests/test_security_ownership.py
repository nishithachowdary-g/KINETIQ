import os
import socket
from datetime import datetime, timedelta, timezone

import httpx
import jwt
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.config import DEFAULT_DEV_JWT_SECRET, Settings, get_settings
from app.core.rate_limit import SlidingWindowRateLimiter
from app.core.url_guard import TargetValidationError, apply_ip_pinning, resolve_and_pin_url
from app.db.database import Base, engine
from app.main import app


@pytest.fixture(scope="module")
def security_client():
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


def _register_and_token(client: TestClient, email: str, name: str) -> tuple[str, int]:
    resp = client.post(
        "/api/auth/register",
        json={"email": email, "full_name": name, "password": "StrongPassword123!"},
    )
    assert resp.status_code == 201
    data = resp.json()
    return data["access_token"], data["user"]["id"]


def test_cross_user_rest_ownership_and_ws_auth(security_client: TestClient):
    token_a, user_a_id = _register_and_token(security_client, "owner@kinetiq.dev", "Owner A")
    token_b, _ = _register_and_token(security_client, "attacker@kinetiq.dev", "Other B")

    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # User A creates a test run (using a public domain; we only need the persisted TestRun record)
    create_a = security_client.post(
        "/api/tests",
        headers=headers_a,
        json={
            "name": "User A Private Test",
            "target_url": "https://example.com/health",
            "method": "GET",
            "test_type": "constant",
            "virtual_users": 1,
            "duration_seconds": 1,
        },
    )
    assert create_a.status_code == 201
    test_a_id = create_a.json()["id"]

    # User B creates their own test run
    create_b = security_client.post(
        "/api/tests",
        headers=headers_b,
        json={
            "name": "User B Own Test",
            "target_url": "https://example.com/status",
            "method": "GET",
            "test_type": "constant",
            "virtual_users": 1,
            "duration_seconds": 1,
        },
    )
    assert create_b.status_code == 201
    test_b_id = create_b.json()["id"]

    # User B cannot see User A's test in list
    list_b = security_client.get("/api/tests", headers=headers_b)
    assert list_b.status_code == 200
    assert all(r["id"] != test_a_id for r in list_b.json())

    # User B cannot retrieve, stop, export, delete, or compare User A's test
    assert security_client.get(f"/api/tests/{test_a_id}", headers=headers_b).status_code == 404
    assert security_client.post(f"/api/tests/{test_a_id}/stop", headers=headers_b).status_code == 404
    assert security_client.get(f"/api/tests/{test_a_id}/report?format=json", headers=headers_b).status_code == 404
    assert security_client.delete(f"/api/tests/{test_a_id}", headers=headers_b).status_code == 404
    assert security_client.get(f"/api/tests/compare?ids={test_a_id},{test_b_id}", headers=headers_b).status_code == 404

    # WebSocket: invalid token -> 4401
    with security_client.websocket_connect(f"/ws/tests/{test_a_id}") as ws:
        ws.send_json({"type": "auth", "token": "not-a-valid-jwt"})
        with pytest.raises(WebSocketDisconnect) as exc_info:
            ws.receive_json()
        assert exc_info.value.code == 4401

    # WebSocket: expired JWT -> 4401
    settings = get_settings()
    expired_token = jwt.encode(
        {"sub": str(user_a_id), "exp": datetime.now(timezone.utc) - timedelta(minutes=5)},
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    with security_client.websocket_connect(f"/ws/tests/{test_a_id}") as ws:
        ws.send_json({"type": "auth", "token": expired_token})
        with pytest.raises(WebSocketDisconnect) as exc_info:
            ws.receive_json()
        assert exc_info.value.code == 4401

    # WebSocket: non-auth payload -> 4401
    with security_client.websocket_connect(f"/ws/tests/{test_a_id}") as ws:
        ws.send_json({"type": "ping"})
        with pytest.raises(WebSocketDisconnect) as exc_info:
            ws.receive_json()
        assert exc_info.value.code == 4401

    # WebSocket: User B valid JWT accessing User A's test -> 4403
    with security_client.websocket_connect(f"/ws/tests/{test_a_id}") as ws:
        ws.send_json({"type": "auth", "token": token_b})
        with pytest.raises(WebSocketDisconnect) as exc_info:
            ws.receive_json()
        assert exc_info.value.code == 4403

    # WebSocket: User A valid JWT accessing User A's test -> receives init
    with security_client.websocket_connect(f"/ws/tests/{test_a_id}") as ws:
        ws.send_json({"type": "auth", "token": token_a})
        init_msg = ws.receive_json()
        assert init_msg["type"] == "init"
        assert init_msg["test_id"] == test_a_id


def test_dns_rebinding_ip_pinning_and_redirect_blocking(monkeypatch):
    # 1. Domain resolving to a mix of public + private IP must be rejected
    def fake_mixed_getaddrinfo(host, port, proto=0):
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.12", port)),
        ]

    monkeypatch.setattr(socket, "getaddrinfo", fake_mixed_getaddrinfo)
    with pytest.raises(TargetValidationError):
        resolve_and_pin_url("https://rebind.example.com/api", allow_private=False)

    # 2. Domain resolving strictly to public IP pins the IP and sets SNI + Host
    def fake_public_getaddrinfo(host, port, proto=0):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_public_getaddrinfo)
    req = httpx.Request("GET", "https://api.example.com/v1/health")
    apply_ip_pinning(req, allow_private=False)
    assert req.url.host == "93.184.216.34"
    assert req.headers["host"] == "api.example.com"
    assert req.extensions["sni_hostname"] == "api.example.com"

    # 3. Redirect hop to cloud metadata IP is blocked
    redirect_req = httpx.Request("GET", "http://169.254.169.254/latest/meta-data/")
    with pytest.raises(TargetValidationError):
        apply_ip_pinning(redirect_req, allow_private=False)

    # 4. Redirect hop to another public domain updates Host and sni_hostname
    redirect_public = httpx.Request(
        "GET",
        "https://b.example.com/next",
        headers={"host": "a.example.com"},
    )
    apply_ip_pinning(redirect_public, allow_private=False)
    assert redirect_public.url.host == "93.184.216.34"
    assert redirect_public.headers["host"] == "b.example.com"
    assert redirect_public.extensions["sni_hostname"] == "b.example.com"

    # 5. DNS resolution failure (gaierror) MUST fail in APP_ENV=production AND in apply_ip_pinning()
    def fake_gaierror(host, port, proto=0):
        raise socket.gaierror("DNS lookup failed")

    monkeypatch.setattr(socket, "getaddrinfo", fake_gaierror)
    monkeypatch.setenv("APP_ENV", "production")
    get_settings.cache_clear()
    try:
        with pytest.raises(TargetValidationError):
            resolve_and_pin_url("https://nonexistent.example.com/api", allow_private=False)
    finally:
        monkeypatch.setenv("APP_ENV", "development")
        get_settings.cache_clear()

    # Even in development, apply_ip_pinning (outbound httpx path) rejects gaierror so httpx never does unpinned DNS
    unpinned_req = httpx.Request("GET", "https://nonexistent.example.com/api")
    with pytest.raises(TargetValidationError):
        apply_ip_pinning(unpinned_req, allow_private=False)

    # 6. Empty DNS answer is rejected
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, proto=0: [])
    with pytest.raises(TargetValidationError):
        resolve_and_pin_url("https://empty.example.com/api", allow_private=False)


@pytest.mark.asyncio
async def test_httpx_redirect_to_private_ip_is_blocked(monkeypatch):
    def fake_public_getaddrinfo(host, port, proto=0):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_public_getaddrinfo)

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "93.184.216.34":
            return httpx.Response(302, headers={"Location": "http://169.254.169.254/latest/meta-data/"})
        return httpx.Response(200, text="should-never-reach")

    async def hook(request: httpx.Request) -> None:
        apply_ip_pinning(request, allow_private=False)

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(
        transport=transport,
        follow_redirects=True,
        event_hooks={"request": [hook]},
    ) as client:
        with pytest.raises(TargetValidationError):
            await client.get("https://api.example.com/start")


def test_production_secret_validation_and_rate_limiter(security_client: TestClient):
    # Default or short JWT secret must fail in production
    prod_settings = Settings(app_env="production", jwt_secret_key=DEFAULT_DEV_JWT_SECRET)
    with pytest.raises(ValueError):
        prod_settings.validate_production_secrets()

    short_prod = Settings(app_env="production", jwt_secret_key="too-short")
    with pytest.raises(ValueError):
        short_prod.validate_production_secrets()

    # Valid 32+ char secret passes
    valid_prod = Settings(app_env="production", jwt_secret_key="x" * 40)
    valid_prod.validate_production_secrets()

    # Neon & standard PostgreSQL URLs normalize to postgresql+psycopg:// and preserve sslmode
    from sqlalchemy.engine import make_url

    neon_cfg = Settings(
        database_url="postgresql://neondb_owner:secret@ep-sample-123.us-east-2.aws.neon.tech/neondb?sslmode=require"
    )
    assert (
        neon_cfg.database_url
        == "postgresql+psycopg://neondb_owner:secret@ep-sample-123.us-east-2.aws.neon.tech/neondb?sslmode=require"
    )
    parsed_neon = make_url(neon_cfg.database_url)
    assert parsed_neon.drivername == "postgresql+psycopg"
    assert parsed_neon.query.get("sslmode") == "require"

    # Rate limiter blocks after limit
    limiter = SlidingWindowRateLimiter()
    limiter.check("test:key", limit=2, window_seconds=60)
    limiter.check("test:key", limit=2, window_seconds=60)
    with pytest.raises(HTTPException) as exc:
        limiter.check("test:key", limit=2, window_seconds=60)
    assert exc.value.status_code == 429

    # Security headers present on health response
    resp = security_client.get("/api/health")
    assert resp.headers.get("x-content-type-options") == "nosniff"
    assert resp.headers.get("x-frame-options") == "DENY"
    assert resp.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
