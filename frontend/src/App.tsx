import React, { useCallback, useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  Activity,
  AlertCircle,
  Cpu,
  History,
  LogOut,
  Play,
  Shield,
  Sparkles,
  Square,
  Terminal,
} from "lucide-react";
import { AuthScreen } from "./components/AuthScreen";
import { DiagnosticsPanel } from "./components/DiagnosticsPanel";
import { HistoryComparisonView } from "./components/HistoryComparisonView";
import { TelemetryCharts } from "./components/TelemetryCharts";
import { InfrastructureScene, type NodeId } from "./components/three/InfrastructureScene";
import { api, getStoredToken, setStoredToken } from "./lib/api";
import type {
  HealthResponse,
  HttpMethod,
  LiveTelemetryState,
  MetricSnapshot,
  TestProfile,
  TestRunDetail,
  TestRunSummary,
  User,
} from "./types/kinetiq";

type TabId = "command" | "diagnostics" | "history" | "safety";

const DEFAULT_TELEMETRY: LiveTelemetryState = {
  isRunning: false,
  status: "idle",
  rps: 0,
  activeVus: 0,
  p50Ms: 0,
  p95Ms: 0,
  p99Ms: 0,
  avgLatencyMs: 0,
  errorRate: 0,
  totalRequests: 0,
  failedRequests: 0,
  topology: {
    edge_latency_ms: 0,
    api_latency_ms: 0,
    upstream_latency_ms: 0,
    throughput_rps: 0,
    health: "healthy",
  },
};

