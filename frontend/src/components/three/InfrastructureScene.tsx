import React, { useEffect, useMemo, useRef, useState } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Html, OrbitControls, Line } from "@react-three/drei";
import * as THREE from "three";
import type { LiveTelemetryState } from "../../types/kinetiq";

export type NodeId = "generator" | "gateway" | "api" | "upstream";

interface NodeSpec {
  id: NodeId;
  label: string;
  role: string;
  position: [number, number, number];
  accent: string;
}

const NODES: NodeSpec[] = [
  {
    id: "generator",
    label: "Traffic Swarm",
    role: "Virtual User Cluster",
    position: [-4.2, 0.2, 0.2],
    accent: "#8B5CF6",
  },
  {
    id: "gateway",
    label: "Edge Gateway",
    role: "TLS & Rate Limiter",
    position: [-1.4, 0.65, -0.5],
    accent: "#06B6D4",
  },
  {
    id: "api",
    label: "Target API",
    role: "Primary Endpoint",
    position: [1.5, 0.35, 0.55],
    accent: "#22D3EE",
  },
  {
    id: "upstream",
    label: "Data & Upstream",
    role: "Downstream Services",
    position: [4.2, 0.15, -0.2],
    accent: "#A78BFA",
  },
];

const DEFAULT_CAMERA_POS = new THREE.Vector3(0, 3.1, 8.2);

function getNodeStateColor(id: NodeId, telemetry: LiveTelemetryState): string {
  const hasTraffic = telemetry.isRunning || telemetry.totalRequests > 0;
  if (!hasTraffic) return "#475569";

  if (id === "generator") {
    return telemetry.activeVus > 0 ? "#8B5CF6" : "#64748B";
  }
  if (id === "gateway") {
    if (telemetry.errorRate > 15) return "#EF4444";
    if (telemetry.topology.edge_latency_ms > 100 || telemetry.errorRate > 3) return "#F59E0B";
    return "#06B6D4";
  }
  if (id === "api") {
    if (telemetry.errorRate > 15 || telemetry.topology.health === "critical") return "#EF4444";
    if (telemetry.p95Ms > 500 || telemetry.errorRate > 3 || telemetry.topology.health === "degraded") {
      return "#F59E0B";
    }
    return "#22D3EE";
  }
  // upstream
  if (telemetry.topology.upstream_latency_ms > 120) return "#F59E0B";
  return "#A78BFA";
}

function getNodeInlineStat(id: NodeId, telemetry: LiveTelemetryState): string {
  const hasTraffic = telemetry.isRunning || telemetry.totalRequests > 0;
  if (!hasTraffic) return "STANDBY";

  switch (id) {
    case "generator":
      return `${telemetry.activeVus} VUs • ${telemetry.rps.toFixed(0)} rps`;
    case "gateway":
      return `${telemetry.topology.edge_latency_ms.toFixed(1)}ms edge`;
    case "api":
      return `P95 ${telemetry.p95Ms.toFixed(0)}ms • ${telemetry.errorRate.toFixed(1)}% err`;
    case "upstream":
      return `${telemetry.topology.upstream_latency_ms.toFixed(1)}ms up`;
  }
}

interface ServerNodeProps {
  spec: NodeSpec;
  selected: boolean;
  onSelect: (id: NodeId) => void;
  telemetry: LiveTelemetryState;
}

