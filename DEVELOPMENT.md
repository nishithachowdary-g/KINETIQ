# KINETIQ Development Guide

## Prerequisites

- **Python** 3.11+ (tested on Python 3.15)
- **Node.js** 20+ & **npm** / **pnpm**
- **PostgreSQL** (optional for local dev; SQLite is used automatically when `DATABASE_URL` is not overridden)

## 1. Backend Setup

```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Health check: `http://localhost:8000/api/health`

## 2. Frontend Setup

```bash
cd frontend
npm install
npm run dev
```

Frontend dev server: `http://localhost:5173`

## 3. Running Tests

### Backend (Pytest)
```bash
cd backend
pytest -v
```

### Frontend (Vitest)
```bash
cd frontend
npm test
```

### End-to-End (Playwright)
Playwright automatically starts the isolated local mock target (`127.0.0.1:8099`), the FastAPI backend (`127.0.0.1:8000` with `ALLOW_PRIVATE_TARGETS=true` and `e2e_kinetiq.db`), and the Vite frontend (`127.0.0.1:5173`):

```bash
cd frontend
npx playwright install chromium   # first time only
npm run test:e2e
```

## 4. Safety Note for Local Target Testing

By default, `ALLOW_PRIVATE_TARGETS=false` blocks `localhost`, `127.0.0.1`, and private network ranges to prevent SSRF. To test a local API in a controlled environment, set `ALLOW_PRIVATE_TARGETS=true` in your local `.env` file (never commit `.env`).
