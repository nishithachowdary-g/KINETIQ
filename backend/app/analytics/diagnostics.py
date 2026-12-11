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

    raw_univariate: List[Dict[str, Any]] = []
    for col, label, unit in monitored_metrics:
        if col not in df.columns:
            continue
        series = df[col].astype(float)
        median = float(series.median())
        mad = float(np.median(np.abs(series - median)))
        # Use robust MAD (not std) so multiple genuine spikes do not mask each other;
        # floor at 10% of median (or 1.0) to avoid false positives on near-constant series.
        scale = max(1.4826 * mad, abs(median) * 0.1, 1.0)

        for _, row in df.iterrows():
            val = float(row[col])
            if col == "error_rate":
                if val <= 1.0 or abs(val - median) < 5.0:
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

                # Severity requires both statistical significance AND meaningful magnitude deviation
                if col == "error_rate":
                    delta_err = abs(val - median)
                    severity = (
                        "critical"
                        if (z_score >= 4.0 and delta_err >= 30.0) or val >= 50.0
                        else ("high" if z_score >= 3.0 and delta_err >= 15.0 else "medium")
                    )
                else:
                    abs_delta = val - median
                    ratio = val / max(median, 1.0)
                    severity = (
                        "critical"
                        if z_score >= 4.0 and ratio >= 3.0 and abs_delta >= 250.0
                        else ("high" if z_score >= 3.0 and ratio >= 2.0 and abs_delta >= 100.0 else "medium")
                    )

                raw_univariate.append(
                    {
                        "elapsed_sec": elapsed,
                        "metric_name": col,
                        "label": label,
                        "unit": unit,
                        "severity": severity,
                        "score": round(float(z_score), 2),
                        "observed_value": round(val, 2),
                        "baseline_value": round(median, 2),
                    }
                )

    # Group correlated latency anomalies occurring at the same timestamp so one spike is not double-counted
    severity_rank = {"low": 0, "medium": 1, "high": 2, "critical": 3}
    by_elapsed: Dict[int, List[Dict[str, Any]]] = {}
    for item in raw_univariate:
        by_elapsed.setdefault(item["elapsed_sec"], []).append(item)

    for elapsed, items in sorted(by_elapsed.items()):
        latency_items = [x for x in items if x["metric_name"] in ("p95_ms", "avg_latency_ms")]
        error_items = [x for x in items if x["metric_name"] == "error_rate"]
        warmup_note = " (early-test warm-up window; may reflect initial TLS/connection setup)" if elapsed <= 2 else ""

        if latency_items:
            primary = max(latency_items, key=lambda x: (severity_rank[x["severity"]], x["score"]))
            correlated = [x for x in latency_items if x is not primary]
            corr_suffix = ""
            if correlated:
                corr_parts = ", ".join(
                    f"{c['metric_name']}={c['observed_value']:.1f}{c['unit']} vs {c['baseline_value']:.1f}{c['unit']} (z={c['score']:.2f})"
                    for c in correlated
                )
                corr_suffix = f"; correlated: {corr_parts}"

            anomalies.append(
                {
                    "elapsed_sec": elapsed,
                    "metric_name": primary["metric_name"],
                    "severity": primary["severity"],
                    "score": primary["score"],
                    "observed_value": primary["observed_value"],
                    "baseline_value": primary["baseline_value"],
                    "description": (
                        f"{primary['label']} at t+{elapsed}s: observed {primary['observed_value']:.1f}{primary['unit']} "
                        f"vs baseline {primary['baseline_value']:.1f}{primary['unit']} (z={primary['score']:.2f})"
                        f"{corr_suffix}{warmup_note}."
                    ),
                }
            )

        for err in error_items:
            anomalies.append(
                {
                    "elapsed_sec": elapsed,
                    "metric_name": err["metric_name"],
                    "severity": err["severity"],
                    "score": err["score"],
                    "observed_value": err["observed_value"],
                    "baseline_value": err["baseline_value"],
                    "description": (
                        f"{err['label']} at t+{elapsed}s: observed {err['observed_value']:.1f}{err['unit']} "
                        f"vs baseline {err['baseline_value']:.1f}{err['unit']} (z={err['score']:.2f}){warmup_note}."
                    ),
                }
            )

    # 2. Multivariate IsolationForest detection when enough samples exist
    if len(df) >= 6:
        feature_cols = ["avg_latency_ms", "p95_ms", "rps", "error_rate"]
        features = df[feature_cols].fillna(0.0).to_numpy(dtype=float)

        if np.any(np.std(features, axis=0) > 1e-6):
            iso = IsolationForest(
                n_estimators=64,
                contamination=min(0.15, max(0.05, 2.0 / len(df))),
                random_state=42,
            )
            preds = iso.fit_predict(features)
            scores = -iso.decision_function(features)

            baseline_p95 = float(df["p95_ms"].median())
            baseline_err = float(df["error_rate"].median())
            baseline_rps = float(df["rps"].median())

            for idx, pred in enumerate(preds):
                if pred != -1:
                    continue
                elapsed = int(df.iloc[idx]["elapsed_sec"])
                if any(a["elapsed_sec"] == elapsed for a in anomalies):
                    continue

                obs_p95 = float(df.iloc[idx]["p95_ms"])
                obs_err = float(df.iloc[idx]["error_rate"])
                obs_rps = float(df.iloc[idx]["rps"])
                anom_score = float(scores[idx])

                # Guard against forced contamination false positives on steady-state runs
                material_p95_shift = abs(obs_p95 - baseline_p95) > max(baseline_p95 * 0.35, 30.0)
                material_err_shift = abs(obs_err - baseline_err) > 5.0
                material_rps_shift = abs(obs_rps - baseline_rps) > max(baseline_rps * 0.35, 5.0)

                if anom_score < 0.05 or not (material_p95_shift or material_err_shift or material_rps_shift):
                    continue

                severity = "high" if obs_err > baseline_err + 10.0 or obs_p95 > baseline_p95 * 1.8 else "medium"
                anomalies.append(
                    {
                        "elapsed_sec": elapsed,
                        "metric_name": "multivariate_state",
                        "severity": severity,
                        "score": round(anom_score, 3),
                        "observed_value": round(obs_p95, 2),
                        "baseline_value": round(baseline_p95, 2),
                        "description": (
                            f"Multivariate outlier (IsolationForest score={anom_score:.3f}) at t+{elapsed}s: "
                            f"P95={obs_p95:.1f}ms (baseline {baseline_p95:.1f}ms), "
                            f"RPS={obs_rps:.1f} (baseline {baseline_rps:.1f}), "
                            f"Error={obs_err:.1f}% (baseline {baseline_err:.1f}%)."
                        ),
                    }
                )

    anomalies.sort(key=lambda item: item["elapsed_sec"])
    return anomalies


