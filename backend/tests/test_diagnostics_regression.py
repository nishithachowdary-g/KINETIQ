from app.analytics.diagnostics import detect_anomalies, generate_diagnostic_report


def _steady_snapshots(count: int = 8, error_rate: float = 0.0) -> list[dict]:
    """Generate steady-state snapshots with realistic minor jitter (no true anomaly)."""
    snaps = []
    for i in range(1, count + 1):
        jitter = (i % 3) * 2.5
        snaps.append(
            {
                "elapsed_sec": i,
                "active_vus": 10,
                "rps": 45.0 + (i % 2),
                "avg_latency_ms": 28.0 + jitter,
                "p50_ms": 25.0 + jitter,
                "p95_ms": 42.0 + jitter,
                "p99_ms": 52.0 + jitter,
                "error_rate": error_rate,
                "request_count": 45,
                "error_count": 45 if error_rate == 100.0 else 0,
            }
        )
    return snaps


def test_http_406_100_percent_failure_no_false_positive_anomaly():
    snapshots = _steady_snapshots(count=8, error_rate=100.0)
    anomalies = detect_anomalies(snapshots)
    # Steady 100% 406 run with minor jitter must NOT emit false-positive IsolationForest outliers
    assert anomalies == []

    report = generate_diagnostic_report(
        {
            "total_requests": 366,
            "failed_requests": 366,
            "avg_rps": 45.7,
            "peak_rps": 46.0,
            "avg_latency_ms": 30.0,
            "p50_latency_ms": 27.0,
            "p95_latency_ms": 44.0,
            "p99_latency_ms": 54.0,
            "error_rate": 100.0,
            "status_distribution": {"406": 366},
        },
        snapshots,
        anomalies,
    )

    assert report["health_score"] <= 10
    assert report["grade"] == "F"
    titles = [f["title"] for f in report["findings"]]
    assert any("HTTP 406" in t for t in titles)
    finding_406 = next(f for f in report["findings"] if "HTTP 406" in f["title"])
    assert "rather than missing authentication" in finding_406["possible_explanation"]
    assert finding_406["possible_explanation"].startswith("Hypothesis:")


def test_http_401_403_404_400_distinct_diagnostics():
    for code, expected_title in [
        ("401", "HTTP 401 Unauthorized"),
        ("403", "HTTP 403 Forbidden"),
        ("404", "HTTP 404"),
        ("400", "HTTP 400 Bad Request"),
    ]:
        report = generate_diagnostic_report(
            {
                "total_requests": 100,
                "failed_requests": 100,
                "avg_rps": 20.0,
                "peak_rps": 22.0,
                "avg_latency_ms": 15.0,
                "p50_latency_ms": 14.0,
                "p95_latency_ms": 20.0,
                "p99_latency_ms": 25.0,
                "error_rate": 100.0,
                "status_distribution": {code: 100},
            },
            _steady_snapshots(4, error_rate=100.0),
            [],
        )
        assert report["grade"] == "F"
        assert any(expected_title in f["title"] for f in report["findings"])
        for f in report["findings"]:
            assert f["possible_explanation"].startswith("Hypothesis:")


def test_http_429_500_and_connection_errors():
    # 429 rate limiting
    rep_429 = generate_diagnostic_report(
        {
            "total_requests": 200,
            "failed_requests": 40,
            "avg_rps": 40.0,
            "peak_rps": 50.0,
            "avg_latency_ms": 30.0,
            "p50_latency_ms": 25.0,
            "p95_latency_ms": 50.0,
            "p99_latency_ms": 70.0,
            "error_rate": 20.0,
            "status_distribution": {"200": 160, "429": 40},
        },
        _steady_snapshots(4, error_rate=20.0),
        [],
    )
    assert any("HTTP 429" in f["title"] for f in rep_429["findings"])

    # 500 server errors
    rep_500 = generate_diagnostic_report(
        {
            "total_requests": 200,
            "failed_requests": 30,
            "avg_rps": 35.0,
            "peak_rps": 42.0,
            "avg_latency_ms": 80.0,
            "p50_latency_ms": 60.0,
            "p95_latency_ms": 140.0,
            "p99_latency_ms": 190.0,
            "error_rate": 15.0,
            "status_distribution": {"200": 170, "500": 30},
        },
        _steady_snapshots(4, error_rate=15.0),
        [],
    )
    f500 = next(f for f in rep_500["findings"] if "5xx" in f["title"])
    assert f500["possible_explanation"].startswith("Hypothesis:")
    assert "cannot confirm" in f500["possible_explanation"]

    # Connection failures
    rep_conn = generate_diagnostic_report(
        {
            "total_requests": 50,
            "failed_requests": 50,
            "avg_rps": 5.0,
            "peak_rps": 6.0,
            "avg_latency_ms": 1000.0,
            "p50_latency_ms": 1000.0,
            "p95_latency_ms": 1200.0,
            "p99_latency_ms": 1300.0,
            "error_rate": 100.0,
            "status_distribution": {"CONN_ERR": 35, "TIMEOUT": 15},
        },
        _steady_snapshots(4, error_rate=100.0),
        [],
    )
    assert rep_conn["grade"] == "F"
    assert any("Connection Timeouts or Network Failures" in f["title"] for f in rep_conn["findings"])


