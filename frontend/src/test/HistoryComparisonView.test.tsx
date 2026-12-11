import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { HistoryComparisonView } from "../components/HistoryComparisonView";
import { api } from "../lib/api";
import type { TestRunSummary } from "../types/kinetiq";

const sampleRuns: TestRunSummary[] = [
  {
    id: 1,
    name: "Baseline Run",
    target_url: "https://api.example.com/v1",
    method: "GET",
    test_type: "constant",
    virtual_users: 10,
    duration_seconds: 15,
    status: "completed",
    total_requests: 500,
    failed_requests: 0,
    avg_rps: 33.3,
    peak_rps: 38.0,
    avg_latency_ms: 42.0,
    p50_latency_ms: 35.0,
    p95_latency_ms: 78.0,
    p99_latency_ms: 110.0,
    error_rate: 0.0,
    created_at: "2026-12-10T10:00:00Z",
  },
  {
    id: 2,
    name: "Spike Run",
    target_url: "https://api.example.com/v1",
    method: "POST",
    test_type: "spike",
    virtual_users: 30,
    duration_seconds: 15,
    status: "completed",
    total_requests: 900,
    failed_requests: 18,
    avg_rps: 60.0,
    peak_rps: 95.0,
    avg_latency_ms: 88.0,
    p50_latency_ms: 65.0,
    p95_latency_ms: 210.0,
    p99_latency_ms: 340.0,
    error_rate: 2.0,
    created_at: "2026-12-10T10:05:00Z",
  },
];

describe("HistoryComparisonView", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders empty state when there are no runs", () => {
    render(<HistoryComparisonView runs={[]} onSelectRun={vi.fn()} onRefresh={vi.fn()} />);
    expect(screen.getByText(/No historical test runs recorded yet/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Compare Selected \(0\)/i })).toBeDisabled();
  });

  it("allows selecting runs, comparing them, inspecting, and deleting", async () => {
    const onSelectRun = vi.fn();
    const onRefresh = vi.fn();

    vi.spyOn(api, "compareTests").mockResolvedValue({
      baseline_id: 1,
      runs: [
        {
          id: 1,
          name: "Baseline Run",
          test_type: "constant",
          virtual_users: 10,
          avg_rps: 34.7,
          p50_latency_ms: 35.0,
          p95_latency_ms: 78.0,
          p99_latency_ms: 110.0,
          error_rate: 0.0,
          health_score: 96,
          delta_vs_baseline: {
            avg_rps_pct: 0,
            avg_rps_diff: 0,
            p50_latency_pct: 0,
            p50_latency_diff: 0,
            p95_latency_pct: 0,
            p95_latency_diff: 0,
            p99_latency_pct: 0,
            p99_latency_diff: 0,
            error_rate_pp_diff: 0,
            error_rate_rel_pct: null,
            error_rate_diff: 0,
          },
        },
        {
          id: 2,
          name: "Spike Run",
          test_type: "spike",
          virtual_users: 30,
          avg_rps: 34.3,
          p50_latency_ms: 65.0,
          p95_latency_ms: 210.0,
          p99_latency_ms: 340.0,
          error_rate: 2.0,
          health_score: 80,
          delta_vs_baseline: {
            avg_rps_pct: -1.15,
            avg_rps_diff: -0.4,
            p50_latency_pct: 85.71,
            p50_latency_diff: 30.0,
            p95_latency_pct: 169.23,
            p95_latency_diff: 132.0,
            p99_latency_pct: 209.09,
            p99_latency_diff: 230.0,
            error_rate_pp_diff: 2.0,
            error_rate_rel_pct: null,
            error_rate_diff: 2.0,
          },
        },
      ],
      summary: {
        improvements: [],
        regressions: ["Run #2 (Spike Run): P95 latency increased by +169.23% (+132.0ms)."],
        reliability_changes: ["Run #2 (Spike Run) degraded reliability (+2.00 pp error rate vs baseline)."],
        tail_latency_changes: ["Run #2 (Spike Run) elevated P95 tail latency by +132.0ms."],
        methodology_note: "Observed deltas compare stored historical metrics against baseline and do not establish causation.",
      },
    });
    const deleteSpy = vi.spyOn(api, "deleteTest").mockResolvedValue(undefined);

    render(<HistoryComparisonView runs={sampleRuns} onSelectRun={onSelectRun} onRefresh={onRefresh} />);

    fireEvent.click(screen.getByLabelText("Select run Baseline Run for comparison"));
    fireEvent.click(screen.getByLabelText("Select run Spike Run for comparison"));

    const compareBtn = screen.getByRole("button", { name: /Compare Selected \(2\)/i });
    expect(compareBtn).toBeEnabled();
    fireEvent.click(compareBtn);

    await waitFor(() => {
      expect(screen.getByText(/Comparison Matrix & Profile Chart \(Baseline: Run #1\)/i)).toBeInTheDocument();
      expect(screen.getByText("-1.15%")).toBeInTheDocument();
      expect(screen.getAllByText(/\+2\.00 pp/i).length).toBeGreaterThanOrEqual(1);
      expect(screen.getByText(/Observed Regressions & Reliability/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getAllByTitle("Inspect Run")[0]);
    expect(onSelectRun).toHaveBeenCalledWith(1);

    fireEvent.click(screen.getAllByTitle("Delete Run")[0]);
    await waitFor(() => {
      expect(deleteSpy).toHaveBeenCalledWith(1);
      expect(onRefresh).toHaveBeenCalled();
    });
  });
});
