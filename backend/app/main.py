import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.auth import router as auth_router
from app.api.health import router as health_router
from app.api.tests import router as tests_router
from app.core.config import get_settings
from app.core.security import decode_access_token
from app.db.database import Base, SessionLocal, engine
from app.db.models import TestRun, User
from app.engine.load_runner import load_manager

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.validate_production_secrets()
    if settings.app_env.lower() != "production":
        Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(
    title="KINETIQ API",
    description="AI-Powered API Performance & Intelligence Platform",
    version=settings.app_version,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, _exc: Exception):
    return JSONResponse(status_code=500, content={"detail": "Internal server error."})

app.include_router(health_router)
app.include_router(auth_router)
app.include_router(tests_router)


@app.websocket("/ws/tests/{test_id}")
async def test_telemetry_ws(websocket: WebSocket, test_id: int) -> None:
    await websocket.accept()

    token: str | None = None
    auth_header = websocket.headers.get("authorization")
    if auth_header and auth_header.lower().startswith("bearer "):
        token = auth_header.split(" ", 1)[1].strip()
    else:
        try:
            auth_msg = await asyncio.wait_for(websocket.receive_json(), timeout=5.0)
            if isinstance(auth_msg, dict) and auth_msg.get("type") == "auth":
                raw_token = auth_msg.get("token")
                if isinstance(raw_token, str) and raw_token.strip():
                    token = raw_token.strip()
        except Exception:
            await websocket.close(code=4401, reason="Unauthorized")
            return

    payload = decode_access_token(token) if token else None
    if payload is None or "sub" not in payload:
        await websocket.close(code=4401, reason="Unauthorized")
        return

    try:
        user_id = int(payload["sub"])
    except (TypeError, ValueError):
        await websocket.close(code=4401, reason="Unauthorized")
        return

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            await websocket.close(code=4401, reason="Unauthorized")
            return

        run = db.query(TestRun).filter(TestRun.id == test_id, TestRun.user_id == user.id).first()
        if not run:
            await websocket.close(code=4403, reason="Forbidden")
            return

        load_manager.hub.register(test_id, websocket)
        await websocket.send_json(
            {
                "type": "init",
                "test_id": test_id,
                "status": run.status,
                "snapshots": [
                    {
                        "elapsed_sec": s.elapsed_sec,
                        "active_vus": s.active_vus,
                        "rps": s.rps,
                        "avg_latency_ms": s.avg_latency_ms,
                        "p50_ms": s.p50_ms,
                        "p95_ms": s.p95_ms,
                        "p99_ms": s.p99_ms,
                        "error_rate": s.error_rate,
                        "request_count": s.request_count,
                        "error_count": s.error_count,
                    }
                    for s in run.snapshots
                ],
            }
        )
    finally:
        db.close()

    try:
        while True:
            # Keep socket alive and listen for client pings/close
            await websocket.receive_text()
    except WebSocketDisconnect:
        load_manager.hub.disconnect(test_id, websocket)
    except Exception:
        load_manager.hub.disconnect(test_id, websocket)