def test_healthy_200_run_has_no_false_anomalies_and_grade_a_plus():
    snapshots = _steady_snapshots(count=10, error_rate=0.0)
    anomalies = detect_anomalies(snapshots)
    assert anomalies == []

    report = generate_diagnostic_report(
        {
            "total_requests": 450,
            "failed_requests": 0,
            "avg_rps": 45.0,
            "peak_rps": 46.0,
            "avg_latency_ms": 29.0,
            "p50_latency_ms": 26.0,
            "p95_latency_ms": 43.0,
            "p99_latency_ms": 53.0,
            "error_rate": 0.0,
            "status_distribution": {"200": 450},
        },
        snapshots,
        anomalies,
    )
    assert report["health_score"] == 100
    assert report["grade"] == "A+"
    assert report["findings"][0]["title"] == "Healthy Performance Profile"


def test_reported_zero_error_tail_amplification_and_t2_warmup_scenario():
    # Reproduces the exact reported scenario: 309 reqs, 0 errors, avg RPS 34.33, peak 51,
    # P50=195.39ms, P95=840.12ms, P99=993.57ms, and correlated spike at t+2s.
    snapshots = [
        {"elapsed_sec": 1, "active_vus": 10, "rps": 30.0, "avg_latency_ms": 290.0, "p50_ms": 190.0, "p95_ms": 820.0, "p99_ms": 960.0, "error_rate": 0.0, "request_count": 30, "error_count": 0},
        {"elapsed_sec": 2, "active_vus": 10, "rps": 25.0, "avg_latency_ms": 1310.5, "p50_ms": 420.0, "p95_ms": 1743.9, "p99_ms": 1950.0, "error_rate": 0.0, "request_count": 25, "error_count": 0},
        {"elapsed_sec": 3, "active_vus": 10, "rps": 35.0, "avg_latency_ms": 301.2, "p50_ms": 195.0, "p95_ms": 838.7, "p99_ms": 980.0, "error_rate": 0.0, "request_count": 35, "error_count": 0},
        {"elapsed_sec": 4, "active_vus": 10, "rps": 36.0, "avg_latency_ms": 305.0, "p50_ms": 196.0, "p95_ms": 842.0, "p99_ms": 990.0, "error_rate": 0.0, "request_count": 36, "error_count": 0},
        {"elapsed_sec": 5, "active_vus": 10, "rps": 34.0, "avg_latency_ms": 298.0, "p50_ms": 194.0, "p95_ms": 835.0, "p99_ms": 985.0, "error_rate": 0.0, "request_count": 34, "error_count": 0},
        {"elapsed_sec": 6, "active_vus": 10, "rps": 37.0, "avg_latency_ms": 310.0, "p50_ms": 198.0, "p95_ms": 845.0, "p99_ms": 995.0, "error_rate": 0.0, "request_count": 37, "error_count": 0},
        {"elapsed_sec": 7, "active_vus": 10, "rps": 51.0, "avg_latency_ms": 295.0, "p50_ms": 192.0, "p95_ms": 830.0, "p99_ms": 975.0, "error_rate": 0.0, "request_count": 51, "error_count": 0},
        {"elapsed_sec": 8, "active_vus": 10, "rps": 33.0, "avg_latency_ms": 302.0, "p50_ms": 195.0, "p95_ms": 840.0, "p99_ms": 992.0, "error_rate": 0.0, "request_count": 33, "error_count": 0},
        {"elapsed_sec": 9, "active_vus": 10, "rps": 28.0, "avg_latency_ms": 300.0, "p50_ms": 195.0, "p95_ms": 838.0, "p99_ms": 990.0, "error_rate": 0.0, "request_count": 28, "error_count": 0},
    ]

    anomalies = detect_anomalies(snapshots)
    # Correlated avg_latency_ms and p95_ms at t+2s must be grouped into 1 anomaly, not double-counted
    t2_anomalies = [a for a in anomalies if a["elapsed_sec"] == 2]
    assert len(t2_anomalies) == 1
    assert t2_anomalies[0]["severity"] in ("high", "critical")
    assert "correlated" in t2_anomalies[0]["description"]
    assert "early-test warm-up" in t2_anomalies[0]["description"]

    report = generate_diagnostic_report(
        {
            "total_requests": 309,
            "failed_requests": 0,
            "avg_rps": 34.33,
            "peak_rps": 51.0,
            "avg_latency_ms": 360.0,
            "p50_latency_ms": 195.39,
            "p95_latency_ms": 840.12,
            "p99_latency_ms": 993.57,
            "error_rate": 0.0,
            "status_distribution": {"200": 309},
        },
        snapshots,
        anomalies,
    )

    assert report["grade"] == "B"
    assert 72 <= report["health_score"] <= 82
    assert report["tail_amplification_ratio"] == 5.09
    tail_finding = next(f for f in report["findings"] if "Tail Latency" in f["title"])
    assert tail_finding["severity"] == "high"
    assert "840.1ms" in tail_finding["evidence"]
    assert tail_finding["possible_explanation"].startswith("Hypothesis:")


