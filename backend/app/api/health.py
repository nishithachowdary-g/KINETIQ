from datetime import datetime, timezone
from fastapi import APIRouter

from app.core.config import get_settings
from app.db.database import check_db_connection
from app.engine.load_runner import load_manager

router = APIRouter(prefix="/api/health", tags=["Health"])


@router.get("")
def health_check():
    settings = get_settings()
    db_ok = check_db_connection()
    return {
        "status": "healthy" if db_ok else "degraded",
        "service": settings.app_name,
        "version": settings.app_version,
        "environment": settings.app_env,
        "database": "connected" if db_ok else "disconnected",
        "active_tests": load_manager.active_count,
        "guardrails": {
            "allow_private_targets": settings.allow_private_targets,
            "max_virtual_users": settings.max_virtual_users,
            "max_duration_seconds": settings.max_duration_seconds,
            "max_concurrent_tests": settings.max_concurrent_tests,
        },
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/ready")
def readiness_check():
    db_ok = check_db_connection()
    return {"ready": db_ok}
