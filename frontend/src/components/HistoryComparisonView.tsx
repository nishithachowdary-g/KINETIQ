import React, { useState } from "react";
import { ArrowUpDown, GitCompare, Trash2, Eye } from "lucide-react";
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
import type { ComparisonResponse, TestRunSummary } from "../types/kinetiq";

interface HistoryComparisonViewProps {
  runs: TestRunSummary[];
  onSelectRun: (id: number) => void;
  onRefresh: () => void;
}

export const HistoryComparisonView: React.FC<HistoryComparisonViewProps> = ({
  runs,
  onSelectRun,
  onRefresh,
}) => {
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [comparison, setComparison] = useState<ComparisonResponse | null>(null);
  const [comparing, setComparing] = useState(false);
  const [error, setError] = useState<string | null>(null);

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
            Select 2 to 5 runs to compare P50/P95/P99 latency, RPS, and error deltas against baseline.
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

      {/* Comparison Matrix & Visual Chart */}
      {comparison && (
        <div className="glass-panel rounded-2xl p-5 space-y-4 border border-violet-500/30">
          <div className="flex items-center gap-2 text-sm font-display font-semibold text-white">
            <ArrowUpDown className="h-4 w-4 text-cyan-400" />
            <span>Comparison Matrix & Profile Chart (Baseline: Run #{comparison.baseline_id})</span>
          </div>

          <div className="h-52">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={comparison.runs.map((r) => ({
                  label: `#${r.id} (${r.test_type})`,
                  avg_rps: r.avg_rps,
                  p95_ms: r.p95_latency_ms,
                }))}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                <XAxis dataKey="label" stroke="#64748b" fontSize={11} />
                <YAxis stroke="#64748b" fontSize={11} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0D1017",
                    border: "1px solid rgba(255,255,255,0.12)",
                    borderRadius: "10px",
                    fontSize: "12px",
                  }}
                />
                <Legend wrapperStyle={{ fontSize: "11px" }} />
                <Bar dataKey="avg_rps" name="Avg RPS" fill="#06B6D4" radius={[6, 6, 0, 0]} />
                <Bar dataKey="p95_ms" name="P95 Latency (ms)" fill="#8B5CF6" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>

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
                  <th className="py-2 pr-4">Error %</th>
                  <th className="py-2">Score</th>
                </tr>
              </thead>
              <tbody>
                {comparison.runs.map((r) => (
                  <tr key={r.id} className="border-b border-white/5 text-slate-200">
                    <td className="py-2.5 pr-4 font-sans font-medium text-white">
                      #{r.id} {r.name}
                    </td>
                    <td className="py-2.5 pr-4">
                      {r.test_type} / {r.virtual_users}
                    </td>
                    <td className="py-2.5 pr-4">
                      {r.avg_rps.toFixed(1)}{" "}
                      {r.id !== comparison.baseline_id && (
                        <span
                          className={
                            r.delta_vs_baseline.avg_rps_pct >= 0 ? "text-emerald-400" : "text-red-400"
                          }
                        >
                          ({r.delta_vs_baseline.avg_rps_pct >= 0 ? "+" : ""}
                          {r.delta_vs_baseline.avg_rps_pct}%)
                        </span>
                      )}
                    </td>
                    <td className="py-2.5 pr-4">{r.p50_latency_ms.toFixed(1)}</td>
                    <td className="py-2.5 pr-4">
                      {r.p95_latency_ms.toFixed(1)}{" "}
                      {r.id !== comparison.baseline_id && (
                        <span
                          className={
                            r.delta_vs_baseline.p95_latency_pct <= 0 ? "text-emerald-400" : "text-amber-400"
                          }
                        >
                          ({r.delta_vs_baseline.p95_latency_pct >= 0 ? "+" : ""}
                          {r.delta_vs_baseline.p95_latency_pct}%)
                        </span>
                      )}
                    </td>
                    <td className="py-2.5 pr-4">{r.p99_latency_ms.toFixed(1)}</td>
                    <td className="py-2.5 pr-4">{r.error_rate.toFixed(2)}%</td>
                    <td className="py-2.5">{r.health_score ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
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
                  <td className="py-3 pr-4 font-mono text-cyan-300">{run.avg_rps.toFixed(1)}</td>
                  <td className="py-3 pr-4 font-mono text-violet-300">{run.p95_latency_ms.toFixed(1)}ms</td>
                  <td className="py-3 pr-4 font-mono text-slate-200">{run.error_rate.toFixed(2)}%</td>
                  <td className="py-3 text-right">
                    <div className="inline-flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => onSelectRun(run.id)}
                        title="Inspect Run"
                        className="p-1.5 rounded-lg bg-charcoal-800 hover:bg-violet-600/30 text-slate-300 hover:text-white transition"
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
