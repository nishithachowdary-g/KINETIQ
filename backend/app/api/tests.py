import csv
import io
import json
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user
from app.api.schemas import TestRunCreate, TestRunDetailResponse, TestRunSummaryResponse
from app.core.config import get_settings
from app.core.rate_limit import rate_limiter
from app.core.security import redact_headers
from app.core.url_guard import TargetValidationError, validate_target_url
from app.db.database import get_db
from app.db.models import TestRun, User
from app.engine.load_runner import load_manager

router = APIRouter(prefix="/api/tests", tags=["Performance Tests"])


@router.post("", response_model=TestRunDetailResponse, status_code=status.HTTP_201_CREATED)
async def create_and_start_test(
    payload: TestRunCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TestRunDetailResponse:
    settings = get_settings()
    rate_limiter.check(f"tests:create:{current_user.id}", settings.rate_limit_tests_per_minute)

    if payload.virtual_users > settings.max_virtual_users:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"virtual_users cannot exceed {settings.max_virtual_users}.",
        )
    if payload.duration_seconds > settings.max_duration_seconds:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"duration_seconds cannot exceed {settings.max_duration_seconds}.",
        )
    user_active = (
        db.query(TestRun)
        .filter(
            TestRun.user_id == current_user.id,
            TestRun.status.in_(["queued", "running", "stopping"]),
        )
        .count()
    )
    if user_active >= settings.max_user_concurrent_tests:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Per-user concurrent test limit ({settings.max_user_concurrent_tests}) reached.",
        )
    if load_manager.active_count >= settings.max_concurrent_tests:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Maximum concurrent tests ({settings.max_concurrent_tests}) reached. Stop or wait for an active run.",
        )

    try:
        validated_url = validate_target_url(payload.target_url)
    except TargetValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    run = TestRun(
        user_id=current_user.id,
        name=payload.name.strip(),
        target_url=validated_url,
        method=payload.method,
        headers_redacted=redact_headers(payload.headers),
        request_body=payload.request_body,
        test_type=payload.test_type,
        virtual_users=payload.virtual_users,
        duration_seconds=payload.duration_seconds,
        status="queued",
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    load_manager.start_test(
        test_id=run.id,
        target_url=validated_url,
        method=payload.method,
        headers=payload.headers,
        body=payload.request_body,
        test_type=payload.test_type,
        virtual_users=payload.virtual_users,
        duration_seconds=payload.duration_seconds,
    )

    return TestRunDetailResponse.model_validate(run)


@router.get("", response_model=List[TestRunSummaryResponse])
def list_tests(
    limit: int = Query(default=30, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[TestRunSummaryResponse]:
    runs = (
        db.query(TestRun)
        .filter(TestRun.user_id == current_user.id)
        .order_by(TestRun.created_at.desc())
        .limit(limit)
        .all()
    )
    return [TestRunSummaryResponse.model_validate(r) for r in runs]


@router.get("/compare")
def compare_tests(
    ids: str = Query(..., description="Comma-separated test IDs, e.g. 1,2"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    try:
        id_list = [int(x.strip()) for x in ids.split(",") if x.strip()]
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid test ID list.")

    if len(id_list) < 2 or len(id_list) > 5:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Provide between 2 and 5 test IDs to compare.")

    runs = (
        db.query(TestRun)
        .filter(TestRun.user_id == current_user.id, TestRun.id.in_(id_list))
        .all()
    )
    if len(runs) < 2:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="At least two matching test runs are required.")

    runs_by_id = {r.id: r for r in runs}
    ordered = [runs_by_id[i] for i in id_list if i in runs_by_id]

    baseline = ordered[0]
    comparisons = []
    for r in ordered:
        comparisons.append(
            {
                "id": r.id,
                "name": r.name,
                "test_type": r.test_type,
                "virtual_users": r.virtual_users,
                "avg_rps": r.avg_rps,
                "p50_latency_ms": r.p50_latency_ms,
                "p95_latency_ms": r.p95_latency_ms,
                "p99_latency_ms": r.p99_latency_ms,
                "error_rate": r.error_rate,
                "health_score": (r.diagnostic_report or {}).get("health_score"),
                "delta_vs_baseline": {
                    "avg_rps_pct": round(((r.avg_rps - baseline.avg_rps) / baseline.avg_rps * 100.0), 2)
                    if baseline.avg_rps > 0
                    else 0.0,
                    "p95_latency_pct": round(((r.p95_latency_ms - baseline.p95_latency_ms) / baseline.p95_latency_ms * 100.0), 2)
                    if baseline.p95_latency_ms > 0
                    else 0.0,
                    "error_rate_diff": round(r.error_rate - baseline.error_rate, 2),
                },
            }
        )

    return {"baseline_id": baseline.id, "runs": comparisons}


@router.get("/{test_id}", response_model=TestRunDetailResponse)
def get_test_detail(
    test_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TestRunDetailResponse:
    run = (
        db.query(TestRun)
        .options(selectinload(TestRun.snapshots), selectinload(TestRun.anomalies))
        .filter(TestRun.id == test_id, TestRun.user_id == current_user.id)
        .first()
    )
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Test run not found.")
    return TestRunDetailResponse.model_validate(run)


@router.post("/{test_id}/stop")
def stop_test(
    test_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    run = db.query(TestRun).filter(TestRun.id == test_id, TestRun.user_id == current_user.id).first()
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Test run not found.")

    stopped = load_manager.request_stop(test_id)
    if stopped:
        run.status = "stopping"
        db.commit()
    return {"test_id": test_id, "stop_requested": stopped, "status": run.status}


@router.delete("/{test_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_test(
    test_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    run = db.query(TestRun).filter(TestRun.id == test_id, TestRun.user_id == current_user.id).first()
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Test run not found.")
    if load_manager.is_running(test_id):
        load_manager.request_stop(test_id)
    db.delete(run)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{test_id}/report")
def download_report(
    test_id: int,
    format: str = Query(default="json", pattern="^(json|markdown|csv)$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    run = db.query(TestRun).filter(TestRun.id == test_id, TestRun.user_id == current_user.id).first()
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Test run not found.")

    detail = TestRunDetailResponse.model_validate(run).model_dump(mode="json")

    if format == "json":
        return Response(
            content=json.dumps(detail, indent=2),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="kinetiq-report-{test_id}.json"'},
        )

    if format == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["elapsed_sec", "active_vus", "rps", "avg_latency_ms", "p50_ms", "p95_ms", "p99_ms", "error_rate", "request_count", "error_count"])
        for snap in detail.get("snapshots", []):
            writer.writerow([
                snap["elapsed_sec"],
                snap["active_vus"],
                snap["rps"],
                snap["avg_latency_ms"],
                snap["p50_ms"],
                snap["p95_ms"],
                snap["p99_ms"],
                snap["error_rate"],
                snap["request_count"],
                snap["error_count"],
            ])
        return Response(
            content=buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="kinetiq-report-{test_id}.csv"'},
        )

    # Markdown format
    diag = detail.get("diagnostic_report") or {}
    findings_md = "\n".join(
        f"- **[{f['severity'].upper()}] {f['title']}**: {f['evidence']} _Recommendation:_ {f['recommendation']}"
        for f in diag.get("findings", [])
    )
    anomalies_md = "\n".join(
        f"- `t+{a['elapsed_sec']}s` [{a['severity'].upper()}] {a['description']}"
        for a in detail.get("anomalies", [])
    ) or "- No statistical anomalies detected."

    md = f"""# KINETIQ Performance Diagnostic Report — {detail['name']}

- **Test ID:** {detail['id']}
- **Target:** `{detail['method']} {detail['target_url']}`
- **Profile:** `{detail['test_type']}` | **VUs:** {detail['virtual_users']} | **Duration:** {detail['duration_seconds']}s
- **Status:** {detail['status']}
- **Health Score:** {diag.get('health_score', 'N/A')}/100 (Grade {diag.get('grade', 'N/A')})

## Key Metrics
| Metric | Value |
| --- | --- |
| Total Requests | {detail['total_requests']} |
| Failed Requests | {detail['failed_requests']} |
| Avg / Peak RPS | {detail['avg_rps']} / {detail['peak_rps']} |
| P50 / P95 / P99 Latency | {detail['p50_latency_ms']}ms / {detail['p95_latency_ms']}ms / {detail['p99_latency_ms']}ms |
| Error Rate | {detail['error_rate']}% |

## Executive Summary
{diag.get('summary', 'No summary available.')}

## Diagnostic Findings
{findings_md or '- No findings recorded.'}

## Detected Anomalies
{anomalies_md}
"""
    return Response(
        content=md,
        media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="kinetiq-report-{test_id}.md"'},
    )
