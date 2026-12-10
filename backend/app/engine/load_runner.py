import asyncio
import time
from array import array
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Set

import httpx
import numpy as np
from fastapi import WebSocket

from app.analytics.diagnostics import detect_anomalies, generate_diagnostic_report
from app.core.config import get_settings
from app.core.security import redact_headers
from app.core.url_guard import TargetValidationError, apply_ip_pinning, validate_target_url
from app.db.database import SessionLocal
from app.db.models import AnomalyEvent, MetricSnapshot, TestRun


def compute_target_vus(test_type: str, max_vus: int, elapsed: float, duration: float) -> int:
    """Calculate active virtual users for a given test profile at elapsed time."""
    if duration <= 0:
        return max_vus
    progress = min(1.0, max(0.0, elapsed / duration))

    if test_type == "gradual":
        # Linear ramp from 1 to max_vus over 80% of duration, hold at max_vus for final 20%
        ramp = min(1.0, progress / 0.8)
        return max(1, int(round(1 + (max_vus - 1) * ramp)))

    if test_type == "stress":
        # 4-step staircase: 25% -> 50% -> 75% -> 100%
        if progress < 0.25:
            return max(1, int(round(max_vus * 0.25)))
        if progress < 0.50:
            return max(1, int(round(max_vus * 0.50)))
        if progress < 0.75:
            return max(1, int(round(max_vus * 0.75)))
        return max_vus

    if test_type == "spike":
        # Baseline 20% -> sudden 100% spike between 30%-65% -> 20% recovery
        if 0.30 <= progress <= 0.65:
            return max_vus
        return max(1, int(round(max_vus * 0.2)))

    # Default: constant load
    return max_vus


