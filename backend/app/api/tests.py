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


def _safe_num(value: Optional[float]) -> float:
    return float(value) if value is not None else 0.0


def _pct_delta(current: float, base: float) -> Optional[float]:
    if base <= 0.0:
        return None
    return round(((current - base) / base) * 100.0, 2)


def _build_comparison_summary(baseline: Dict[str, Any], runs: List[Dict[str, Any]]) -> Dict[str, Any]:
    improvements: List[str] = []
    regressions: List[str] = []
    reliability_changes: List[str] = []
    tail_changes: List[str] = []

    for r in runs:
        if r["id"] == baseline["id"]:
            continue
        d = r["delta_vs_baseline"]
        label = f"Run #{r['id']} ({r['name']})"

        # Throughput
        if d["avg_rps_pct"] is not None:
            if d["avg_rps_pct"] >= 2.0:
                improvements.append(f"{label}: Avg RPS higher by +{d['avg_rps_pct']}% (+{d['avg_rps_diff']} RPS).")
            elif d["avg_rps_pct"] <= -2.0:
                regressions.append(f"{label}: Avg RPS lower by {d['avg_rps_pct']}% ({d['avg_rps_diff']} RPS).")

        # P50 / P95 / P99 Latency
        if d["p95_latency_pct"] is not None:
            if d["p95_latency_pct"] <= -5.0:
                improvements.append(f"{label}: P95 latency improved by {d['p95_latency_pct']}% ({d['p95_latency_diff']}ms).")
                tail_changes.append(f"{label} reduced P95 tail latency by {abs(d['p95_latency_diff']):.1f}ms.")
            elif d["p95_latency_pct"] >= 5.0:
                regressions.append(f"{label}: P95 latency increased by +{d['p95_latency_pct']}% (+{d['p95_latency_diff']}ms).")
                tail_changes.append(f"{label} elevated P95 tail latency by +{d['p95_latency_diff']:.1f}ms.")

        if d["p99_latency_pct"] is not None and abs(d["p99_latency_pct"]) >= 5.0:
            direction = "decreased" if d["p99_latency_pct"] < 0 else "increased"
            tail_changes.append(
                f"{label}: P99 latency {direction} by {d['p99_latency_pct']:+.2f}% ({d['p99_latency_diff']:+.2f}ms)."
            )

        # Error Rate (percentage points)
        pp = d["error_rate_pp_diff"]
        if pp <= -0.5:
            improvements.append(f"{label}: Error rate lower by {pp:+.2f} pp.")
            reliability_changes.append(f"{label} improved reliability ({pp:+.2f} pp error rate vs baseline).")
        elif pp >= 0.5:
            regressions.append(f"{label}: Error rate higher by +{pp:.2f} pp.")
            reliability_changes.append(f"{label} degraded reliability (+{pp:.2f} pp error rate vs baseline).")

    if not reliability_changes:
        reliability_changes.append("Error rates remained within ±0.50 pp across compared runs.")
    if not tail_changes:
        tail_changes.append("P95 and P99 tail latencies remained within ±5% of baseline.")

    return {
        "improvements": improvements,
        "regressions": regressions,
        "reliability_changes": reliability_changes,
        "tail_latency_changes": tail_changes,
        "methodology_note": (
            "Observed deltas compare stored historical metrics against the selected baseline run "
            "and do not establish causation across different times, targets, or traffic profiles."
        ),
    }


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

    # Deduplicate while preserving user-selected order (first ID = baseline)
    seen: set[int] = set()
    unique_ids = [i for i in id_list if not (i in seen or seen.add(i))]

    if len(unique_ids) < 2 or len(unique_ids) > 5:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Provide between 2 and 5 unique test IDs to compare.")

    runs = (
        db.query(TestRun)
        .filter(TestRun.user_id == current_user.id, TestRun.id.in_(unique_ids))
        .all()
    )
    if len(runs) < 2:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="At least two matching test runs are required.")

    runs_by_id = {r.id: r for r in runs}
    ordered = [runs_by_id[i] for i in unique_ids if i in runs_by_id]

    baseline = ordered[0]
    base_rps = _safe_num(baseline.avg_rps)
    base_p50 = _safe_num(baseline.p50_latency_ms)
    base_p95 = _safe_num(baseline.p95_latency_ms)
    base_p99 = _safe_num(baseline.p99_latency_ms)
    base_err = _safe_num(baseline.error_rate)

    comparisons = []
    for r in ordered:
        cur_rps = _safe_num(r.avg_rps)
        cur_p50 = _safe_num(r.p50_latency_ms)
        cur_p95 = _safe_num(r.p95_latency_ms)
        cur_p99 = _safe_num(r.p99_latency_ms)
        cur_err = _safe_num(r.error_rate)
        err_pp = round(cur_err - base_err, 2)

        comparisons.append(
            {
                "id": r.id,
                "name": r.name,
                "test_type": r.test_type,
                "virtual_users": r.virtual_users,
                "avg_rps": cur_rps,
                "p50_latency_ms": cur_p50,
                "p95_latency_ms": cur_p95,
                "p99_latency_ms": cur_p99,
                "error_rate": cur_err,
                "health_score": (r.diagnostic_report or {}).get("health_score"),
                "delta_vs_baseline": {
                    "avg_rps_pct": _pct_delta(cur_rps, base_rps),
                    "avg_rps_diff": round(cur_rps - base_rps, 2),
                    "p50_latency_pct": _pct_delta(cur_p50, base_p50),
                    "p50_latency_diff": round(cur_p50 - base_p50, 2),
                    "p95_latency_pct": _pct_delta(cur_p95, base_p95),
                    "p95_latency_diff": round(cur_p95 - base_p95, 2),
                    "p99_latency_pct": _pct_delta(cur_p99, base_p99),
                    "p99_latency_diff": round(cur_p99 - base_p99, 2),
                    "error_rate_pp_diff": err_pp,
                    "error_rate_rel_pct": _pct_delta(cur_err, base_err),
                    "error_rate_diff": err_pp,
                },
            }
        )

    return {
        "baseline_id": baseline.id,
        "runs": comparisons,
        "summary": _build_comparison_summary(comparisons[0], comparisons),
    }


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