export function App() {
  const [user, setUser] = useState<User | null>(null);
  const [authChecking, setAuthChecking] = useState(true);
  const [activeTab, setActiveTab] = useState<TabId>("command");
  const [health, setHealth] = useState<HealthResponse | null>(null);

  // Test Configurator State
  const [testName, setTestName] = useState("Production API Baseline");
  const [method, setMethod] = useState<HttpMethod>("GET");
  const [targetUrl, setTargetUrl] = useState("https://httpbin.org/get");
  const [headersJson, setHeadersJson] = useState('{\n  "Accept": "application/json"\n}');
  const [bodyJson, setBodyJson] = useState('{\n  "sample": "kinetiq-payload"\n}');
  const [testType, setTestType] = useState<TestProfile>("gradual");
  const [virtualUsers, setVirtualUsers] = useState(12);
  const [durationSeconds, setDurationSeconds] = useState(15);

  // Execution & Telemetry State
  const [activeRun, setActiveRun] = useState<TestRunDetail | null>(null);
  const [historyRuns, setHistoryRuns] = useState<TestRunSummary[]>([]);
  const [snapshots, setSnapshots] = useState<MetricSnapshot[]>([]);
  const [telemetry, setTelemetry] = useState<LiveTelemetryState>(DEFAULT_TELEMETRY);
  const [selectedNode, setSelectedNode] = useState<NodeId | null>(null);
  const [launching, setLaunching] = useState(false);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);

  const wsRef = useRef<WebSocket | null>(null);

  const loadWorkspaceData = useCallback(async () => {
    try {
      const [h, runs] = await Promise.all([api.health(), api.listTests()]);
      setHealth(h);
      setHistoryRuns(runs);
    } catch {
      // ignore background refresh error
    }
  }, []);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setAuthChecking(false);
      return;
    }
    api
      .me()
      .then((u) => {
        setUser(u);
        loadWorkspaceData();
      })
      .catch(() => {
        setStoredToken(null);
      })
      .finally(() => setAuthChecking(false));
  }, [loadWorkspaceData]);

  useEffect(() => {
    return () => {
      if (wsRef.current) {
        wsRef.current.close();
      }
    };
  }, []);

  const connectTelemetrySocket = useCallback(
    (testId: number) => {
      if (wsRef.current) {
        wsRef.current.close();
      }
      const ws = new WebSocket(api.getWebSocketUrl(testId));
      wsRef.current = ws;

      ws.onopen = () => {
        const token = getStoredToken();
        if (!token) {
          ws.close();
          return;
        }
        ws.send(JSON.stringify({ type: "auth", token }));
      };

      ws.onerror = () => {
        setErrorBanner("Live telemetry WebSocket connection error.");
      };

      ws.onclose = (event) => {
        if (event.code === 4401 || event.code === 4403) {
          setErrorBanner("Telemetry stream unauthorized or forbidden.");
          setTelemetry((prev) => ({ ...prev, isRunning: false }));
        }
      };

      ws.onmessage = (event) => {
        try {
          const msg = JSON.parse(event.data);
          if (msg.type === "init") {
            const initSnaps: MetricSnapshot[] = msg.snapshots || [];
            setSnapshots(initSnaps);
            if (initSnaps.length > 0) {
              const last = initSnaps[initSnaps.length - 1];
              setTelemetry((prev) => ({
                ...prev,
                isRunning: msg.status === "running",
                status: msg.status,
                rps: last.rps,
                activeVus: last.active_vus,
                p50Ms: last.p50_ms,
                p95Ms: last.p95_ms,
                p99Ms: last.p99_ms,
                avgLatencyMs: last.avg_latency_ms,
                errorRate: last.error_rate,
              }));
            }
          } else if (msg.type === "telemetry") {
            const snap: MetricSnapshot = msg.snapshot;
            setSnapshots((prev) => [...prev, snap]);
            setTelemetry({
              isRunning: true,
              status: "running",
              rps: snap.rps,
              activeVus: snap.active_vus,
              p50Ms: snap.p50_ms,
              p95Ms: snap.p95_ms,
              p99Ms: snap.p99_ms,
              avgLatencyMs: snap.avg_latency_ms,
              errorRate: msg.totals?.error_rate ?? snap.error_rate,
              totalRequests: msg.totals?.total_requests ?? 0,
              failedRequests: msg.totals?.failed_requests ?? 0,
              topology: msg.topology,
            });
          } else if (msg.type === "completed") {
            setTelemetry((prev) => ({
              ...prev,
              isRunning: false,
              status: msg.status,
            }));
            api.getTest(testId).then((detail) => {
              setActiveRun(detail);
              setSnapshots(detail.snapshots);
            });
            loadWorkspaceData();
          } else if (msg.type === "error") {
            setTelemetry((prev) => ({ ...prev, isRunning: false, status: "failed" }));
            setErrorBanner(msg.message || "Test execution failed.");
            loadWorkspaceData();
          }
        } catch {
          // ignore malformed WS frames
        }
      };
    },
    [loadWorkspaceData]
  );

  const handleLaunchTest = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorBanner(null);

    let parsedHeaders: Record<string, string> | undefined;
    if (headersJson.trim()) {
      try {
        parsedHeaders = JSON.parse(headersJson);
      } catch {
        setErrorBanner("Headers must be valid JSON.");
        return;
      }
    }

    let parsedBody: unknown;
    if ((method === "POST" || method === "PUT") && bodyJson.trim()) {
      try {
        parsedBody = JSON.parse(bodyJson);
      } catch {
        setErrorBanner("Request body must be valid JSON.");
        return;
      }
    }

    setLaunching(true);
    setSnapshots([]);
    setTelemetry({ ...DEFAULT_TELEMETRY, isRunning: true, status: "queued" });

    try {
      const created = await api.createTest({
        name: testName,
        target_url: targetUrl,
        method,
        headers: parsedHeaders,
        request_body: parsedBody,
        test_type: testType,
        virtual_users: virtualUsers,
        duration_seconds: durationSeconds,
      });
      setActiveRun(created);
      connectTelemetrySocket(created.id);
      loadWorkspaceData();
    } catch (err) {
      setTelemetry(DEFAULT_TELEMETRY);
      setErrorBanner(err instanceof Error ? err.message : "Failed to start test.");
    } finally {
      setLaunching(false);
    }
  };

  const handleStopTest = async () => {
    if (!activeRun) return;
    try {
      await api.stopTest(activeRun.id);
      setTelemetry((prev) => ({ ...prev, status: "stopping" }));
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "Failed to stop test.");
    }
  };

  const handleInspectRun = async (id: number) => {
    try {
      const detail = await api.getTest(id);
      setActiveRun(detail);
      setSnapshots(detail.snapshots);
      setTelemetry({
        isRunning: detail.status === "running",
        status: detail.status,
        rps: detail.avg_rps,
        activeVus: detail.virtual_users,
        p50Ms: detail.p50_latency_ms,
        p95Ms: detail.p95_latency_ms,
        p99Ms: detail.p99_latency_ms,
        avgLatencyMs: detail.avg_latency_ms,
        errorRate: detail.error_rate,
        totalRequests: detail.total_requests,
        failedRequests: detail.failed_requests,
        topology: {
          edge_latency_ms: detail.p50_latency_ms * 0.25,
          api_latency_ms: detail.p50_latency_ms * 0.55,
          upstream_latency_ms: detail.p50_latency_ms * 0.2,
          throughput_rps: detail.avg_rps,
          health: detail.error_rate > 15 ? "critical" : detail.error_rate > 3 ? "degraded" : "healthy",
        },
      });
      if (detail.status === "running") {
        connectTelemetrySocket(detail.id);
      }
      setActiveTab("command");
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "Failed to load test run.");
    }
  };

  const handleLogout = () => {
    if (wsRef.current) wsRef.current.close();
    setStoredToken(null);
    setUser(null);
    setActiveRun(null);
    setHistoryRuns([]);
  };

  if (authChecking) {
    return (
      <div className="min-h-screen bg-obsidian flex items-center justify-center text-slate-400 font-mono text-sm">
        Initializing KINETIQ telemetry engine...
      </div>
    );
  }

  if (!user) {
    return (
      <AuthScreen
        onAuthenticated={(u) => {
          setUser(u);
          loadWorkspaceData();
        }}
      />
    );
  }

  const maxVUs = health?.guardrails.max_virtual_users ?? 100;
  const maxDuration = health?.guardrails.max_duration_seconds ?? 300;

  return (
    <div className="min-h-screen bg-obsidian cyber-grid text-slate-100 flex flex-col">
      {/* Top Navigation */}
      <header className="sticky top-0 z-30 border-b border-white/10 bg-obsidian/80 backdrop-blur-xl">
        <div className="max-w-[1600px] mx-auto px-4 lg:px-6 h-16 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="h-9 w-9 rounded-xl bg-gradient-to-br from-violet-500 to-cyan-500 flex items-center justify-center shadow-glow-violet">
              <Activity className="h-5 w-5 text-white" />
            </div>
            <div>
              <span className="font-display font-bold tracking-tight text-white text-lg">KINETIQ</span>
              <span className="hidden sm:inline-block ml-2 text-[11px] font-mono text-cyan-400 px-2 py-0.5 rounded bg-cyan-500/10 border border-cyan-500/20">
                v{health?.version ?? "1.0.0"}
              </span>
            </div>
          </div>

          <nav className="flex items-center gap-1 bg-charcoal-950/90 p-1 rounded-xl border border-white/10">
            {[
              { id: "command", label: "Command Center", icon: Terminal },
              { id: "diagnostics", label: "Diagnostics", icon: Sparkles },
              { id: "history", label: "History & Compare", icon: History },
              { id: "safety", label: "Safety & Health", icon: Shield },
            ].map((tab) => {
              const Icon = tab.icon;
              const active = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  aria-label={tab.label}
                  title={tab.label}
                  onClick={() => setActiveTab(tab.id as TabId)}
                  className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition ${
                    active
                      ? "bg-violet-600/25 text-white border border-violet-500/40"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  <span className="hidden md:inline">{tab.label}</span>
                </button>
              );
            })}
          </nav>

          <div className="flex items-center gap-3">
            <div className="hidden lg:flex items-center gap-2 px-3 py-1.5 rounded-lg bg-charcoal-900/90 border border-white/10 text-xs font-mono">
              <span
                className={`h-2 w-2 rounded-full ${
                  health?.status === "healthy" ? "bg-emerald-400" : "bg-amber-400"
                }`}
              />
              <span className="text-slate-300">API {health?.status ?? "checking"}</span>
            </div>

            <div className="text-right hidden sm:block">
              <p className="text-xs font-medium text-white">{user.full_name}</p>
              <p className="text-[11px] font-mono text-slate-400">{user.email}</p>
            </div>

            <button
              type="button"
              onClick={handleLogout}
              title="Sign Out"
              className="p-2 rounded-xl bg-charcoal-900 hover:bg-red-500/20 border border-white/10 text-slate-300 hover:text-red-300 transition"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="flex-1 max-w-[1600px] w-full mx-auto px-4 lg:px-6 py-6">
        {errorBanner && (
          <div className="mb-4 px-4 py-3 rounded-xl bg-red-500/10 border border-red-500/35 flex items-center justify-between gap-3 text-xs text-red-200">
            <div className="flex items-center gap-2">
              <AlertCircle className="h-4 w-4 text-red-400 shrink-0" />
              <span>{errorBanner}</span>
            </div>
            <button
              type="button"
              onClick={() => setErrorBanner(null)}
              className="text-red-300 hover:text-white font-mono"
            >
              DISMISS
            </button>
          </div>
        )}

        <AnimatePresence mode="wait">
          {activeTab === "command" && (
            <motion.div
              key="command"
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              transition={{ duration: 0.2 }}
              className="grid grid-cols-1 lg:grid-cols-12 gap-5"
            >
              {/* Left Configurator */}
              <form
                onSubmit={handleLaunchTest}
                className="lg:col-span-4 glass-panel rounded-2xl p-5 space-y-4 h-fit"
              >
                <div className="flex items-center justify-between">
                  <h2 className="text-base font-display font-semibold text-white">
                    Traffic & Endpoint Config
                  </h2>
                  <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-violet-500/15 text-violet-300 border border-violet-500/30">
                    SAFE MODE
                  </span>
                </div>

                <div>
                  <label className="block text-xs text-slate-300 mb-1">Test Run Name</label>
                  <input
                    type="text"
                    required
                    value={testName}
                    onChange={(e) => setTestName(e.target.value)}
                    className="w-full px-3 py-2 rounded-xl bg-charcoal-950 border border-white/10 text-sm text-white focus:outline-none focus:border-violet-500"
                  />
                </div>

                <div className="grid grid-cols-4 gap-2">
                  <div>
                    <label className="block text-xs text-slate-300 mb-1">Method</label>
                    <select
                      value={method}
                      onChange={(e) => setMethod(e.target.value as HttpMethod)}
                      className="w-full px-2.5 py-2 rounded-xl bg-charcoal-950 border border-white/10 text-xs font-mono text-cyan-300 focus:outline-none focus:border-violet-500"
                    >
                      <option value="GET">GET</option>
                      <option value="POST">POST</option>
                      <option value="PUT">PUT</option>
                      <option value="DELETE">DELETE</option>
                    </select>
                  </div>
                  <div className="col-span-3">
                    <label className="block text-xs text-slate-300 mb-1">Target API URL</label>
                    <input
                      type="url"
                      required
                      value={targetUrl}
                      onChange={(e) => setTargetUrl(e.target.value)}
                      placeholder="https://api.yourdomain.com/v1/health"
                      className="w-full px-3 py-2 rounded-xl bg-charcoal-950 border border-white/10 text-xs font-mono text-white focus:outline-none focus:border-violet-500"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs text-slate-300 mb-1.5">Traffic Profile</label>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5">
                    {(["constant", "gradual", "stress", "spike"] as TestProfile[]).map((profile) => (
                      <button
                        key={profile}
                        type="button"
                        onClick={() => setTestType(profile)}
                        className={`py-2 rounded-xl text-xs font-mono capitalize border transition ${
                          testType === profile
                            ? "bg-violet-600/25 border-violet-400 text-white"
                            : "bg-charcoal-950 border-white/10 text-slate-400 hover:text-slate-200"
                        }`}
                      >
                        {profile}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <div className="flex justify-between text-xs mb-1">
                      <span className="text-slate-300">Virtual Users</span>
                      <span className="font-mono text-cyan-300">{virtualUsers}</span>
                    </div>
                    <input
                      type="range"
                      min={1}
                      max={maxVUs}
                      value={virtualUsers}
                      onChange={(e) => setVirtualUsers(Number(e.target.value))}
                      className="w-full accent-violet-500"
                    />
                  </div>

                  <div>
                    <div className="flex justify-between text-xs mb-1">
                      <span className="text-slate-300">Duration (sec)</span>
                      <span className="font-mono text-cyan-300">{durationSeconds}s</span>
                    </div>
                    <input
                      type="range"
                      min={5}
                      max={maxDuration}
                      step={5}
                      value={durationSeconds}
                      onChange={(e) => setDurationSeconds(Number(e.target.value))}
                      className="w-full accent-cyan-500"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs text-slate-300 mb-1">
                    Headers (JSON — auth headers redacted in storage)
                  </label>
                  <textarea
                    rows={3}
                    value={headersJson}
                    onChange={(e) => setHeadersJson(e.target.value)}
                    className="w-full px-3 py-2 rounded-xl bg-charcoal-950 border border-white/10 text-xs font-mono text-slate-200 focus:outline-none focus:border-violet-500"
                  />
                </div>

                {(method === "POST" || method === "PUT") && (
                  <div>
                    <label className="block text-xs text-slate-300 mb-1">Request Body (JSON)</label>
                    <textarea
                      rows={3}
                      value={bodyJson}
                      onChange={(e) => setBodyJson(e.target.value)}
                      className="w-full px-3 py-2 rounded-xl bg-charcoal-950 border border-white/10 text-xs font-mono text-slate-200 focus:outline-none focus:border-violet-500"
                    />
                  </div>
                )}

                <div className="pt-1 flex gap-2">
                  <button
                    type="submit"
                    disabled={launching || telemetry.isRunning}
                    className="flex-1 flex items-center justify-center gap-2 py-2.5 rounded-xl bg-gradient-to-r from-violet-600 to-cyan-500 text-white text-sm font-medium hover:opacity-95 disabled:opacity-45 transition shadow-glow-violet"
                  >
                    <Play className="h-4 w-4" />
                    {launching ? "Starting..." : telemetry.isRunning ? "Running..." : "Launch Test"}
                  </button>

                  {telemetry.isRunning && (
                    <button
                      type="button"
                      onClick={handleStopTest}
                      className="px-4 py-2.5 rounded-xl bg-red-500/20 hover:bg-red-500/30 border border-red-500/40 text-red-200 text-sm font-medium flex items-center gap-1.5 transition"
                    >
                      <Square className="h-3.5 w-3.5 fill-current" />
                      Stop
                    </button>
                  )}
                </div>
              </form>

              {/* Right Telemetry + 3D Scene */}
              <div className="lg:col-span-8 space-y-4">
                <InfrastructureScene
                  telemetry={telemetry}
                  selectedNode={selectedNode}
                  onSelectNode={setSelectedNode}
                />

                {/* Live KPI Strip */}
                <div className="grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-6 gap-3">
                  {[
                    { label: "Throughput", value: `${telemetry.rps.toFixed(1)}`, unit: "RPS", color: "text-cyan-300" },
                    { label: "Active VUs", value: `${telemetry.activeVus}`, unit: "users", color: "text-violet-300" },
                    { label: "P50 Latency", value: `${telemetry.p50Ms.toFixed(1)}`, unit: "ms", color: "text-white" },
                    { label: "P95 Latency", value: `${telemetry.p95Ms.toFixed(1)}`, unit: "ms", color: "text-violet-300" },
                    { label: "P99 Latency", value: `${telemetry.p99Ms.toFixed(1)}`, unit: "ms", color: "text-amber-300" },
                    {
                      label: "Error Rate",
                      value: `${telemetry.errorRate.toFixed(2)}`,
                      unit: "%",
                      color: telemetry.errorRate > 3 ? "text-red-400" : "text-emerald-400",
                    },
                  ].map((kpi) => (
                    <div key={kpi.label} className="glass-panel rounded-xl px-3.5 py-3">
                      <p className="text-[11px] text-slate-400">{kpi.label}</p>
                      <div className="mt-1 flex items-baseline gap-1.5">
                        <span className={`text-xl font-mono font-semibold ${kpi.color}`}>{kpi.value}</span>
                        <span className="text-[10px] font-mono text-slate-500">{kpi.unit}</span>
                      </div>
                    </div>
                  ))}
                </div>

                <TelemetryCharts snapshots={snapshots} />
              </div>
            </motion.div>
          )}

          {activeTab === "diagnostics" && (
            <motion.div
              key="diagnostics"
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              transition={{ duration: 0.2 }}
            >
              <DiagnosticsPanel testRun={activeRun} />
            </motion.div>
          )}

          {activeTab === "history" && (
            <motion.div
              key="history"
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              transition={{ duration: 0.2 }}
            >
              <HistoryComparisonView
                runs={historyRuns}
                onSelectRun={handleInspectRun}
                onRefresh={loadWorkspaceData}
              />
            </motion.div>
          )}

          {activeTab === "safety" && (
            <motion.div
              key="safety"
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              transition={{ duration: 0.2 }}
              className="grid grid-cols-1 md:grid-cols-2 gap-4"
            >
              <div className="glass-panel rounded-2xl p-6 space-y-3">
                <div className="flex items-center gap-2 text-white font-display font-semibold">
                  <Cpu className="h-4 w-4 text-cyan-400" />
                  <span>System Health & Connectivity</span>
                </div>
                <div className="space-y-2 text-xs font-mono">
                  <div className="flex justify-between py-2 border-b border-white/5">
                    <span className="text-slate-400">Service Status</span>
                    <span className="text-emerald-400 uppercase">{health?.status ?? "unknown"}</span>
                  </div>
                  <div className="flex justify-between py-2 border-b border-white/5">
                    <span className="text-slate-400">Database</span>
                    <span className="text-cyan-300">{health?.database ?? "unknown"}</span>
                  </div>
                  <div className="flex justify-between py-2 border-b border-white/5">
                    <span className="text-slate-400">Active Tests</span>
                    <span className="text-white">{health?.active_tests ?? 0}</span>
                  </div>
                  <div className="flex justify-between py-2">
                    <span className="text-slate-400">Environment</span>
                    <span className="text-violet-300">{health?.environment ?? "development"}</span>
                  </div>
                </div>
              </div>

              <div className="glass-panel rounded-2xl p-6 space-y-3">
                <div className="flex items-center gap-2 text-white font-display font-semibold">
                  <Shield className="h-4 w-4 text-violet-400" />
                  <span>Traffic Safety Guardrails</span>
                </div>
                <div className="space-y-2 text-xs font-mono">
                  <div className="flex justify-between py-2 border-b border-white/5">
                    <span className="text-slate-400">Private / Local Targets</span>
                    <span className={health?.guardrails.allow_private_targets ? "text-amber-300" : "text-emerald-400"}>
                      {health?.guardrails.allow_private_targets ? "ENABLED (LOCAL DEV)" : "BLOCKED (SSRF SAFE)"}
                    </span>
                  </div>
                  <div className="flex justify-between py-2 border-b border-white/5">
                    <span className="text-slate-400">Max Virtual Users</span>
                    <span className="text-white">{health?.guardrails.max_virtual_users ?? 100}</span>
                  </div>
                  <div className="flex justify-between py-2 border-b border-white/5">
                    <span className="text-slate-400">Max Duration</span>
                    <span className="text-white">{health?.guardrails.max_duration_seconds ?? 300}s</span>
                  </div>
                  <div className="flex justify-between py-2">
                    <span className="text-slate-400">Max Concurrent Runs</span>
                    <span className="text-white">{health?.guardrails.max_concurrent_tests ?? 3}</span>
                  </div>
                </div>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </main>
    </div>
  );
}

export default App;