const ServerNode: React.FC<ServerNodeProps> = ({ spec, selected, onSelect, telemetry }) => {
  const coreRef = useRef<THREE.Mesh>(null);
  const shieldRef = useRef<THREE.Mesh>(null);
  const ringRef = useRef<THREE.Mesh>(null);
  const nodeColor = getNodeStateColor(spec.id, telemetry);
  const inlineStat = getNodeInlineStat(spec.id, telemetry);

  useFrame((state, delta) => {
    const t = state.clock.elapsedTime;
    const activitySpeed = telemetry.isRunning ? Math.min(5, 0.8 + telemetry.rps * 0.035) : 0.4;

    if (coreRef.current) {
      coreRef.current.rotation.y += delta * (telemetry.isRunning ? 0.55 : 0.14);
      coreRef.current.position.y = spec.position[1] + Math.sin(t * activitySpeed + spec.position[0]) * 0.055;
    }
    if (shieldRef.current) {
      shieldRef.current.rotation.y -= delta * (telemetry.isRunning ? 0.3 : 0.08);
      shieldRef.current.position.y = spec.position[1] + Math.sin(t * activitySpeed + spec.position[0]) * 0.055;
    }
    if (ringRef.current) {
      ringRef.current.rotation.z -= delta * (telemetry.isRunning ? 0.95 : 0.18);
      const scale = selected ? 1.24 : 1.0 + (telemetry.isRunning ? Math.sin(t * 3.5) * 0.035 : 0);
      ringRef.current.scale.setScalar(scale);
    }
  });

  return (
    <group position={[spec.position[0], 0, spec.position[2]]}>
      {/* Base Pedestal */}
      <mesh position={[0, -0.55, 0]}>
        <cylinderGeometry args={[0.68, 0.82, 0.12, 24]} />
        <meshStandardMaterial color="#111624" metalness={0.75} roughness={0.3} />
      </mesh>

      {/* Orbital Ring */}
      <mesh ref={ringRef} position={[0, -0.46, 0]} rotation={[Math.PI / 2, 0, 0]}>
        <torusGeometry args={[0.88, 0.025, 10, 48]} />
        <meshBasicMaterial color={selected ? "#FFFFFF" : nodeColor} transparent opacity={selected ? 0.95 : 0.6} />
      </mesh>

      {/* Inner Server Core */}
      <mesh
        ref={coreRef}
        position={[0, spec.position[1], 0]}
        onClick={(e) => {
          e.stopPropagation();
          onSelect(spec.id);
        }}
        onPointerOver={() => {
          document.body.style.cursor = "pointer";
        }}
        onPointerOut={() => {
          document.body.style.cursor = "auto";
        }}
      >
        <octahedronGeometry args={[0.46, 0]} />
        <meshStandardMaterial
          color="#0F172A"
          emissive={nodeColor}
          emissiveIntensity={selected ? 1.15 : telemetry.isRunning ? 0.85 : 0.35}
          metalness={0.85}
          roughness={0.2}
        />
      </mesh>

      {/* Outer Wireframe Shield */}
      <mesh ref={shieldRef} position={[0, spec.position[1], 0]}>
        <octahedronGeometry args={[0.64, 0]} />
        <meshBasicMaterial
          color={nodeColor}
          wireframe
          transparent
          opacity={selected ? 0.55 : telemetry.isRunning ? 0.28 : 0.12}
        />
      </mesh>

      {/* Status Beacon */}
      <mesh position={[0, spec.position[1] + 0.72, 0]}>
        <sphereGeometry args={[0.075, 12, 12]} />
        <meshBasicMaterial color={nodeColor} />
      </mesh>

      {/* Node Label + Live Metric Badge */}
      <Html position={[0, spec.position[1] + 1.08, 0]} center distanceFactor={10} style={{ pointerEvents: "none" }}>
        <div
          className={`px-2.5 py-1 rounded-md text-center whitespace-nowrap border backdrop-blur-md transition-colors ${
            selected
              ? "bg-violet-950/90 border-violet-400 text-white shadow-glow-violet"
              : "bg-charcoal-950/85 border-white/10 text-slate-200"
          }`}
        >
          <div className="text-[11px] font-display font-semibold leading-tight">{spec.label}</div>
          <div className="text-[9px] font-mono text-cyan-300/90 leading-tight mt-0.5">{inlineStat}</div>
        </div>
      </Html>
    </group>
  );
};

interface ParticleStreamProps {
  telemetry: LiveTelemetryState;
}