def _build_http_status_findings(
    status_dist: Dict[str, int], total_requests: int, error_rate: float
) -> List[Dict[str, Any]]:
    """Build evidence-based diagnostic findings grouped by HTTP status class."""
    findings: List[Dict[str, Any]] = []
    counts = {str(k): int(v) for k, v in status_dist.items() if int(v) > 0}

    status_400 = counts.get("400", 0)
    status_401 = counts.get("401", 0)
    status_403 = counts.get("403", 0)
    status_404 = counts.get("404", 0)
    status_406 = counts.get("406", 0)
    status_429 = counts.get("429", 0)
    other_4xx = {
        k: v
        for k, v in counts.items()
        if k.startswith("4") and k not in ("400", "401", "403", "404", "406", "429")
    }
    server_errors = sum(v for k, v in counts.items() if k.startswith("5"))
    network_errors = sum(v for k, v in counts.items() if k in ("TIMEOUT", "CONN_ERR", "ERROR", "BLOCKED"))

    if status_406 > 0:
        findings.append(
            {
                "title": "Content Negotiation or Request Rejection (HTTP 406 Not Acceptable)",
                "classification": "confirmed_symptom",
                "severity": "critical" if error_rate >= 50.0 else "high",
                "observed_behaviour": (
                    f"Target returned HTTP 406 Not Acceptable on {status_406} of {total_requests} requests."
                ),
                "evidence": (
                    f"HTTP 406 accounted for {status_406} responses ({error_rate:.2f}% total error rate); "
                    f"status distribution: {counts}."
                ),
                "possible_explanation": (
                    "Hypothesis: The origin server, reverse proxy, or edge WAF/bot filter rejected the "
                    "client's Accept/Content-Type negotiation or automated request headers. "
                    "HTTP 406 indicates representation/content-negotiation rejection rather than missing authentication; "
                    "client-side telemetry alone cannot confirm whether this is server content-negotiation or a WAF rule."
                ),
                "recommendation": (
                    "Inspect the target's response body and headers for an explicit Accept/media-type requirement, "
                    "verify configured Accept/Content-Type headers, and check edge CDN/WAF logs."
                ),
            }
        )

    if status_401 > 0:
        findings.append(
            {
                "title": "Authentication Rejected (HTTP 401 Unauthorized)",
                "classification": "confirmed_symptom",
                "severity": "critical" if error_rate >= 50.0 else "high",
                "observed_behaviour": (
                    f"Target rejected {status_401} of {total_requests} requests with HTTP 401 Unauthorized."
                ),
                "evidence": f"HTTP 401 count: {status_401} ({error_rate:.2f}% total error rate).",
                "possible_explanation": (
                    "Hypothesis: Required Authorization, API key, or session credentials were missing, expired, "
                    "or rejected by the target authentication middleware."
                ),
                "recommendation": (
                    "Verify Authorization / X-API-Key headers in the test configuration and confirm token validity "
                    "against the target's auth logs."
                ),
            }
        )

    if status_403 > 0:
        findings.append(
            {
                "title": "Access Denied (HTTP 403 Forbidden)",
                "classification": "confirmed_symptom",
                "severity": "critical" if error_rate >= 50.0 else "high",
                "observed_behaviour": (
                    f"Target denied {status_403} of {total_requests} requests with HTTP 403 Forbidden."
                ),
                "evidence": f"HTTP 403 count: {status_403} ({error_rate:.2f}% total error rate).",
                "possible_explanation": (
                    "Hypothesis: The request reached an authorization policy, IP allowlist, or WAF/bot-protection "
                    "rule that explicitly forbade access. Client-side telemetry cannot distinguish RBAC denial from WAF blocking."
                ),
                "recommendation": (
                    "Check target RBAC permissions, IP allowlists, and edge WAF/firewall logs for blocked requests."
                ),
            }
        )

    if status_404 > 0:
        findings.append(
            {
                "title": "Endpoint Not Found (HTTP 404)",
                "classification": "confirmed_symptom",
                "severity": "high",
                "observed_behaviour": f"Target returned HTTP 404 Not Found on {status_404} of {total_requests} requests.",
                "evidence": f"HTTP 404 count: {status_404} ({error_rate:.2f}% total error rate).",
                "possible_explanation": (
                    "Hypothesis: The configured URL path or HTTP method does not match a registered route on the target."
                ),
                "recommendation": "Verify the target URL path, trailing slash, and HTTP method (GET/POST/PUT/DELETE).",
            }
        )

    if status_400 > 0:
        findings.append(
            {
                "title": "Malformed Request Rejected (HTTP 400 Bad Request)",
                "classification": "confirmed_symptom",
                "severity": "high",
                "observed_behaviour": f"Target rejected {status_400} of {total_requests} requests with HTTP 400.",
                "evidence": f"HTTP 400 count: {status_400} ({error_rate:.2f}% total error rate).",
                "possible_explanation": (
                    "Hypothesis: Request JSON body, query parameters, or required headers failed target schema validation."
                ),
                "recommendation": "Validate the JSON payload structure and required headers against the target API schema.",
            }
        )

    if other_4xx:
        findings.append(
            {
                "title": "Other 4xx Client Responses Detected",
                "classification": "confirmed_symptom",
                "severity": "medium",
                "observed_behaviour": f"Target returned non-2xx 4xx responses: {other_4xx}.",
                "evidence": f"4xx status counts: {other_4xx} across {total_requests} requests ({error_rate:.2f}% total error rate).",
                "possible_explanation": (
                    "Hypothesis: Request method, headers, or payload did not satisfy target endpoint preconditions. "
                    "Client-side status counts alone are insufficient to determine the exact validation rule."
                ),
                "recommendation": "Inspect a sample target response body and server access logs for the observed 4xx status.",
            }
        )

    if status_429 > 0:
        findings.append(
            {
                "title": "Upstream Rate Limiting Triggered (HTTP 429)",
                "classification": "confirmed_symptom",
                "severity": "high",
                "observed_behaviour": f"Target rejected {status_429} requests with HTTP 429 Too Many Requests.",
                "evidence": f"{status_429} requests returned HTTP 429 ({error_rate:.2f}% total error rate).",
                "possible_explanation": (
                    "Hypothesis: An API gateway, reverse proxy, or WAF rate limiter throttled the configured virtual-user concurrency."
                ),
                "recommendation": (
                    "Inspect Retry-After headers, verify gateway token-bucket quotas, or reduce virtual users."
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
                "possible_explanation": (
                    "Hypothesis: Unhandled application exceptions, upstream dependency timeouts, or saturated worker/DB pools. "
                    "Client-side HTTP telemetry alone cannot confirm internal worker or database state."
                ),
                "recommendation": (
                    "Inspect target application error logs, upstream dependency health, and worker/DB pool metrics."
                ),
            }
        )

    if network_errors > 0:
        findings.append(
            {
                "title": "Connection Timeouts or Network Failures",
                "classification": "confirmed_symptom",
                "severity": "critical",
                "observed_behaviour": "Outbound HTTP requests timed out, failed to connect, or were blocked by SSRF guardrails.",
                "evidence": f"{network_errors} requests failed with network/guardrail codes in {counts}.",
                "possible_explanation": (
                    "Hypothesis: Target unreachable, request timeout exceeded, socket/backlog saturation, or blocked redirect target."
                ),
                "recommendation": (
                    "Verify target reachability, timeout thresholds, and reverse-proxy connection/keep-alive limits."
                ),
            }
        )

    return findings


def generate_diagnostic_report(
    test_summary: Dict[str, Any],
    snapshots: List[Dict[str, Any]],
    anomalies: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Generate deterministic, evidence-based performance diagnostics from test telemetry."""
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

    # 1. Error Rate Assessment (scales up to 90 pts at 100% failure so total rejection cannot pass)
    if error_rate > 0:
        if error_rate <= 25.0:
            error_penalty = round(min(45.0, error_rate * 2.2), 1)
        else:
            error_penalty = round(45.0 + ((min(100.0, error_rate) - 25.0) / 75.0) * 45.0, 1)
        score -= error_penalty
        findings.extend(_build_http_status_findings(status_dist, total_requests, error_rate))

    # 2. Tail Latency Amplification & High P95 Penalty
    tail_ratio = (p99 / p50) if p50 > 1.0 else 1.0
    if tail_ratio >= 3.0 and p99 > 80.0:
        p95_surcharge = 6.0 if p95 > 500.0 else 0.0
        tail_penalty = round(min(25.0, (tail_ratio - 2.0) * 4.5 + p95_surcharge), 1)
        score -= tail_penalty
        findings.append(
            {
                "title": "Severe Tail Latency Amplification",
                "classification": "confirmed_symptom",
                "severity": "high" if tail_ratio >= 4.5 or p95 > 800.0 else "medium",
                "observed_behaviour": "Worst-case (P99) latency diverged sharply from median (P50) response time.",
                "evidence": f"P99 ({p99:.1f}ms) is {tail_ratio:.1f}x higher than P50 ({p50:.1f}ms); P95={p95:.1f}ms.",
                "possible_explanation": (
                    "Hypothesis: Request queuing, variable upstream latency, or runtime pauses on slow percentile paths. "
                    "Client-side timing alone cannot isolate whether queuing occurred in network, app workers, or DB."
                ),
                "recommendation": "Profile slow percentile traces in APM and compare P99 timestamps against server queue depth.",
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
                "observed_behaviour": "95th percentile response time exceeded 500ms.",
                "evidence": f"P95 latency reached {p95:.1f}ms (average {avg_lat:.1f}ms).",
                "possible_explanation": (
                    "Hypothesis: High server processing time, uncached queries, or cross-region network RTT. "
                    "Insufficient server telemetry to isolate internal vs network latency."
                ),
                "recommendation": "Measure server-side handler duration vs client RTT and inspect slow endpoint traces.",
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
                    "observed_behaviour": "Response times climbed across the second half of the test window.",
                    "evidence": (
                        f"Second-half P95 latency ({second_half_lat:.1f}ms) increased "
                        f"by {((second_half_lat / first_half_lat) - 1) * 100:.0f}% vs first half ({first_half_lat:.1f}ms)."
                    ),
                    "possible_explanation": (
                        "Hypothesis: Sustained concurrency caused progressive resource contention or queue buildup. "
                        "Server CPU, memory, and pool metrics are required to confirm the bottleneck."
                    ),
                    "recommendation": (
                        "Monitor server CPU, memory pressure, and connection pool wait times under sustained load."
                    ),
                }
            )

    # 4. Anomaly Density
    if anomalies:
        anomaly_penalty = round(min(15.0, len(anomalies) * 3.0), 1)
        score -= anomaly_penalty
        first_anom = anomalies[0]
        score_label = "iforest_score" if first_anom["metric_name"] == "multivariate_state" else "z"
        early_only = all(a["elapsed_sec"] <= 2 for a in anomalies)
        early_context = (
            " All detected outliers occurred during the early warm-up window (t<=2s)."
            if early_only
            else ""
        )
        findings.append(
            {
                "title": f"{len(anomalies)} Statistical {'Anomaly' if len(anomalies) == 1 else 'Anomalies'} Detected",
                "classification": "statistical_anomaly",
                "severity": "high" if any(a["severity"] == "critical" for a in anomalies) else "medium",
                "observed_behaviour": (
                    "Telemetry exhibited statistical outliers relative to the run's median baseline."
                    + early_context
                ),
                "evidence": (
                    f"First anomaly at t+{first_anom['elapsed_sec']}s "
                    f"({first_anom['metric_name']}, {score_label}={first_anom['score']})."
                ),
                "possible_explanation": (
                    "Hypothesis: Initial TLS/connection warm-up or transient burst contention rather than steady-state failure."
                    if early_only
                    else "Hypothesis: Transient burst contention or brief upstream/network variance rather than steady-state failure."
                ),
                "recommendation": "Correlate anomaly timestamps with server resource metrics and upstream dependency logs.",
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
                "possible_explanation": "Observed concurrency stayed within the target's available capacity.",
                "recommendation": "Consider running a Stress or Spike profile to locate ceiling limits.",
            }
        )

    final_score = max(0, min(100, round(score)))
    if error_rate >= 95.0:
        final_score = min(final_score, 10)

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
