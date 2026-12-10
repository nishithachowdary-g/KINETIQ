import { render, screen, fireEvent, waitFor, act } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import App from "../App";
import { api } from "../lib/api";

describe("KINETIQ App", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it("renders authentication screen when unauthenticated", () => {
    render(<App />);
    expect(screen.getByText("KINETIQ")).toBeInTheDocument();
    expect(screen.getByText("Enter Command Center")).toBeInTheDocument();
    expect(screen.getByText("Create Account")).toBeInTheDocument();
  });

  it("renders loading state while verifying stored auth token", () => {
    localStorage.setItem("kinetiq_access_token", "valid-looking-token");
    vi.spyOn(api, "me").mockReturnValue(new Promise(() => {}));

    render(<App />);
    expect(screen.getByText(/Initializing KINETIQ telemetry engine/i)).toBeInTheDocument();
  });

  it("displays authentication error state on failed login", async () => {
    vi.spyOn(api, "login").mockRejectedValue(new Error("Invalid email or password."));

    render(<App />);
    fireEvent.change(screen.getByPlaceholderText("engineer@company.com"), {
      target: { value: "bad@kinetiq.dev" },
    });
    fireEvent.change(screen.getByPlaceholderText("Minimum 8 characters"), {
      target: { value: "wrongpass123" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Enter Command Center" }));

    await waitFor(() => {
      expect(screen.getByText("Invalid email or password.")).toBeInTheDocument();
    });
  });

  it("surfaces WebSocket unauthorized and connection error states in Command Center", async () => {
    localStorage.setItem("kinetiq_access_token", "jwt-token");
    vi.spyOn(api, "me").mockResolvedValue({
      id: 1,
      email: "lead@kinetiq.dev",
      full_name: "Lead Engineer",
      created_at: "2026-12-10T10:00:00Z",
    });
    vi.spyOn(api, "health").mockResolvedValue({
      status: "healthy",
      service: "KINETIQ",
      version: "1.0.0",
      environment: "test",
      database: "connected",
      active_tests: 0,
      guardrails: {
        allow_private_targets: true,
        max_virtual_users: 100,
        max_duration_seconds: 300,
        max_concurrent_tests: 3,
      },
      timestamp: "2026-12-10T10:00:00Z",
    });
    vi.spyOn(api, "listTests").mockResolvedValue([]);
    vi.spyOn(api, "createTest").mockResolvedValue({
      id: 99,
      name: "WS Error Check",
      target_url: "https://example.com/health",
      method: "GET",
      test_type: "constant",
      virtual_users: 5,
      duration_seconds: 10,
      status: "queued",
      total_requests: 0,
      failed_requests: 0,
      avg_rps: 0,
      peak_rps: 0,
      avg_latency_ms: 0,
      p50_latency_ms: 0,
      p95_latency_ms: 0,
      p99_latency_ms: 0,
      error_rate: 0,
      created_at: "2026-12-10T10:00:00Z",
      headers_redacted: {},
      min_latency_ms: 0,
      max_latency_ms: 0,
      status_distribution: {},
      snapshots: [],
      anomalies: [],
    });

    const mockWsInstance: {
      send: ReturnType<typeof vi.fn>;
      close: ReturnType<typeof vi.fn>;
      onopen: (() => void) | null;
      onerror: (() => void) | null;
      onclose: ((ev: { code: number }) => void) | null;
      onmessage: ((ev: { data: string }) => void) | null;
    } = {
      send: vi.fn(),
      close: vi.fn(),
      onopen: null,
      onerror: null,
      onclose: null,
      onmessage: null,
    };

    const MockWebSocket = vi.fn(() => mockWsInstance);
    vi.stubGlobal("WebSocket", MockWebSocket);

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Traffic & Endpoint Config")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Launch Test" }));

    await waitFor(() => {
      expect(MockWebSocket).toHaveBeenCalled();
    });

    // Simulate WS open -> sends auth frame
    act(() => {
      mockWsInstance.onopen?.();
    });
    expect(mockWsInstance.send).toHaveBeenCalledWith(
      JSON.stringify({ type: "auth", token: "jwt-token" })
    );

    // Simulate WS unauthorized close (4401)
    act(() => {
      mockWsInstance.onclose?.({ code: 4401 });
    });
    expect(screen.getByText("Telemetry stream unauthorized or forbidden.")).toBeInTheDocument();

    // Simulate WS error event
    act(() => {
      mockWsInstance.onerror?.();
    });
    expect(screen.getByText("Live telemetry WebSocket connection error.")).toBeInTheDocument();
  });
});
