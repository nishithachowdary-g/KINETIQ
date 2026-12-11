export type HttpMethod = "GET" | "POST" | "PUT" | "DELETE";
export type TestProfile = "constant" | "gradual" | "stress" | "spike";

export interface User {
  id: number;
  email: string;
  full_name: string;
  created_at: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface MetricSnapshot {
  elapsed_sec: number;
  active_vus: number;
  rps: number;
  avg_latency_ms: number;
  p50_ms: number;
  p95_ms: number;
  p99_ms: number;
  error_rate: number;
  request_count: number;
  error_count: number;
}

export interface AnomalyEvent {
  id: number;
  elapsed_sec: number;
  metric_name: string;
  severity: "low" | "medium" | "high" | "critical";
  score: number;
  observed_value: number;
  baseline_value: number;
  description: string;
}

export interface DiagnosticFinding {
  title: string;
  classification?: "confirmed_symptom" | "statistical_anomaly";
  severity: "low" | "medium" | "high" | "critical";
  observed_behaviour?: string;
  evidence: string;
  possible_explanation?: string;
  recommendation: string;
}

export interface ScoreBreakdown {
  base_score: number;
  error_penalty: number;
  tail_latency_penalty: number;
  degradation_penalty: number;
  anomaly_penalty: number;
  final_score: number;
}

export interface DiagnosticReport {
  health_score: number;
  grade: string;
  tail_amplification_ratio: number;
  anomaly_count: number;
  score_breakdown?: ScoreBreakdown;
  summary: string;
  findings: DiagnosticFinding[];
}

export interface TestRunSummary {
  id: number;
  name: string;
  target_url: string;
  method: HttpMethod;
  test_type: TestProfile;
  virtual_users: number;
  duration_seconds: number;
  status: string;
  total_requests: number;
  failed_requests: number;
  avg_rps: number;
  peak_rps: number;
  avg_latency_ms: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  p99_latency_ms: number;
  error_rate: number;
  created_at: string;
  completed_at?: string | null;
}

export interface TestRunDetail extends TestRunSummary {
  headers_redacted: Record<string, string>;
  min_latency_ms: number;
  max_latency_ms: number;
  status_distribution: Record<string, number>;
  diagnostic_report?: DiagnosticReport | null;
  error_message?: string | null;
  started_at?: string | null;
  snapshots: MetricSnapshot[];
  anomalies: AnomalyEvent[];
}

export interface TelemetryTopology {
  edge_latency_ms: number;
  api_latency_ms: number;
  upstream_latency_ms: number;
  throughput_rps: number;
  health: "healthy" | "degraded" | "critical";
}

export interface LiveTelemetryState {
  isRunning: boolean;
  status: string;
  rps: number;
  activeVus: number;
  p50Ms: number;
  p95Ms: number;
  p99Ms: number;
  avgLatencyMs: number;
  errorRate: number;
  totalRequests: number;
  failedRequests: number;
  topology: TelemetryTopology;
}

export interface ComparisonRun {
  id: number;
  name: string;
  test_type: TestProfile;
  virtual_users: number;
  avg_rps: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  p99_latency_ms: number;
  error_rate: number;
  health_score?: number | null;
  delta_vs_baseline: {
    avg_rps_pct: number | null;
    avg_rps_diff: number;
    p50_latency_pct: number | null;
    p50_latency_diff: number;
    p95_latency_pct: number | null;
    p95_latency_diff: number;
    p99_latency_pct: number | null;
    p99_latency_diff: number;
    error_rate_pp_diff: number;
    error_rate_rel_pct: number | null;
    error_rate_diff: number;
  };
}

export interface ComparisonSummary {
  improvements: string[];
  regressions: string[];
  reliability_changes: string[];
  tail_latency_changes: string[];
  methodology_note: string;
}

export interface ComparisonResponse {
  baseline_id: number;
  runs: ComparisonRun[];
  summary?: ComparisonSummary;
}

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  environment: string;
  database: string;
  active_tests: number;
  guardrails: {
    allow_private_targets: boolean;
    max_virtual_users: number;
    max_duration_seconds: number;
    max_concurrent_tests: number;
  };
  timestamp: string;
}
