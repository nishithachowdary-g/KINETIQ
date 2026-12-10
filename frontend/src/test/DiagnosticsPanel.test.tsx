import { render, screen, fireEvent } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { DiagnosticsPanel } from "../components/DiagnosticsPanel";
import { api } from "../lib/api";
import type { TestRunDetail } from "../types/kinetiq";

const sampleRun: TestRunDetail = {
  id: 42,
  name: "Checkout API Stress",
  target_url: "https://api.example.com/checkout",
  method: "POST",
  test_type: "stress",
  virtual_users: 50,
  duration_seconds: 30,
  status: "completed",
  total_requests: 1200,
  failed_requests: 24,
  avg_rps: 40.0,
  peak_rps: 52.0,
  avg_latency_ms: 110.5,
  p50_latency_ms: 85.0,
  p95_latency_ms: 420.0,
  p99_latency_ms: 680.0,
  error_rate: 2.0,
  created_at: "2026-12-10T10:00:00Z",
  headers_redacted: { Authorization: "***REDACTED***" },
  min_latency_ms: 18.0,
  max_latency_ms: 750.0,
  status_distribution: { "200": 1176, "503": 24 },
  snapshots: [],
  anomalies: [
    {
      id: 1,
      elapsed_sec: 14,
      metric_name: "p95_ms",
      severity: "high",
      score: 3.45,
      observed_value: 420.0,
      baseline_value: 95.0,
      description: "P95 Latency Spike at t+14s: observed 420.0ms vs baseline 95.0ms.",
    },
  ],
  diagnostic_report: {
    health_score: 78,
    grade: "B",
    tail_amplification_ratio: 8.0,
    anomaly_count: 1,
    score_breakdown: {
      base_score: 100,
      error_penalty: 4.4,
      tail_latency_penalty: 15.0,
      degradation_penalty: 0,
      anomaly_penalty: 3.0,
      final_score: 78,
    },
    summary: "Executed 1200 requests at 40.0 avg RPS with 2.00% error rate.",
    findings: [
      {
        title: "Severe Tail Latency Amplification",
        classification: "confirmed_symptom",
        severity: "high",
        observed_behaviour: "Worst-case (P99) latency diverged sharply from median (P50).",
        evidence: "P99 (680.0ms) is 8.0x higher than P50 (85.0ms).",
        possible_explanation: "Request queuing or lock contention under concurrency.",
        recommendation: "Profile slow percentile traces and pool limits.",
      },
    ],
  },
};

describe("DiagnosticsPanel", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders empty state when no test run is selected", () => {
    render(<DiagnosticsPanel testRun={null} />);
    expect(
      screen.getByText(/Select or execute a test run to view intelligent diagnostics/i)
    ).toBeInTheDocument();
  });

  it("renders pending state when diagnostic_report is null", () => {
    render(<DiagnosticsPanel testRun={{ ...sampleRun, diagnostic_report: null, anomalies: [] }} />);
    expect(
      screen.getByText(/Diagnostic report is generated automatically when the test run completes/i)
    ).toBeInTheDocument();
    expect(
      screen.getByText(/No statistical Z-score or IsolationForest anomalies detected/i)
    ).toBeInTheDocument();
  });

  it("renders findings, anomalies, and triggers JSON/CSV/Markdown exports", () => {
    const downloadSpy = vi.spyOn(api, "downloadReport").mockResolvedValue(undefined);
    render(<DiagnosticsPanel testRun={sampleRun} />);

    expect(screen.getByText(/Intelligent Diagnostics — Checkout API Stress/i)).toBeInTheDocument();
    expect(screen.getByText("78")).toBeInTheDocument();
    expect(screen.getByText("Grade B")).toBeInTheDocument();
    expect(screen.getByText("Confirmed Symptom")).toBeInTheDocument();
    expect(screen.getByText(/Error Penalty/i)).toBeInTheDocument();
    expect(screen.getByText("Severe Tail Latency Amplification")).toBeInTheDocument();
    expect(screen.getByText(/Request queuing or lock contention/i)).toBeInTheDocument();
    expect(screen.getByText(/P95 Latency Spike at t\+14s/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Markdown/i }));
    fireEvent.click(screen.getByRole("button", { name: /JSON/i }));
    fireEvent.click(screen.getByRole("button", { name: /CSV Telemetry/i }));

    expect(downloadSpy).toHaveBeenCalledWith(42, "markdown");
    expect(downloadSpy).toHaveBeenCalledWith(42, "json");
    expect(downloadSpy).toHaveBeenCalledWith(42, "csv");
  });
});