class TelemetryHub:
    """Manages WebSocket subscribers per test_run_id."""

    def __init__(self) -> None:
        self._connections: Dict[int, Set[WebSocket]] = {}

    async def connect(self, test_id: int, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections.setdefault(test_id, set()).add(websocket)

    def register(self, test_id: int, websocket: WebSocket) -> None:
        self._connections.setdefault(test_id, set()).add(websocket)

    def disconnect(self, test_id: int, websocket: WebSocket) -> None:
        conns = self._connections.get(test_id)
        if conns and websocket in conns:
            conns.remove(websocket)
            if not conns:
                self._connections.pop(test_id, None)

    async def broadcast(self, test_id: int, payload: Dict[str, Any]) -> None:
        conns = list(self._connections.get(test_id, ()))
        if not conns:
            return
        dead: List[WebSocket] = []
        for ws in conns:
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(test_id, ws)


class LoadTestManager:
    """Coordinates async load test execution, cancellation, and persistence."""

    def __init__(self) -> None:
        self.hub = TelemetryHub()
        self._stop_events: Dict[int, asyncio.Event] = {}
        self._tasks: Dict[int, asyncio.Task[None]] = {}

    @property
    def active_count(self) -> int:
        return len([t for t in self._tasks.values() if not t.done()])

    def is_running(self, test_id: int) -> bool:
        task = self._tasks.get(test_id)
        return task is not None and not task.done()

    def request_stop(self, test_id: int) -> bool:
        event = self._stop_events.get(test_id)
        if event is not None:
            event.set()
            return True
        return False

    def start_test(
        self,
        test_id: int,
        target_url: str,
        method: str,
        headers: Optional[Dict[str, str]],
        body: Optional[Any],
        test_type: str,
        virtual_users: int,
        duration_seconds: int,
    ) -> None:
        stop_event = asyncio.Event()
        self._stop_events[test_id] = stop_event
        task = asyncio.create_task(
            self._execute_test(
                test_id=test_id,
                target_url=target_url,
                method=method,
                headers=headers or {},
                body=body,
                test_type=test_type,
                virtual_users=virtual_users,
                duration_seconds=duration_seconds,
                stop_event=stop_event,
            )
        )
        self._tasks[test_id] = task

    async def _execute_test(
        self,
        test_id: int,
        target_url: str,
        method: str,
        headers: Dict[str, str],
        body: Optional[Any],
        test_type: str,
        virtual_users: int,
        duration_seconds: int,
        stop_event: asyncio.Event,
    ) -> None:
        settings = get_settings()
        db = SessionLocal()

        all_latencies = array("d")
        status_counter: Counter[str] = Counter()
        total_requests = 0
        failed_requests = 0
        snapshots_data: List[Dict[str, Any]] = []

        # Per-second bucket
        bucket_lock = asyncio.Lock()
        bucket_latencies: List[float] = []
        bucket_errors = 0
        bucket_requests = 0

        try:
            # Validate URL again at execution time
            validate_target_url(target_url)

            run = db.query(TestRun).filter(TestRun.id == test_id).first()
            if not run:
                return
            run.status = "running"
            run.started_at = datetime.now(timezone.utc)
            db.commit()

            start_mono = time.monotonic()
            end_mono = start_mono + duration_seconds

            limits = httpx.Limits(
                max_connections=max(20, virtual_users + 10),
                max_keepalive_connections=max(10, virtual_users),
            )
            timeout = httpx.Timeout(settings.request_timeout_seconds)

            async def _validate_outbound_request(request: httpx.Request) -> None:
                apply_ip_pinning(request)

            async with httpx.AsyncClient(
                limits=limits,
                timeout=timeout,
                follow_redirects=True,
                event_hooks={"request": [_validate_outbound_request]},
            ) as client:
                async def virtual_user_worker(vu_index: int) -> None:
                    nonlocal total_requests, failed_requests, bucket_requests, bucket_errors
                    while not stop_event.is_set():
                        now_mono = time.monotonic()
                        if now_mono >= end_mono:
                            break

                        elapsed = now_mono - start_mono
                        desired_vus = compute_target_vus(test_type, virtual_users, elapsed, duration_seconds)
                        if vu_index >= desired_vus:
                            await asyncio.sleep(0.1)
                            continue

                        req_start = time.perf_counter()
                        is_error = False
                        status_key = "200"
                        try:
                            resp = await client.request(
                                method=method.upper(),
                                url=target_url,
                                headers=headers,
                                json=body if method.upper() in ("POST", "PUT") and body is not None else None,
                            )
                            status_key = str(resp.status_code)
                            if resp.status_code >= 400:
                                is_error = True
                        except TargetValidationError:
                            status_key = "BLOCKED"
                            is_error = True
                        except httpx.TimeoutException:
                            status_key = "TIMEOUT"
                            is_error = True
                        except httpx.RequestError:
                            status_key = "CONN_ERR"
                            is_error = True
                        except Exception:
                            status_key = "ERROR"
                            is_error = True

                        latency_ms = (time.perf_counter() - req_start) * 1000.0
                        async with bucket_lock:
                            total_requests += 1
                            bucket_requests += 1
                            all_latencies.append(latency_ms)
                            bucket_latencies.append(latency_ms)
                            status_counter[status_key] += 1
                            if is_error:
                                failed_requests += 1
                                bucket_errors += 1

                        # Small cooperative yield to prevent starving the event loop on fast local targets
                        await asyncio.sleep(0.01)

                async def metrics_collector() -> None:
                    nonlocal bucket_latencies, bucket_requests, bucket_errors
                    sec = 0
                    while True:
                        try:
                            await asyncio.wait_for(stop_event.wait(), timeout=1.0)
                            stopped_now = True
                        except asyncio.TimeoutError:
                            stopped_now = False

                        async with bucket_lock:
                            lats = bucket_latencies
                            reqs = bucket_requests
                            errs = bucket_errors
                            bucket_latencies = []
                            bucket_requests = 0
                            bucket_errors = 0

                        if stopped_now and reqs == 0:
                            break

                        sec += 1
                        elapsed = time.monotonic() - start_mono
                        active_vus = compute_target_vus(test_type, virtual_users, elapsed, duration_seconds)

                        if lats:
                            arr = np.array(lats, dtype=float)
                            avg_ms = float(np.mean(arr))
                            p50_ms = float(np.percentile(arr, 50))
                            p95_ms = float(np.percentile(arr, 95))
                            p99_ms = float(np.percentile(arr, 99))
                        else:
                            avg_ms = p50_ms = p95_ms = p99_ms = 0.0

                        err_rate = (errs / reqs * 100.0) if reqs > 0 else 0.0
                        snap = {
                            "elapsed_sec": sec,
                            "active_vus": active_vus,
                            "rps": float(reqs),
                            "avg_latency_ms": round(avg_ms, 2),
                            "p50_ms": round(p50_ms, 2),
                            "p95_ms": round(p95_ms, 2),
                            "p99_ms": round(p99_ms, 2),
                            "error_rate": round(err_rate, 2),
                            "request_count": reqs,
                            "error_count": errs,
                        }
                        snapshots_data.append(snap)

                        # Persist snapshot
                        db.add(MetricSnapshot(test_run_id=test_id, **snap))
                        db.commit()

                        # Broadcast live telemetry frame (consumed by 3D topology & charts)
                        await self.hub.broadcast(
                            test_id,
                            {
                                "type": "telemetry",
                                "test_id": test_id,
                                "status": "running",
                                "snapshot": snap,
                                "totals": {
                                    "total_requests": total_requests,
                                    "failed_requests": failed_requests,
                                    "error_rate": round((failed_requests / total_requests * 100.0) if total_requests else 0.0, 2),
                                },
                                "topology": {
                                    "edge_latency_ms": round(p50_ms * 0.25, 2),
                                    "api_latency_ms": round(p50_ms * 0.55, 2),
                                    "upstream_latency_ms": round(p50_ms * 0.20, 2),
                                    "throughput_rps": float(reqs),
                                    "health": "critical" if err_rate > 15 else ("degraded" if err_rate > 3 or p95_ms > 500 else "healthy"),
                                },
                            },
                        )

                        if stopped_now or time.monotonic() >= end_mono:
                            break

                workers = [asyncio.create_task(virtual_user_worker(i)) for i in range(virtual_users)]
                collector = asyncio.create_task(metrics_collector())

                await asyncio.gather(*workers, return_exceptions=True)
                stop_event.set()
                await collector

            # Finalize summary (expire session cache so external stop_test updates are visible)
            db.expire_all()
            run = db.query(TestRun).filter(TestRun.id == test_id).first()
            final_status = "stopped" if (run and run.status == "stopping") else "completed"
            if all_latencies:
                arr = np.array(all_latencies, dtype=float)
                avg_lat = float(np.mean(arr))
                min_lat = float(np.min(arr))
                max_lat = float(np.max(arr))
                p50_lat = float(np.percentile(arr, 50))
                p95_lat = float(np.percentile(arr, 95))
                p99_lat = float(np.percentile(arr, 99))
            else:
                avg_lat = min_lat = max_lat = p50_lat = p95_lat = p99_lat = 0.0

            rps_values = [s["rps"] for s in snapshots_data]
            avg_rps = float(np.mean(rps_values)) if rps_values else 0.0
            peak_rps = float(np.max(rps_values)) if rps_values else 0.0
            overall_err_rate = (failed_requests / total_requests * 100.0) if total_requests > 0 else 0.0

            anomalies = detect_anomalies(snapshots_data)
            summary_dict = {
                "total_requests": total_requests,
                "failed_requests": failed_requests,
                "avg_rps": round(avg_rps, 2),
                "peak_rps": round(peak_rps, 2),
                "avg_latency_ms": round(avg_lat, 2),
                "min_latency_ms": round(min_lat, 2),
                "max_latency_ms": round(max_lat, 2),
                "p50_latency_ms": round(p50_lat, 2),
                "p95_latency_ms": round(p95_lat, 2),
                "p99_latency_ms": round(p99_lat, 2),
                "error_rate": round(overall_err_rate, 2),
                "status_distribution": dict(status_counter),
            }
            diagnostic_report = generate_diagnostic_report(summary_dict, snapshots_data, anomalies)

            run = db.query(TestRun).filter(TestRun.id == test_id).first()
            if run:
                if run.status == "stopping":
                    final_status = "stopped"
                run.status = final_status
                run.completed_at = datetime.now(timezone.utc)
                for key, val in summary_dict.items():
                    setattr(run, key, val)
                run.diagnostic_report = diagnostic_report
                for anom in anomalies:
                    db.add(AnomalyEvent(test_run_id=test_id, **anom))
                db.commit()

            await self.hub.broadcast(
                test_id,
                {
                    "type": "completed",
                    "test_id": test_id,
                    "status": final_status,
                    "summary": summary_dict,
                    "anomalies": anomalies,
                    "diagnostic_report": diagnostic_report,
                },
            )

        except Exception as exc:
            run = db.query(TestRun).filter(TestRun.id == test_id).first()
            if run:
                run.status = "failed"
                run.error_message = str(exc)
                run.completed_at = datetime.now(timezone.utc)
                db.commit()
            await self.hub.broadcast(
                test_id,
                {
                    "type": "error",
                    "test_id": test_id,
                    "status": "failed",
                    "message": str(exc),
                },
            )
        finally:
            self._stop_events.pop(test_id, None)
            self._tasks.pop(test_id, None)
            db.close()


load_manager = LoadTestManager()
