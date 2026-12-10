import React from "react";
import { AlertTriangle, CheckCircle2, FileCode, FileSpreadsheet, FileText, Sparkles } from "lucide-react";
import { api } from "../lib/api";
import type { TestRunDetail } from "../types/kinetiq";

interface DiagnosticsPanelProps {
  testRun: TestRunDetail | null;
}

const severityStyles: Record<string, string> = {
  critical: "bg-red-500/15 text-red-300 border-red-500/35",
  high: "bg-amber-500/15 text-amber-300 border-amber-500/35",
  medium: "bg-violet-500/15 text-violet-300 border-violet-500/35",
  low: "bg-cyan-500/15 text-cyan-300 border-cyan-500/35",
};

export const DiagnosticsPanel: React.FC<DiagnosticsPanelProps> = ({ testRun }) => {
  if (!testRun) {
    return (
      <div className="glass-panel rounded-2xl p-8 text-center text-slate-400">
        Select or execute a test run to view intelligent diagnostics, anomaly detection, and downloadable reports.
      </div>
    );
  }

  const report = testRun.diagnostic_report;
  const breakdown = report?.score_breakdown;

  return (
    <div className="space-y-4">
      {/* Header & Export Actions */}
      <div className="glass-panel rounded-2xl p-5 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
        <div>
          <div className="flex items-center gap-2.5">
            <Sparkles className="h-4 w-4 text-violet-400" />
            <h2 className="text-base font-display font-semibold text-white">
              Intelligent Diagnostics — {testRun.name}
            </h2>
          </div>
          <p className="text-xs font-mono text-slate-400 mt-1">
            {testRun.method} {testRun.target_url} • {testRun.test_type.toUpperCase()} • {testRun.virtual_users} VUs
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => api.downloadReport(testRun.id, "markdown")}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-charcoal-800 hover:bg-charcoal-700 border border-white/10 text-slate-200 transition"
          >
            <FileText className="h-3.5 w-3.5 text-cyan-400" />
            Markdown
          </button>
          <button
            type="button"
            onClick={() => api.downloadReport(testRun.id, "json")}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-charcoal-800 hover:bg-charcoal-700 border border-white/10 text-slate-200 transition"
          >
            <FileCode className="h-3.5 w-3.5 text-violet-400" />
            JSON
          </button>
          <button
            type="button"
            onClick={() => api.downloadReport(testRun.id, "csv")}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-charcoal-800 hover:bg-charcoal-700 border border-white/10 text-slate-200 transition"
          >
            <FileSpreadsheet className="h-3.5 w-3.5 text-emerald-400" />
            CSV Telemetry
          </button>
        </div>
      </div>

      {/* Summary & Stability Score Breakdown */}
      {report ? (
        <div className="grid grid-cols-1 lg:grid-cols-4 gap-4">
          <div className="glass-panel rounded-2xl p-5 flex flex-col justify-between">
            <span className="text-xs uppercase tracking-wider text-slate-400">Stability Score</span>
            <div className="my-2 flex items-baseline gap-3">
              <span className="text-4xl font-display font-bold text-white">{report.health_score}</span>
              <span className="text-sm font-mono text-slate-400">/ 100</span>
              <span className="ml-auto px-2.5 py-1 rounded-lg text-sm font-mono font-bold bg-violet-500/20 text-violet-300 border border-violet-500/35">
                Grade {report.grade}
              </span>
            </div>
            <div className="text-xs font-mono text-slate-400 mb-2">
              Tail Amplification: <span className="text-cyan-300">{report.tail_amplification_ratio}x</span>
            </div>
            {breakdown && (
              <div className="pt-2 border-t border-white/10 space-y-1 text-[11px] font-mono text-slate-400">
                <div className="flex justify-between">
                  <span>Error Penalty</span>
                  <span className="text-red-300">-{breakdown.error_penalty}</span>
                </div>
                <div className="flex justify-between">
                  <span>Tail Latency Penalty</span>
                  <span className="text-amber-300">-{breakdown.tail_latency_penalty}</span>
                </div>
                <div className="flex justify-between">
                  <span>Degradation Penalty</span>
                  <span className="text-violet-300">-{breakdown.degradation_penalty}</span>
                </div>
                <div className="flex justify-between">
                  <span>Anomaly Penalty</span>
                  <span className="text-cyan-300">-{breakdown.anomaly_penalty}</span>
                </div>
              </div>
            )}
          </div>

          <div className="lg:col-span-3 glass-panel rounded-2xl p-5 flex flex-col justify-between gap-4">
            <div>
              <span className="text-xs uppercase tracking-wider text-slate-400">Executive Assessment</span>
              <p className="text-sm text-slate-200 leading-relaxed mt-2">{report.summary}</p>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 pt-3 border-t border-white/10 text-xs font-mono">
              <div>
                <p className="text-[10px] text-slate-400">MIN</p>
                <p className="text-slate-200">{testRun.min_latency_ms.toFixed(1)} ms</p>
              </div>
              <div>
                <p className="text-[10px] text-slate-400">P50</p>
                <p className="text-cyan-300">{testRun.p50_latency_ms.toFixed(1)} ms</p>
              </div>
              <div>
                <p className="text-[10px] text-slate-400">P95</p>
                <p className="text-violet-300">{testRun.p95_latency_ms.toFixed(1)} ms</p>
              </div>
              <div>
                <p className="text-[10px] text-slate-400">P99</p>
                <p className="text-amber-300">{testRun.p99_latency_ms.toFixed(1)} ms</p>
              </div>
              <div>
                <p className="text-[10px] text-slate-400">MAX</p>
                <p className="text-red-300">{testRun.max_latency_ms.toFixed(1)} ms</p>
              </div>
            </div>
          </div>
        </div>
      ) : (
        <div className="glass-panel rounded-2xl p-5 text-sm text-slate-400 font-mono">
          Diagnostic report is generated automatically when the test run completes.
        </div>
      )}

      {/* Findings & Anomalies Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Findings */}
        <div className="glass-panel rounded-2xl p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-display font-semibold text-white">Root-Cause Findings</h3>
            <span className="text-xs font-mono text-slate-400">{report?.findings.length ?? 0} items</span>
          </div>

          {report?.findings.map((finding, idx) => (
            <div key={idx} className="p-4 rounded-xl bg-charcoal-950/80 border border-white/10 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-sm font-medium text-white">{finding.title}</span>
                <div className="flex items-center gap-1.5">
                  <span className="text-[10px] font-mono uppercase px-2 py-0.5 rounded bg-white/5 border border-white/10 text-slate-300">
                    {finding.classification === "statistical_anomaly" ? "Statistical Anomaly" : "Confirmed Symptom"}
                  </span>
                  <span
                    className={`text-[10px] font-mono uppercase px-2 py-0.5 rounded border ${
                      severityStyles[finding.severity] || severityStyles.low
                    }`}
                  >
                    {finding.severity}
                  </span>
                </div>
              </div>

              {finding.observed_behaviour && (
                <p className="text-xs text-slate-200">
                  <span className="font-mono text-slate-400">Observed: </span>
                  {finding.observed_behaviour}
                </p>
              )}
              <p className="text-xs text-slate-300">
                <span className="font-mono text-slate-400">Evidence: </span>
                {finding.evidence}
              </p>
              {finding.possible_explanation && (
                <p className="text-xs text-violet-300/90">
                  <span className="font-mono text-slate-400">Explanation: </span>
                  {finding.possible_explanation}
                </p>
              )}
              <p className="text-xs text-cyan-300/90">
                <span className="font-mono text-slate-400">Investigation: </span>
                {finding.recommendation}
              </p>
            </div>
          ))}
        </div>

        {/* Anomalies */}
        <div className="glass-panel rounded-2xl p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-display font-semibold text-white">
              Statistical & ML Anomalies
            </h3>
            <span className="text-xs font-mono text-slate-400">{testRun.anomalies.length} detected</span>
          </div>

          {testRun.anomalies.length === 0 ? (
            <div className="p-4 rounded-xl bg-emerald-500/10 border border-emerald-500/25 flex items-center gap-3 text-xs text-emerald-300">
              <CheckCircle2 className="h-4 w-4 shrink-0" />
              <span>No statistical Z-score or IsolationForest anomalies detected during this run.</span>
            </div>
          ) : (
            testRun.anomalies.map((anom) => (
              <div key={anom.id} className="p-3.5 rounded-xl bg-charcoal-950/80 border border-white/10 space-y-1">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <AlertTriangle className="h-3.5 w-3.5 text-amber-400" />
                    <span className="text-xs font-mono text-white">
                      t+{anom.elapsed_sec}s • {anom.metric_name}
                    </span>
                  </div>
                  <span
                    className={`text-[10px] font-mono uppercase px-2 py-0.5 rounded border ${
                      severityStyles[anom.severity] || severityStyles.medium
                    }`}
                  >
                    {anom.severity}
                  </span>
                </div>
                <p className="text-xs text-slate-300">{anom.description}</p>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
};
