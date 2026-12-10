# KINETIQ — AI-Powered API Performance & Intelligence Platform

KINETIQ is a developer platform for executing configurable API load, stress, and spike tests, streaming real-time telemetry over WebSockets into an interactive 3D infrastructure topology, detecting statistical anomalies, and generating deterministic diagnostic reports.

## Key Capabilities

- **Configurable Traffic Engine**: Supports `GET`, `POST`, `PUT`, and `DELETE` requests with custom headers and JSON payloads across four execution profiles: **Constant Load**, **Gradual Ramp-Up**, **Stress Step**, and **Spike Burst**.
- **Real-Time 3D Infrastructure Topology**: Built with Three.js and React Three Fiber. Request particles, node glow, link throughput, and node health indicators are driven directly by live backend WebSocket metrics (RPS, P50/P95/P99 latency, error rate, and active virtual users).
- **Statistical & ML Anomaly Detection**: Uses `NumPy`, `Pandas`, and `Scikit-learn` (`IsolationForest` + rolling Z-score analysis) to detect latency spikes, throughput drops, and error bursts without relying on paid external LLM APIs.
- **Intelligent Diagnostic Engine**: Deterministic root-cause analyzer that evaluates tail latency amplification (`P99 / P50`), saturation curves, HTTP 4xx/5xx ratios, and anomaly windows to produce actionable remediation steps.
- **Safety-First Guardrails**: Strict URL validation blocking `localhost`, IPv6 loopback/IPv4-mapped loopback (`::1`, `::ffff:127.0.0.1`), private RFC 1918 networks, link-local, and cloud metadata IPs on both initial request and HTTP redirects by default (`ALLOW_PRIVATE_TARGETS=false`), bounded virtual users/duration, credential header redaction, and instant cooperative test cancellation.
- **Historical Runs, Comparison & Reports**: Persistent test history, multi-run delta comparison, and downloadable reports in JSON, Markdown, and CSV formats.
- **Verified End-to-End**: Backed by Pytest unit + integration tests, Vitest component tests, and Playwright browser E2E tests against an isolated local mock target API.

## Quick Start

See [DEVELOPMENT.md](DEVELOPMENT.md) for local setup, environment variables, and test execution instructions, and [ARCHITECTURE.md](ARCHITECTURE.md) for system design details.