const ParticleStream: React.FC<ParticleStreamProps> = ({ telemetry }) => {
  const curves = useMemo(() => {
    const pairs: [NodeSpec, NodeSpec][] = [
      [NODES[0], NODES[1]],
      [NODES[1], NODES[2]],
      [NODES[2], NODES[3]],
    ];
    return pairs.map(([a, b]) => {
      const start = new THREE.Vector3(...a.position);
      const end = new THREE.Vector3(...b.position);
      const mid = start.clone().lerp(end, 0.5);
      mid.y += 0.65;
      return new THREE.QuadraticBezierCurve3(start, mid, end);
    });
  }, []);

  const healthyPoolSize = 48;
  const errorPoolSize = 24;
  const healthyRef = useRef<THREE.InstancedMesh>(null);
  const errorRef = useRef<THREE.InstancedMesh>(null);

  const healthyOffsets = useMemo(
    () =>
      Array.from({ length: healthyPoolSize }, (_, i) => ({
        curveIdx: i % 3,
        phase: i / healthyPoolSize,
      })),
    []
  );
  const errorOffsets = useMemo(
    () =>
      Array.from({ length: errorPoolSize }, (_, i) => ({
        curveIdx: i % 3,
        phase: (i / errorPoolSize + 0.13) % 1,
      })),
    []
  );
  const dummy = useMemo(() => new THREE.Object3D(), []);

  useFrame((state) => {
    const t = state.clock.elapsedTime;
    const totalRatio = telemetry.isRunning ? Math.min(1, Math.max(0.15, telemetry.rps / 60)) : 0;
    const errorFraction = Math.min(1, Math.max(0, telemetry.errorRate / 100));
    const healthyVisible = Math.floor(healthyPoolSize * totalRatio * (1 - errorFraction * 0.7));
    const errorVisible = telemetry.isRunning && telemetry.errorRate > 0
      ? Math.max(1, Math.floor(errorPoolSize * totalRatio * Math.max(0.15, errorFraction)))
      : 0;

    const speed = telemetry.isRunning ? Math.min(2.6, 0.35 + telemetry.rps * 0.02) : 0.2;

    if (healthyRef.current) {
      for (let i = 0; i < healthyPoolSize; i++) {
        if (i >= healthyVisible) {
          dummy.scale.setScalar(0);
          dummy.updateMatrix();
          healthyRef.current.setMatrixAt(i, dummy.matrix);
          continue;
        }
        const { curveIdx, phase } = healthyOffsets[i];
        const pos = curves[curveIdx].getPoint((phase + t * speed) % 1);
        dummy.position.copy(pos);
        dummy.scale.setScalar(0.062);
        dummy.updateMatrix();
        healthyRef.current.setMatrixAt(i, dummy.matrix);
      }
      healthyRef.current.instanceMatrix.needsUpdate = true;
    }

    if (errorRef.current) {
      for (let i = 0; i < errorPoolSize; i++) {
        if (i >= errorVisible) {
          dummy.scale.setScalar(0);
          dummy.updateMatrix();
          errorRef.current.setMatrixAt(i, dummy.matrix);
          continue;
        }
        const { curveIdx, phase } = errorOffsets[i];
        const pos = curves[curveIdx].getPoint((phase + t * speed * 0.9) % 1);
        dummy.position.copy(pos);
        dummy.scale.setScalar(0.075);
        dummy.updateMatrix();
        errorRef.current.setMatrixAt(i, dummy.matrix);
      }
      errorRef.current.instanceMatrix.needsUpdate = true;
    }
  });

  const linkColor = getNodeStateColor("api", telemetry);

  return (
    <group>
      {curves.map((curve, idx) => {
        const pts = curve.getPoints(28).map((p) => [p.x, p.y, p.z] as [number, number, number]);
        return (
          <Line
            key={idx}
            points={pts}
            color={telemetry.isRunning ? linkColor : "#334155"}
            lineWidth={telemetry.isRunning ? 2 : 1}
            transparent
            opacity={telemetry.isRunning ? 0.72 : 0.35}
          />
        );
      })}

      <instancedMesh ref={healthyRef} args={[undefined, undefined, healthyPoolSize]}>
        <sphereGeometry args={[1, 8, 8]} />
        <meshBasicMaterial color="#06B6D4" />
      </instancedMesh>

      <instancedMesh ref={errorRef} args={[undefined, undefined, errorPoolSize]}>
        <sphereGeometry args={[1, 8, 8]} />
        <meshBasicMaterial color="#EF4444" />
      </instancedMesh>
    </group>
  );
};