def test_degraded_progressive_latency_and_multi_spike_scenarios():
    # Progressive degradation: second half P95 > 2x first half
    degraded_snaps = [
        {"elapsed_sec": 1, "active_vus": 20, "rps": 40.0, "avg_latency_ms": 50.0, "p50_ms": 45.0, "p95_ms": 90.0, "p99_ms": 110.0, "error_rate": 0.0, "request_count": 40, "error_count": 0},
        {"elapsed_sec": 2, "active_vus": 20, "rps": 38.0, "avg_latency_ms": 55.0, "p50_ms": 48.0, "p95_ms": 95.0, "p99_ms": 120.0, "error_rate": 0.0, "request_count": 38, "error_count": 0},
        {"elapsed_sec": 3, "active_vus": 20, "rps": 35.0, "avg_latency_ms": 60.0, "p50_ms": 52.0, "p95_ms": 100.0, "p99_ms": 130.0, "error_rate": 0.0, "request_count": 35, "error_count": 0},
        {"elapsed_sec": 4, "active_vus": 20, "rps": 25.0, "avg_latency_ms": 150.0, "p50_ms": 130.0, "p95_ms": 260.0, "p99_ms": 340.0, "error_rate": 0.0, "request_count": 25, "error_count": 0},
        {"elapsed_sec": 5, "active_vus": 20, "rps": 22.0, "avg_latency_ms": 180.0, "p50_ms": 150.0, "p95_ms": 310.0, "p99_ms": 400.0, "error_rate": 0.0, "request_count": 22, "error_count": 0},
        {"elapsed_sec": 6, "active_vus": 20, "rps": 20.0, "avg_latency_ms": 200.0, "p50_ms": 170.0, "p95_ms": 350.0, "p99_ms": 450.0, "error_rate": 0.0, "request_count": 20, "error_count": 0},
    ]
    deg_report = generate_diagnostic_report(
        {
            "total_requests": 180,
            "failed_requests": 0,
            "avg_rps": 30.0,
            "peak_rps": 40.0,
            "avg_latency_ms": 115.0,
            "p50_latency_ms": 90.0,
            "p95_latency_ms": 310.0,
            "p99_latency_ms": 400.0,
            "error_rate": 0.0,
            "status_distribution": {"200": 180},
        },
        degraded_snaps,
        [],
    )
    assert any("Progressive Latency Degradation" in f["title"] for f in deg_report["findings"])

    # Genuine spikes at two distinct timestamps (t+3s and t+7s)
    spike_snaps = _steady_snapshots(count=8, error_rate=0.0)
    spike_snaps[2]["p95_ms"] = 650.0
    spike_snaps[2]["avg_latency_ms"] = 420.0
    spike_snaps[6]["p95_ms"] = 720.0
    spike_snaps[6]["avg_latency_ms"] = 460.0
    spike_anoms = detect_anomalies(spike_snaps)
    spike_times = {a["elapsed_sec"] for a in spike_anoms}
    assert 3 in spike_times and 7 in spike_times
