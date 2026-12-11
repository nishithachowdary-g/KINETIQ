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
