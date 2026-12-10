# KINETIQ Architecture

## System Overview

KINETIQ follows a decoupled client-server architecture optimized for low-overhead local development (8GB RAM friendly) and free-tier cloud deployment.

```
┌─────────────────────────────────────────────────────────────────────────┐
│                         Frontend (React + Vite)                         │
│  ┌────────────────────┐  ┌─────────────────────┐  ┌──────────────────┐  │
│  │  Command Center    │  │  3D Topology (R3F)  │  │  Diagnostics &   │  │
│  │  Endpoint Builder  │  │  Live Particle Flow │  │  History / Diff  │  │
│  └─────────┬──────────┘  └──────────▲──────────┘  └────────▲─────────┘  │
└────────────┼────────────────────────┼──────────────────────┼────────────┘
             │ HTTP/REST              │ WebSocket (/ws/tests/{id})
┌────────────▼────────────────────────┴──────────────────────┴────────────┐
│                       Backend (FastAPI + asyncio)                       │
│  ┌──────────────┐  ┌───────────────────┐  ┌──────────────────────────┐  │
│  │ Auth & Guard │  │ Async Load Runner │  │ Analytics & Diagnostics  │  │
│  │ JWT + SSRF   │  │ Constant/Gradual/ │  │ NumPy + Pandas +         │  │
│  │ Protection   │  │ Stress/Spike      │  │ Scikit-learn Isolation   │  │
│  └──────┬───────┘  └─────────┬─────────┘  └────────────┬─────────────┘  │
│         └────────────────────┴─────────────────────────┘                │
│                              │ SQLAlchemy 2.0                           │
│                    ┌─────────▼──────────┐                               │
│                    │ PostgreSQL / SQLite │                              │
│                    └────────────────────┘                               │
└─────────────────────────────────────────────────────────────────────────┘
```

## Backend Components (`backend/app/`)

1. **`core/config.py`**: Pydantic-settings configuration loading environment variables, safety caps (`MAX_VIRTUAL_USERS`, `MAX_DURATION_SECONDS`), and database URL.
2. **`core/security.py`**: JWT token issuance/verification and PBKDF2-HMAC-SHA256 password hashing (stdlib-backed, zero C-extension friction), plus header redaction for logs and persistence.
3. **`core/url_guard.py`**: SSRF and DNS-rebinding-safe target validator. Resolves all DNS records, rejects loopback (`127.0.0.1`, `::1`, `::ffff:127.0.0.1`), private RFC 1918 networks, link-local, and cloud metadata IPs (`169.254.169.254`), and pins the validated IP on outbound `httpx.Request` objects (preserving `Host` and TLS `sni_hostname`) on both initial requests and redirect hops. In `APP_ENV=production` and on every outbound `httpx` request (`require_pinning=True`), DNS resolution failures (`socket.gaierror`) or empty DNS answers strictly reject the request so `httpx` never performs an unpinned fallback lookup.
4. **`core/rate_limit.py` & `core/config.py`**: Sliding-window rate limiting on auth and test creation, per-user and global concurrency caps, and fail-fast production JWT secret enforcement (`APP_ENV=production`).
5. **`alembic/` & `db/`**: SQLAlchemy models (`User`, `TestRun`, `MetricSnapshot`, `AnomalyEvent`) with Alembic migrations supporting both PostgreSQL (`postgresql+psycopg://...`) and SQLite (`sqlite:///./kinetiq.db`).
5. **`engine/load_runner.py`**: Asynchronous HTTP traffic engine built on `httpx.AsyncClient`. Computes per-second aggregates (RPS, avg/min/max, P50/P95/P99 latency, error rate, status breakdown) and broadcasts live telemetry frames over WebSockets. Supports immediate cooperative cancellation via `asyncio.Event` and flushes partial-second buckets on stop.
6. **`main.py` (`/ws/tests/{test_id}`)**: WebSocket telemetry endpoint using first-message JWT authentication (`{"type": "auth", "token": "..."}`) — keeping tokens out of URLs/logs — and verifying `TestRun.user_id == user.id` before subscribing to live updates (closing with `4401` on invalid/missing auth and `4403` on unauthorized test access).
7. **`analytics/diagnostics.py`**: Runs `IsolationForest` and rolling Z-score anomaly detection over test time-series, calculates tail amplification and saturation metrics, and generates deterministic diagnostic findings and downloadable reports.

## Frontend Components (`frontend/src/`)

1. **Design System**: Obsidian-black (`#06070B`) and deep charcoal (`#0D1017`) surfaces, electric violet (`#8B5CF6`) and cyan (`#06B6D4`) accents, `Space Grotesk` / `Inter` / `JetBrains Mono` typography.
2. **3D Infrastructure Scene (`components/three/InfrastructureScene.tsx`)**:
   - Renders Traffic Generator, Edge Gateway, Target API, and Downstream Service nodes.
   - Maps live WebSocket `rps`, `p95_ms`, `error_rate`, and `active_vus` directly to particle velocity, spawn density, and material emissive colors.
   - Supports click-to-inspect node selection with smooth camera transitions and `OrbitControls`.
3. **Telemetry & Reporting Views**: Live Recharts time-series, anomaly timeline, diagnostic findings, historical run comparison, and report export.
