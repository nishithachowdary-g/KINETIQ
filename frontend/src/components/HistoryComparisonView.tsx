import React, { useState } from "react";
import { ArrowUpDown, GitCompare, Trash2, Eye, TrendingUp, TrendingDown, Info } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../lib/api";
import { HistoricalRunDetailView } from "./HistoricalRunDetailView";
import type { ComparisonResponse, TestRunDetail, TestRunSummary } from "../types/kinetiq";

interface HistoryComparisonViewProps {
  runs: TestRunSummary[];
  onRefresh: () => void;
}

const tooltipStyle = {
  backgroundColor: "#0D1017",
  border: "1px solid rgba(255,255,255,0.12)",
  borderRadius: "10px",
  fontSize: "12px",
};

function formatPctDelta(pct: number | null): string {
  if (pct === null || Number.isNaN(pct)) return "N/A (base 0)";
  return `${pct >= 0 ? "+" : ""}${pct.toFixed(2)}%`;
}

export const HistoryComparisonView: React.FC<HistoryComparisonViewProps> = ({
  runs,
  onRefresh,
}) => {
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [comparison, setComparison] = useState<ComparisonResponse | null>(null);
  const [comparing, setComparing] = useState(false);
  const [inspectedRun, setInspectedRun] = useState<TestRunDetail | null>(null);
  const [inspecting, setInspecting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleInspect = async (id: number) => {
    setInspecting(true);
    setError(null);
    try {
      const detail = await api.getTest(id);
      setInspectedRun(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load test details");
    } finally {
      setInspecting(false);
    }
  };

  if (inspectedRun) {
    return <HistoricalRunDetailView run={inspectedRun} onBack={() => setInspectedRun(null)} />;
  }

  const toggleSelect = (id: number) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : prev.length < 5 ? [...prev, id] : prev
    );
  };

  const handleCompare = async () => {
    if (selectedIds.length < 2) return;
    setComparing(true);
    setError(null);
    try {
      const res = await api.compareTests(selectedIds);
      setComparison(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Comparison failed");
    } finally {
      setComparing(false);
    }
  };

  const handleDelete = async (id: number) => {
    try {
      await api.deleteTest(id);
      setSelectedIds((prev) => prev.filter((x) => x !== id));
      onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete run");
    }
  };

  return (
    <div className="space-y-4">
      {/* Toolbar */}
      <div className="glass-panel rounded-2xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-display font-semibold text-white">
            Historical Test Runs & Performance Comparison
          </h2>
          <p className="text-xs text-slate-400">
            Select 2 to 5 runs (first selected = baseline) to compare RPS, P50/P95/P99 latency, and error-rate deltas.
          </p>
        </div>

        <button
          type="button"
          disabled={selectedIds.length < 2 || comparing}
          onClick={handleCompare}
          className="flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-medium bg-gradient-to-r from-violet-600 to-cyan-500 text-white disabled:opacity-40 transition"
        >
          <GitCompare className="h-4 w-4" />
          {comparing ? "Comparing..." : `Compare Selected (${selectedIds.length})`}
        </button>
      </div>

      {error && (
        <div className="px-4 py-2.5 rounded-xl bg-red-500/10 border border-red-500/30 text-xs text-red-300">
          {error}
        </div>
      )}

      {/* Comparison Matrix, Separate Charts & Intelligent Summary */}
      {comparison && (
        <div className="glass-panel rounded-2xl p-5 space-y-5 border border-violet-500/30">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-sm font-display font-semibold text-white">
              <ArrowUpDown className="h-4 w-4 text-cyan-400" />
              <span>Comparison Matrix & Profile Chart (Baseline: Run #{comparison.baseline_id})</span>
            </div>
            <span className="text-[11px] font-mono text-slate-400">
              {comparison.runs.length} runs compared • Error deltas in percentage points (pp)
            </span>
          </div>

          {/* Two Properly Scaled Charts (Never mixing RPS & ms on one axis) */}
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
            <div className="p-4 rounded-xl bg-charcoal-950/70 border border-white/10">
              <h3 className="text-xs font-display font-semibold text-white mb-1">
                Throughput (Avg RPS) & Error Rate (%)
              </h3>
              <p className="text-[11px] text-slate-400 mb-3">
                Dual-axis view: left axis RPS, right axis Error %
              </p>
              <div className="h-52">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={comparison.runs.map((r) => ({
                      label: `#${r.id} (${r.test_type})`,
                      avg_rps: r.avg_rps,
                      error_rate: r.error_rate,
                    }))}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                    <XAxis dataKey="label" stroke="#64748b" fontSize={11} />
                    <YAxis yAxisId="rps" stroke="#06B6D4" fontSize={11} unit=" rps" />
                    <YAxis yAxisId="err" orientation="right" stroke="#EF4444" fontSize={11} unit="%" domain={[0, 100]} />
                    <Tooltip contentStyle={tooltipStyle} />
                    <Legend wrapperStyle={{ fontSize: "11px" }} />
                    <Bar yAxisId="rps" dataKey="avg_rps" name="Avg RPS" fill="#06B6D4" radius={[6, 6, 0, 0]} />
                    <Bar yAxisId="err" dataKey="error_rate" name="Error Rate (%)" fill="#EF4444" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="p-4 rounded-xl bg-charcoal-950/70 border border-white/10">
              <h3 className="text-xs font-display font-semibold text-white mb-1">
                Latency Percentiles (P50 / P95 / P99 ms)
              </h3>
              <p className="text-[11px] text-slate-400 mb-3">
                Dedicated millisecond scale across compared runs
              </p>
              <div className="h-52">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={comparison.runs.map((r) => ({
                      label: `#${r.id} (${r.test_type})`,
                      p50: r.p50_latency_ms,
                      p95: r.p95_latency_ms,
                      p99: r.p99_latency_ms,
                    }))}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                    <XAxis dataKey="label" stroke="#64748b" fontSize={11} />
                    <YAxis stroke="#8B5CF6" fontSize={11} unit="ms" />
                    <Tooltip contentStyle={tooltipStyle} />
                    <Legend wrapperStyle={{ fontSize: "11px" }} />
                    <Bar dataKey="p50" name="P50 (ms)" fill="#06B6D4" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="p95" name="P95 (ms)" fill="#8B5CF6" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="p99" name="P99 (ms)" fill="#F59E0B" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>

          {/* All-Metric Comparison Table */}
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs font-mono">
              <thead>
                <tr className="border-b border-white/10 text-slate-400">
                  <th className="py-2 pr-4">Run</th>
                  <th className="py-2 pr-4">Profile / VUs</th>
                  <th className="py-2 pr-4">Avg RPS</th>
                  <th className="py-2 pr-4">P50 (ms)</th>
                  <th className="py-2 pr-4">P95 (ms)</th>
                  <th className="py-2 pr-4">P99 (ms)</th>
                  <th className="py-2 pr-4">Error Rate</th>
                  <th className="py-2">Score</th>
                </tr>
              </thead>
              <tbody>
                {comparison.runs.map((r) => {
                  const isBase = r.id === comparison.baseline_id;
                  const d = r.delta_vs_baseline;
                  return (
                    <tr key={r.id} className="border-b border-white/5 text-slate-200">
                      <td className="py-2.5 pr-4 font-sans font-medium text-white">
                        #{r.id} {r.name}{" "}
                        {isBase && (
                          <span className="ml-1 text-[10px] font-mono px-1.5 py-0.5 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/30">
                            BASE
                          </span>
                        )}
                      </td>
                      <td className="py-2.5 pr-4">
                        {r.test_type} / {r.virtual_users}
                      </td>
                      <td className="py-2.5 pr-4">
                        <div>{r.avg_rps.toFixed(2)}</div>
                        {!isBase && (
                          <div
                            className={`text-[11px] ${
                              (d.avg_rps_pct ?? 0) >= 0 ? "text-emerald-400" : "text-red-400"
                            }`}
                          >
                            {formatPctDelta(d.avg_rps_pct)}
                          </div>
                        )}
                      </td>
                      <td className="py-2.5 pr-4">
                        <div>{r.p50_latency_ms.toFixed(2)}</div>
                        {!isBase && (
                          <div
                            className={`text-[11px] ${
                              (d.p50_latency_pct ?? 0) <= 0 ? "text-emerald-400" : "text-amber-400"
                            }`}
                          >
                            {formatPctDelta(d.p50_latency_pct)}
                          </div>
                        )}
                      </td>
                      <td className="py-2.5 pr-4">
                        <div>{r.p95_latency_ms.toFixed(2)}</div>
                        {!isBase && (
                          <div
                            className={`text-[11px] ${
                              (d.p95_latency_pct ?? 0) <= 0 ? "text-emerald-400" : "text-amber-400"
                            }`}
                          >
                            {formatPctDelta(d.p95_latency_pct)}
                          </div>
                        )}
                      </td>
                      <td className="py-2.5 pr-4">
                        <div>{r.p99_latency_ms.toFixed(2)}</div>
                        {!isBase && (
                          <div
                            className={`text-[11px] ${
                              (d.p99_latency_pct ?? 0) <= 0 ? "text-emerald-400" : "text-amber-400"
                            }`}
                          >
                            {formatPctDelta(d.p99_latency_pct)}
                          </div>
                        )}
                      </td>
                      <td className="py-2.5 pr-4">
                        <div>{r.error_rate.toFixed(2)}%</div>
                        {!isBase && (
                          <div
                            className={`text-[11px] ${
                              d.error_rate_pp_diff <= 0 ? "text-emerald-400" : "text-red-400"
                            }`}
                          >
                            {d.error_rate_pp_diff >= 0 ? "+" : ""}
                            {d.error_rate_pp_diff.toFixed(2)} pp
                            {d.error_rate_rel_pct !== null ? ` (${formatPctDelta(d.error_rate_rel_pct)} rel)` : ""}
                          </div>
                        )}
                      </td>
                      <td className="py-2.5">{r.health_score ?? "—"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* Intelligent Comparison Summary */}
          {comparison.summary && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-3 pt-2 border-t border-white/10">
              <div className="p-3.5 rounded-xl bg-charcoal-950/70 border border-white/10 space-y-1.5">
                <div className="flex items-center gap-1.5 text-xs font-display font-semibold text-emerald-300">
                  <TrendingUp className="h-3.5 w-3.5" />
                  <span>Observed Improvements & Tail Latency</span>
                </div>
                {comparison.summary.improvements.length === 0 ? (
                  <p className="text-xs text-slate-400">No material improvements (&gt;=2% RPS or &gt;=5% latency/0.5pp error) over baseline.</p>
                ) : (
                  comparison.summary.improvements.map((item, i) => (
                    <p key={i} className="text-xs text-slate-200">• {item}</p>
                  ))
                )}
                {comparison.summary.tail_latency_changes.map((item, i) => (
                  <p key={`tail-${i}`} className="text-xs text-cyan-300/90">• {item}</p>
                ))}
              </div>

              <div className="p-3.5 rounded-xl bg-charcoal-950/70 border border-white/10 space-y-1.5">
                <div className="flex items-center gap-1.5 text-xs font-display font-semibold text-amber-300">
                  <TrendingDown className="h-3.5 w-3.5" />
                  <span>Observed Regressions & Reliability</span>
                </div>
                {comparison.summary.regressions.length === 0 ? (
                  <p className="text-xs text-slate-400">No material regressions detected vs baseline.</p>
                ) : (
                  comparison.summary.regressions.map((item, i) => (
                    <p key={i} className="text-xs text-slate-200">• {item}</p>
                  ))
                )}
                {comparison.summary.reliability_changes.map((item, i) => (
                  <p key={`rel-${i}`} className="text-xs text-violet-300/90">• {item}</p>
                ))}
                <p className="text-[11px] text-slate-400 pt-1 flex items-start gap-1.5">
                  <Info className="h-3.5 w-3.5 shrink-0 mt-0.5 text-slate-500" />
                  <span>{comparison.summary.methodology_note}</span>
                </p>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Historical Table */}
      <div className="glass-panel rounded-2xl p-4 overflow-x-auto">
        {runs.length === 0 ? (
          <p className="text-center py-8 text-sm text-slate-400 font-mono">No historical test runs recorded yet.</p>
        ) : (
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-white/10 text-slate-400 font-mono">
                <th className="py-2.5 pr-3">Compare</th>
                <th className="py-2.5 pr-4">Test Name</th>
                <th className="py-2.5 pr-4">Endpoint</th>
                <th className="py-2.5 pr-4">Profile</th>
                <th className="py-2.5 pr-4">Status</th>
                <th className="py-2.5 pr-4">Avg RPS</th>
                <th className="py-2.5 pr-4">P95</th>
                <th className="py-2.5 pr-4">Error %</th>
                <th className="py-2.5 text-right">Actions</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((run) => (
                <tr key={run.id} className="border-b border-white/5 hover:bg-white/[0.02] transition">
                  <td className="py-3 pr-3">
                    <input
                      type="checkbox"
                      checked={selectedIds.includes(run.id)}
                      onChange={() => toggleSelect(run.id)}
                      aria-label={`Select run ${run.name} for comparison`}
                      className="rounded border-white/20 bg-charcoal-950 text-violet-500 focus:ring-violet-500"
                    />
                  </td>
                  <td className="py-3 pr-4 font-medium text-white">{run.name}</td>
                  <td className="py-3 pr-4 font-mono text-slate-300 max-w-[260px] truncate">
                    <span className="text-cyan-400 mr-1.5">{run.method}</span>
                    {run.target_url}
                  </td>
                  <td className="py-3 pr-4 font-mono text-slate-300">
                    {run.test_type} ({run.virtual_users} VUs)
                  </td>
                  <td className="py-3 pr-4">
                    <span className="px-2 py-0.5 rounded font-mono text-[10px] uppercase bg-white/5 border border-white/10 text-slate-200">
                      {run.status}
                    </span>
                  </td>
                  <td className="py-3 pr-4 font-mono text-cyan-300">{run.avg_rps.toFixed(2)}</td>
                  <td className="py-3 pr-4 font-mono text-violet-300">{run.p95_latency_ms.toFixed(2)}ms</td>
                  <td className="py-3 pr-4 font-mono text-slate-200">{run.error_rate.toFixed(2)}%</td>
                  <td className="py-3 text-right">
                    <div className="inline-flex items-center gap-1.5">
                      <button
                        type="button"
                        disabled={inspecting}
                        onClick={() => handleInspect(run.id)}
                        title="Inspect Run"
                        className="p-1.5 rounded-lg bg-charcoal-800 hover:bg-violet-600/30 text-slate-300 hover:text-white disabled:opacity-40 transition"
                      >
                        <Eye className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => handleDelete(run.id)}
                        title="Delete Run"
                        className="p-1.5 rounded-lg bg-charcoal-800 hover:bg-red-500/30 text-slate-300 hover:text-red-300 transition"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
};
