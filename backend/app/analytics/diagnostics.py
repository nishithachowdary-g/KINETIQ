from typing import Any, Dict, List

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest


def detect_anomalies(snapshots: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Run statistical Z-score and Scikit-learn IsolationForest anomaly detection on telemetry snapshots."""
    if len(snapshots) < 4:
        return []

    df = pd.DataFrame(snapshots).sort_values("elapsed_sec").reset_index(drop=True)
    anomalies: List[Dict[str, Any]] = []
    seen_keys: set[tuple[int, str]] = set()

    # 1. Univariate robust Z-score detection for key metrics
    monitored_metrics = [
        ("p95_ms", "P95 Latency Spike", "ms"),
        ("avg_latency_ms", "Average Latency Spike", "ms"),
        ("error_rate", "Error Rate Surge", "%"),
    ]

    for col, label, unit in monitored_metrics:
        if col not in df.columns:
            continue
        series = df[col].astype(float)
        median = float(series.median())
        mad = float(np.median(np.abs(series - median)))
        std = float(series.std(ddof=0))
        scale = max(1.4826 * mad, std, 1e-6)

        for idx, row in df.iterrows():
            val = float(row[col])
            if col == "error_rate" and val <= 1.0:
                continue
            if col in ("p95_ms", "avg_latency_ms") and val < max(median * 1.4, 50.0):
                continue

            z_score = (val - median) / scale
            if z_score >= 2.2:
                elapsed = int(row["elapsed_sec"])
                key = (elapsed, col)
                if key in seen_keys:
                    continue
                seen_keys.add(key)

                severity = "critical" if z_score >= 4.0 or (col == "error_rate" and val >= 20.0) else (
                    "high" if z_score >= 3.0 else "medium"
                )
                anomalies.append(
                    {
                        "elapsed_sec": elapsed,
                        "metric_name": col,
                        "severity": severity,
                        "score": round(float(z_score), 2),
                        "observed_value": round(val, 2),
                        "baseline_value": round(median, 2),
                        "description": (
                            f"{label} at t+{elapsed}s: observed {val:.1f}{unit} "
                            f"vs baseline {median:.1f}{unit} (z={z_score:.2f})."
                        ),
                    }
                )

    # 2. Multivariate IsolationForest detection when enough samples exist
    if len(df) >= 6:
        feature_cols = ["avg_latency_ms", "p95_ms", "rps", "error_rate"]
        features = df[feature_cols].fillna(0.0).to_numpy(dtype=float)

        # Only run if there is variance in features
        if np.any(np.std(features, axis=0) > 1e-6):
            iso = IsolationForest(
                n_estimators=64,
                contamination=min(0.15, max(0.05, 2.0 / len(df))),
                random_state=42,
            )
            preds = iso.fit_predict(features)
            scores = -iso.decision_function(features)

            baseline_p95 = float(df["p95_ms"].median())
            for idx, pred in enumerate(preds):
                if pred == -1:
                    elapsed = int(df.iloc[idx]["elapsed_sec"])
                    # Skip if already captured at this timestamp
                    if any(a["elapsed_sec"] == elapsed for a in anomalies):
                        continue
                    obs_p95 = float(df.iloc[idx]["p95_ms"])
                    obs_err = float(df.iloc[idx]["error_rate"])
                    obs_rps = float(df.iloc[idx]["rps"])
                    anom_score = float(scores[idx])
                    severity = "high" if obs_err > 5.0 or obs_p95 > baseline_p95 * 1.8 else "medium"
                    anomalies.append(
                        {
                            "elapsed_sec": elapsed,
                            "metric_name": "multivariate_state",
                            "severity": severity,
                            "score": round(anom_score, 3),
                            "observed_value": round(obs_p95, 2),
                            "baseline_value": round(baseline_p95, 2),
                            "description": (
                                f"Multivariate anomaly (IsolationForest) at t+{elapsed}s: "
                                f"P95={obs_p95:.1f}ms, RPS={obs_rps:.1f}, Error={obs_err:.1f}%."
                            ),
                        }
                    )

    anomalies.sort(key=lambda item: item["elapsed_sec"])
    return anomalies


def generate_diagnostic_report(
    test_summary: Dict[str, Any],
    snapshots: List[Dict[str, Any]],
    anomalies: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Generate deterministic, actionable performance diagnostics from test telemetry."""
    p50 = float(test_summary.get("p50_latency_ms") or 0.0)
    p95 = float(test_summary.get("p95_latency_ms") or 0.0)
    p99 = float(test_summary.get("p99_latency_ms") or 0.0)
    avg_lat = float(test_summary.get("avg_latency_ms") or 0.0)
    error_rate = float(test_summary.get("error_rate") or 0.0)
    avg_rps = float(test_summary.get("avg_rps") or 0.0)
    peak_rps = float(test_summary.get("peak_rps") or 0.0)
    total_requests = int(test_summary.get("total_requests") or 0)
    status_dist: Dict[str, int] = test_summary.get("status_distribution") or {}

    findings: List[Dict[str, Any]] = []
    score = 100.0
    error_penalty = 0.0
    tail_penalty = 0.0
    degradation_penalty = 0.0
    anomaly_penalty = 0.0

    # 1. Error Rate Assessment
    if error_rate > 0:
        error_penalty = round(min(45.0, error_rate * 2.2), 1)
        score -= error_penalty
        rate_limited = sum(cnt for code, cnt in status_dist.items() if str(code) == "429")
        server_errors = sum(cnt for code, cnt in status_dist.items() if str(code).startswith("5"))
        network_errors = sum(cnt for code, cnt in status_dist.items() if str(code) in ("TIMEOUT", "CONN_ERR", "ERROR"))

        if rate_limited > 0:
            findings.append(
                {
                    "title": "Upstream Rate Limiting Triggered (HTTP 429)",
                    "classification": "confirmed_symptom",
                    "severity": "high",
                    "observed_behaviour": "Target API rejected requests with HTTP 429 Too Many Requests.",
                    "evidence": f"{rate_limited} requests returned HTTP 429 ({error_rate:.2f}% total error rate).",
                    "possible_explanation": "API gateway or WAF token-bucket / sliding-window quota was exceeded by concurrent virtual users.",
                    "recommendation": (
                        "Verify API gateway token-bucket limits or reduce virtual user concurrency "
                        "to stay within expected tenant burst quotas."
                    ),
                }
            )
        if server_errors > 0:
            findings.append(
                {
                    "title": "Server-Side 5xx Failures Under Load",
                    "classification": "confirmed_symptom",
                    "severity": "critical" if error_rate >= 5.0 else "high",
                    "observed_behaviour": "Target API returned HTTP 5xx server error responses during traffic execution.",
                    "evidence": f"{server_errors} requests failed with 5xx responses across {total_requests} total requests.",
                    "possible_explanation": "Application worker threads, upstream dependencies, or database connection pools saturated under concurrency.",
                    "recommendation": (
                        "Inspect application worker pool saturation, upstream timeouts, and database connection pool limits."
                    ),
                }
            )
        if network_errors > 0:
            findings.append(
                {
                    "title": "Connection Timeouts or Socket Saturation",
                    "classification": "confirmed_symptom",
                    "severity": "critical",
                    "observed_behaviour": "Outbound HTTP requests timed out or encountered TCP connection resets.",
                    "evidence": f"{network_errors} requests failed due to network timeouts or connection resets.",
                    "possible_explanation": "Server accept-backlog overflow, exhausted keep-alive slots, or stalled upstream I/O.",
                    "recommendation": (
                        "Check keep-alive connection limits, OS ephemeral port exhaustion, and reverse proxy backlog settings."
                    ),
                }
            )
        if rate_limited == 0 and server_errors == 0 and network_errors == 0:
            findings.append(
                {
                    "title": "Non-2xx Client Responses Detected",
                    "classification": "confirmed_symptom",
                    "severity": "medium",
                    "observed_behaviour": "Requests completed with 4xx client error status codes.",
                    "evidence": f"Error rate reached {error_rate:.2f}% with status codes {status_dist}.",
                    "possible_explanation": "Missing/invalid auth headers, malformed request body, or incorrect endpoint path.",
                    "recommendation": "Verify endpoint authentication headers, payload schema, and route parameters.",
                }
            )

    # 2. Tail Latency Amplification
    tail_ratio = (p99 / p50) if p50 > 1.0 else 1.0
    if tail_ratio >= 3.0 and p99 > 80.0:
        tail_penalty = round(min(20.0, (tail_ratio - 2.0) * 4.5), 1)
        score -= tail_penalty
        findings.append(
            {
                "title": "Severe Tail Latency Amplification",
                "classification": "confirmed_symptom",
                "severity": "high" if tail_ratio >= 4.5 else "medium",
                "observed_behaviour": "Worst-case (P99) latency diverged sharply from median (P50) response time.",
                "evidence": f"P99 ({p99:.1f}ms) is {tail_ratio:.1f}x higher than P50 ({p50:.1f}ms).",
                "possible_explanation": "Request queuing behind slow workers, garbage collection pauses, or lock contention on shared resources.",
                "recommendation": "Profile slow percentile traces, async event-loop blocking calls, and DB lock waits.",
            }
        )
    elif p95 > 500.0:
        tail_penalty = 12.0
        score -= tail_penalty
        findings.append(
            {
                "title": "Elevated P95 Response Latency",
                "classification": "confirmed_symptom",
                "severity": "medium",
                "observed_behaviour": "95th percentile response time exceeded 500ms threshold.",
                "evidence": f"P95 latency reached {p95:.1f}ms (average {avg_lat:.1f}ms).",
                "possible_explanation": "Uncached expensive computation, slow database queries, or cold upstream connections.",
                "recommendation": "Add response caching, optimize slow database queries, or scale horizontally.",
            }
        )

    # 3. Throughput Saturation / Degradation
    if len(snapshots) >= 5:
        df = pd.DataFrame(snapshots).sort_values("elapsed_sec")
        mid = len(df) // 2
        first_half_lat = float(df.iloc[:mid]["p95_ms"].mean())
        second_half_lat = float(df.iloc[mid:]["p95_ms"].mean())
        if first_half_lat > 10.0 and second_half_lat > first_half_lat * 1.6:
            degradation_penalty = 10.0
            score -= degradation_penalty
            findings.append(
                {
                    "title": "Progressive Latency Degradation Over Time",
                    "classification": "confirmed_symptom",
                    "severity": "medium",
                    "observed_behaviour": "Response times climbed steadily across the second half of the test window.",
                    "evidence": (
                        f"Second-half P95 latency ({second_half_lat:.1f}ms) degraded "
                        f"by {((second_half_lat / first_half_lat) - 1) * 100:.0f}% compared to the first half ({first_half_lat:.1f}ms)."
                    ),
                    "possible_explanation": "Sustained concurrency caused queue buildup, memory/GC pressure, or CPU throttling.",
                    "recommendation": (
                        "Monitor CPU throttling, memory pressure, and connection pool wait times under sustained load."
                    ),
                }
            )

    # 4. Anomaly Density
    if anomalies:
        anomaly_penalty = round(min(15.0, len(anomalies) * 3.0), 1)
        score -= anomaly_penalty
        findings.append(
            {
                "title": f"{len(anomalies)} Statistical Anomalies Detected",
                "classification": "statistical_anomaly",
                "severity": "high" if any(a["severity"] == "critical" for a in anomalies) else "medium",
                "observed_behaviour": "Telemetry exhibited abrupt statistical outliers relative to the run's rolling baseline.",
                "evidence": f"First anomaly at t+{anomalies[0]['elapsed_sec']}s ({anomalies[0]['metric_name']}, z/score={anomalies[0]['score']}).",
                "possible_explanation": "Transient burst contention, background cron/GC spike, or brief downstream hiccup rather than constant saturation.",
                "recommendation": "Correlate anomaly timestamps with server CPU, memory, and downstream dependency logs.",
            }
        )

    if not findings:
        findings.append(
            {
                "title": "Healthy Performance Profile",
                "classification": "confirmed_symptom",
                "severity": "low",
                "observed_behaviour": "Endpoint maintained stable latency and zero/minimal errors throughout the test.",
                "evidence": (
                    f"Sustained {avg_rps:.1f} RPS (peak {peak_rps:.1f} RPS) with "
                    f"P50={p50:.1f}ms, P95={p95:.1f}ms, and {error_rate:.2f}% errors."
                ),
                "possible_explanation": "Service capacity comfortably exceeded the configured virtual user concurrency.",
                "recommendation": "System handled configured concurrency cleanly. Consider running a Stress or Spike profile to locate ceiling limits.",
            }
        )

    final_score = max(0, min(100, round(score)))
    if final_score >= 92:
        grade = "A+"
    elif final_score >= 84:
        grade = "A"
    elif final_score >= 72:
        grade = "B"
    elif final_score >= 58:
        grade = "C"
    elif final_score >= 40:
        grade = "D"
    else:
        grade = "F"

    summary = (
        f"Executed {total_requests} requests at {avg_rps:.1f} avg RPS (peak {peak_rps:.1f} RPS). "
        f"Latency P50={p50:.1f}ms, P95={p95:.1f}ms, P99={p99:.1f}ms with {error_rate:.2f}% error rate. "
        f"Overall stability score: {final_score}/100 (Grade {grade})."
    )

    return {
        "health_score": final_score,
        "grade": grade,
        "tail_amplification_ratio": round(tail_ratio, 2),
        "anomaly_count": len(anomalies),
        "score_breakdown": {
            "base_score": 100,
            "error_penalty": error_penalty,
            "tail_latency_penalty": tail_penalty,
            "degradation_penalty": degradation_penalty,
            "anomaly_penalty": anomaly_penalty,
            "final_score": final_score,
        },
        "summary": summary,
        "findings": findings,
    }