interface CameraRigProps {
  selectedNode: NodeId | null;
}

const CameraRig: React.FC<CameraRigProps> = ({ selectedNode }) => {
  const { camera } = useThree();
  const targetVec = useMemo(() => new THREE.Vector3(), []);
  const resettingRef = useRef(false);

  useEffect(() => {
    if (selectedNode === null) {
      resettingRef.current = true;
    } else {
      resettingRef.current = false;
    }
  }, [selectedNode]);

  useFrame((_, delta) => {
    if (selectedNode) {
      const node = NODES.find((n) => n.id === selectedNode);
      if (!node) return;
      targetVec.set(node.position[0] * 0.55, 2.75, 7.0);
      camera.position.lerp(targetVec, Math.min(1, delta * 2.8));
    } else if (resettingRef.current) {
      camera.position.lerp(DEFAULT_CAMERA_POS, Math.min(1, delta * 3.0));
      if (camera.position.distanceTo(DEFAULT_CAMERA_POS) < 0.05) {
        resettingRef.current = false;
      }
    }
  });

  return null;
};

interface InfrastructureSceneProps {
  telemetry: LiveTelemetryState;
  selectedNode: NodeId | null;
  onSelectNode: (id: NodeId | null) => void;
}

export const InfrastructureScene: React.FC<InfrastructureSceneProps> = ({
  telemetry,
  selectedNode,
  onSelectNode,
}) => {
  const [webglError, setWebglError] = useState(false);

  const selectedSpec = NODES.find((n) => n.id === selectedNode) || null;

  const getNodeMetricSummary = (id: NodeId) => {
    switch (id) {
      case "generator":
        return [
          { label: "Active VUs", value: `${telemetry.activeVus}` },
          { label: "Output RPS", value: `${telemetry.rps.toFixed(1)}/s` },
        ];
      case "gateway":
        return [
          { label: "Edge Overhead", value: `${telemetry.topology.edge_latency_ms.toFixed(1)} ms` },
          { label: "Health", value: telemetry.topology.health.toUpperCase() },
        ];
      case "api":
        return [
          { label: "P95 Latency", value: `${telemetry.p95Ms.toFixed(1)} ms` },
          { label: "Error Rate", value: `${telemetry.errorRate.toFixed(2)}%` },
        ];
      case "upstream":
        return [
          { label: "Upstream Est.", value: `${telemetry.topology.upstream_latency_ms.toFixed(1)} ms` },
          { label: "Total Reqs", value: `${telemetry.totalRequests}` },
        ];
    }
  };

  return (
    <div className="relative w-full h-[360px] lg:h-[420px] rounded-2xl overflow-hidden glass-panel">
      {/* Top Overlay Header */}
      <div className="absolute top-3 left-4 right-4 z-10 flex flex-wrap items-center justify-between gap-2 pointer-events-none">
        <div className="flex items-center gap-2.5">
          <span
            className={`h-2.5 w-2.5 rounded-full ${
              telemetry.isRunning
                ? "bg-cyan-400 animate-pulse shadow-[0_0_10px_#22d3ee]"
                : "bg-slate-500"
            }`}
          />
          <span className="text-xs font-mono uppercase tracking-wider text-slate-300">
            3D Infrastructure Telemetry {telemetry.isRunning ? "• LIVE STREAM" : "• STANDBY"}
          </span>
        </div>

        <div className="flex items-center gap-3 pointer-events-auto">
          <div className="hidden sm:flex items-center gap-2.5 text-[10px] font-mono text-slate-400 bg-charcoal-950/75 px-2.5 py-1 rounded-md border border-white/10">
            <span className="flex items-center gap-1">
              <span className="h-2 w-2 rounded-full bg-cyan-400" /> OK
            </span>
            <span className="flex items-center gap-1">
              <span className="h-2 w-2 rounded-full bg-amber-400" /> Latency
            </span>
            <span className="flex items-center gap-1">
              <span className="h-2 w-2 rounded-full bg-red-500" /> Errors
            </span>
          </div>

          {selectedNode && (
            <button
              type="button"
              onClick={() => onSelectNode(null)}
              className="px-2.5 py-1 rounded-md text-[11px] font-mono bg-charcoal-900/90 border border-white/10 text-slate-300 hover:text-white hover:border-violet-400/50 transition"
            >
              Reset Focus
            </button>
          )}
        </div>
      </div>

      {/* Quick Node Selector Pills */}
      <div className="absolute bottom-3 right-4 z-10 hidden md:flex items-center gap-1.5">
        {NODES.map((n) => (
          <button
            key={n.id}
            type="button"
            onClick={() => onSelectNode(selectedNode === n.id ? null : n.id)}
            className={`px-2 py-1 rounded-md text-[10px] font-mono border transition ${
              selectedNode === n.id
                ? "bg-violet-600/30 border-violet-400 text-white"
                : "bg-charcoal-950/80 border-white/10 text-slate-400 hover:text-slate-200"
            }`}
          >
            {n.label}
          </button>
        ))}
      </div>

      {/* Selected Node Inspector HUD */}
      {selectedSpec && (
        <div className="absolute bottom-3 left-4 z-10 glass-panel rounded-xl px-4 py-3 border border-violet-500/30 min-w-[230px]">
          <div className="flex items-center justify-between gap-4 mb-2">
            <div>
              <p className="text-xs font-display font-semibold text-white">{selectedSpec.label}</p>
              <p className="text-[11px] text-slate-400">{selectedSpec.role}</p>
            </div>
            <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-violet-500/20 text-violet-300 border border-violet-500/30">
              NODE
            </span>
          </div>
          <div className="grid grid-cols-2 gap-3 pt-2 border-t border-white/10">
            {getNodeMetricSummary(selectedSpec.id).map((m) => (
              <div key={m.label}>
                <p className="text-[10px] uppercase tracking-wider text-slate-400">{m.label}</p>
                <p className="text-sm font-mono font-semibold text-cyan-300">{m.value}</p>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Canvas or graceful fallback */}
      {webglError ? (
        <div className="w-full h-full flex flex-col items-center justify-center text-slate-400 text-sm font-mono">
          <p>WebGL context unavailable in this browser environment.</p>
          <p className="text-xs text-slate-500 mt-1">
            Live RPS: {telemetry.rps.toFixed(1)} • P95: {telemetry.p95Ms.toFixed(1)}ms
          </p>
        </div>
      ) : (
        <Canvas
          dpr={[1, 1.5]}
          camera={{ position: [0, 3.1, 8.2], fov: 44 }}
          onCreated={({ gl }) => {
            gl.domElement.addEventListener("webglcontextlost", () => setWebglError(true));
          }}
          onPointerMissed={() => onSelectNode(null)}
        >
          <color attach="background" args={["#06070B"]} />
          <fog attach="fog" args={["#06070B", 9, 20]} />
          <ambientLight intensity={0.45} />
          <pointLight position={[-4, 5, 4]} intensity={1.4} color="#8B5CF6" />
          <pointLight position={[4, 4, -3]} intensity={1.2} color="#06B6D4" />

          {/* Subtle Cyber Grid Floor */}
          <gridHelper args={[18, 24, "#1e293b", "#0f172a"]} position={[0, -0.62, 0]} />

          {NODES.map((node) => (
            <ServerNode
              key={node.id}
              spec={node}
              selected={selectedNode === node.id}
              onSelect={(id) => onSelectNode(id)}
              telemetry={telemetry}
            />
          ))}

          <ParticleStream telemetry={telemetry} />
          <CameraRig selectedNode={selectedNode} />
          <OrbitControls
            enablePan={false}
            minDistance={4.5}
            maxDistance={13}
            maxPolarAngle={Math.PI / 2.15}
          />
        </Canvas>
      )}
    </div>
  );
};
