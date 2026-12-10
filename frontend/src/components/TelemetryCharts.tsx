import React from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from "recharts";
import type { MetricSnapshot } from "../types/kinetiq";

interface TelemetryChartsProps {
  snapshots: MetricSnapshot[];
}

const tooltipStyle = {
  backgroundColor: "#0D1017",
  border: "1px solid rgba(255,255,255,0.12)",
  borderRadius: "10px",
  fontSize: "12px",
};

export const TelemetryCharts: React.FC<TelemetryChartsProps> = ({ snapshots }) => {
  if (snapshots.length === 0) {
    return (
      <div className="glass-panel rounded-2xl p-6 text-center text-sm text-slate-400 font-mono">
        No telemetry frames yet. Launch a performance test to stream real-time latency and throughput curves.
      </div>
    );
  }

  const latest = snapshots[snapshots.length - 1];
  const percentileBars = [
    { metric: "AVG", ms: latest.avg_latency_ms },
    { metric: "P50", ms: latest.p50_ms },
    { metric: "P95", ms: latest.p95_ms },
    { metric: "P99", ms: latest.p99_ms },
  ];

  const vuScalingData = snapshots.map((s) => ({
    active_vus: s.active_vus,
    rps: s.rps,
    p95_ms: s.p95_ms,
  }));

  return (
    <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
      {/* 1. Latency Percentiles Over Time */}
      <div className="glass-panel rounded-2xl p-4">
        <div className="flex items-center justify-between mb-3">
          <div>
            <h3 className="text-sm font-display font-semibold text-white">Latency Percentiles (ms)</h3>
            <p className="text-xs text-slate-400">P50, P95, and P99 response times per second</p>
          </div>
          <span className="text-[11px] font-mono text-cyan-300">REAL-TIME</span>
        </div>
        <div className="h-56">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={snapshots}>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
              <XAxis dataKey="elapsed_sec" tickFormatter={(v) => `${v}s`} stroke="#64748b" fontSize={11} />
              <YAxis stroke="#64748b" fontSize={11} />
              <Tooltip contentStyle={tooltipStyle} />
              <Legend wrapperStyle={{ fontSize: "11px" }} />
              <Line type="monotone" dataKey="p50_ms" name="P50" stroke="#06B6D4" strokeWidth={2} dot={false} />
              <Line type="monotone" dataKey="p95_ms" name="P95" stroke="#8B5CF6" strokeWidth={2} dot={false} />
              <Line type="monotone" dataKey="p99_ms" name="P99" stroke="#F59E0B" strokeWidth={2} dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* 2. Throughput & Virtual Users */}
      <div className="glass-panel rounded-2xl p-4">
        <div className="flex items-center justify-between mb-3">
          <div>
            <h3 className="text-sm font-display font-semibold text-white">Throughput (RPS) & Concurrency</h3>
            <p className="text-xs text-slate-400">Requests/sec vs active virtual users</p>
          </div>
          <span className="text-[11px] font-mono text-violet-300">STREAMING</span>
        </div>
        <div className="h-56">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={snapshots}>
              <defs>
                <linearGradient id="rpsFill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#06B6D4" stopOpacity={0.35} />
                  <stop offset="95%" stopColor="#06B6D4" stopOpacity={0.0} />
                </linearGradient>
                <linearGradient id="vuFill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#8B5CF6" stopOpacity={0.25} />
                  <stop offset="95%" stopColor="#8B5CF6" stopOpacity={0.0} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
              <XAxis dataKey="elapsed_sec" tickFormatter={(v) => `${v}s`} stroke="#64748b" fontSize={11} />
              <YAxis stroke="#64748b" fontSize={11} />
              <Tooltip contentStyle={tooltipStyle} />
              <Legend wrapperStyle={{ fontSize: "11px" }} />
              <Area type="monotone" dataKey="rps" name="RPS" stroke="#06B6D4" fill="url(#rpsFill)" strokeWidth={2} />
              <Area type="monotone" dataKey="active_vus" name="Active VUs" stroke="#8B5CF6" fill="url(#vuFill)" strokeWidth={1.8} />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* 3. Throughput vs Virtual Users (Scaling Curve) */}
      <div className="glass-panel rounded-2xl p-4">
        <div className="flex items-center justify-between mb-3">
          <div>
            <h3 className="text-sm font-display font-semibold text-white">Throughput vs Virtual Users</h3>
            <p className="text-xs text-slate-400">Concurrency scaling efficiency (VUs vs RPS)</p>
          </div>
          <span className="text-[11px] font-mono text-cyan-300">SATURATION</span>
        </div>
        <div className="h-52">
          <ResponsiveContainer width="100%" height="100%">
            <ScatterChart>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
              <XAxis type="number" dataKey="active_vus" name="Virtual Users" stroke="#64748b" fontSize={11} />
              <YAxis type="number" dataKey="rps" name="RPS" stroke="#64748b" fontSize={11} />
              <ZAxis type="number" dataKey="p95_ms" range={[50, 220]} name="P95 (ms)" />
              <Tooltip cursor={{ strokeDasharray: "3 3" }} contentStyle={tooltipStyle} />
              <Scatter name="VU-RPS Samples" data={vuScalingData} fill="#22D3EE" />
            </ScatterChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* 4. Error-Rate Progression & Latest Percentile Distribution */}
      <div className="glass-panel rounded-2xl p-4">
        <div className="flex items-center justify-between mb-3">
          <div>
            <h3 className="text-sm font-display font-semibold text-white">
              Error Progression & Latency Distribution
            </h3>
            <p className="text-xs text-slate-400">Error % over time alongside latest AVG/P50/P95/P99</p>
          </div>
          <span className="text-[11px] font-mono text-amber-300">RELIABILITY</span>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 h-52">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={snapshots}>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
              <XAxis dataKey="elapsed_sec" tickFormatter={(v) => `${v}s`} stroke="#64748b" fontSize={10} />
              <YAxis stroke="#64748b" fontSize={10} unit="%" />
              <Tooltip contentStyle={tooltipStyle} />
              <Area
                type="monotone"
                dataKey="error_rate"
                name="Error %"
                stroke="#EF4444"
                fill="rgba(239, 68, 68, 0.22)"
                strokeWidth={2}
              />
            </AreaChart>
          </ResponsiveContainer>

          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={percentileBars}>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
              <XAxis dataKey="metric" stroke="#64748b" fontSize={10} />
              <YAxis stroke="#64748b" fontSize={10} />
              <Tooltip contentStyle={tooltipStyle} />
              <Bar dataKey="ms" name="Latency (ms)" fill="#8B5CF6" radius={[6, 6, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
};
