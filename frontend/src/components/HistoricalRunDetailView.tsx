import React from "react";
import { ArrowLeft, Clock, Globe, Settings2, ShieldCheck } from "lucide-react";
import { DiagnosticsPanel } from "./DiagnosticsPanel";
import { TelemetryCharts } from "./TelemetryCharts";
import type { TestRunDetail } from "../types/kinetiq";

interface HistoricalRunDetailViewProps {
  run: TestRunDetail;
  onBack: () => void;
}

export const HistoricalRunDetailView: React.FC<HistoricalRunDetailViewProps> = ({ run, onBack }) => {
  const redactedHeaders = Object.entries(run.headers_redacted || {});
  const statusCodes = Object.entries(run.status_distribution || {});

  return (
    <div className="space-y-4">
      {/* Top Bar with Back Navigation */}
      <div className="glass-panel rounded-2xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={onBack}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-medium bg-charcoal-800 hover:bg-charcoal-700 border border-white/10 text-slate-200 transition"
          >
            <ArrowLeft className="h-3.5 w-3.5 text-cyan-400" />
            Back to History & Compare
          </button>
          <div>
            <h2 className="text-base font-display font-semibold text-white">
              Run #{run.id} — {run.name}
            </h2>
            <p className="text-xs font-mono text-slate-400">
              {run.method} {run.target_url}
            </p>
          </div>
        </div>

        <span className="px-2.5 py-1 rounded-lg font-mono text-xs uppercase bg-violet-500/15 text-violet-200 border border-violet-500/35">
          {run.status}
        </span>
      </div>

      {/* Stored Configuration & Execution Metadata */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="glass-panel rounded-2xl p-5 space-y-3">
          <div className="flex items-center gap-2 text-sm font-display font-semibold text-white">
            <Settings2 className="h-4 w-4 text-cyan-400" />
            <span>Test Configuration</span>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs font-mono">
            <div>
              <p className="text-[10px] text-slate-400 uppercase">Profile</p>
              <p className="text-slate-100 mt-0.5">{run.test_type}</p>
            </div>
            <div>
              <p className="text-[10px] text-slate-400 uppercase">Virtual Users</p>
              <p className="text-violet-300 mt-0.5">{run.virtual_users} VUs</p>
            </div>
            <div>
              <p className="text-[10px] text-slate-400 uppercase">Duration</p>
              <p className="text-cyan-300 mt-0.5">{run.duration_seconds}s</p>
            </div>
          </div>

          <div className="pt-2 border-t border-white/10">
            <p className="text-[10px] font-mono text-slate-400 uppercase mb-1.5 flex items-center gap-1.5">
              <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" />
              Stored Headers (Redacted)
            </p>
            {redactedHeaders.length === 0 ? (
              <p className="text-xs font-mono text-slate-500">No custom headers recorded.</p>
            ) : (
              <div className="flex flex-wrap gap-2">
                {redactedHeaders.map(([k, v]) => (
                  <span
                    key={k}
                    className="px-2 py-1 rounded bg-charcoal-950 border border-white/10 text-[11px] font-mono text-slate-300"
                  >
                    {k}: {v}
                  </span>
                ))}
              </div>
            )}
          </div>
        </div>

        <div className="glass-panel rounded-2xl p-5 space-y-3">
          <div className="flex items-center gap-2 text-sm font-display font-semibold text-white">
            <Clock className="h-4 w-4 text-violet-400" />
            <span>Execution & Stored Metrics</span>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs font-mono">
            <div>
              <p className="text-[10px] text-slate-400 uppercase">Requests</p>
              <p className="text-white mt-0.5">{run.total_requests}</p>
            </div>
            <div>
              <p className="text-[10px] text-slate-400 uppercase">Failed</p>
              <p className="text-red-300 mt-0.5">{run.failed_requests}</p>
            </div>
            <div>
              <p className="text-[10px] text-slate-400 uppercase">Avg / Peak RPS</p>
              <p className="text-cyan-300 mt-0.5">
                {run.avg_rps.toFixed(2)} / {run.peak_rps.toFixed(2)}
              </p>
            </div>
            <div>
              <p className="text-[10px] text-slate-400 uppercase">Error Rate</p>
              <p className="text-amber-300 mt-0.5">{run.error_rate.toFixed(2)}%</p>
            </div>
          </div>

          <div className="pt-2 border-t border-white/10">
            <p className="text-[10px] font-mono text-slate-400 uppercase mb-1.5 flex items-center gap-1.5">
              <Globe className="h-3.5 w-3.5 text-cyan-400" />
              Status Code Distribution
            </p>
            {statusCodes.length === 0 ? (
              <p className="text-xs font-mono text-slate-500">No status distribution recorded.</p>
            ) : (
              <div className="flex flex-wrap gap-2">
                {statusCodes.map(([code, cnt]) => (
                  <span
                    key={code}
                    className="px-2 py-1 rounded bg-charcoal-950 border border-white/10 text-[11px] font-mono text-slate-200"
                  >
                    {code}: {cnt}
                  </span>
                ))}
              </div>
            )}
          </div>

          {run.error_message && (
            <div className="px-3 py-2 rounded-lg bg-red-500/10 border border-red-500/30 text-xs font-mono text-red-300">
              {run.error_message}
            </div>
          )}
        </div>
      </div>

      {/* Stored Telemetry Charts */}
      <TelemetryCharts snapshots={run.snapshots} />

      {/* Stored Diagnostics & Report Downloads */}
      <DiagnosticsPanel testRun={run} />
    </div>
  );
};
