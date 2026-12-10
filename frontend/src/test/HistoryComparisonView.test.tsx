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
          avg_rps: 33.3,
          p50_latency_ms: 35.0,
          p95_latency_ms: 78.0,
          p99_latency_ms: 110.0,
          error_rate: 0.0,
          health_score: 96,
          delta_vs_baseline: { avg_rps_pct: 0, p95_latency_pct: 0, error_rate_diff: 0 },
        },
        {
          id: 2,
          name: "Spike Run",
          test_type: "spike",
          virtual_users: 30,
          avg_rps: 60.0,
          p50_latency_ms: 65.0,
          p95_latency_ms: 210.0,
          p99_latency_ms: 340.0,
          error_rate: 2.0,
          health_score: 80,
          delta_vs_baseline: { avg_rps_pct: 80.18, p95_latency_pct: 169.23, error_rate_diff: 2.0 },
        },
      ],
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
