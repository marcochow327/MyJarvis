import { useEffect, useState } from 'react';
import type { AgentItem, TelemetryMetrics } from './types';

interface SidebarTelemetryHUDProps {
  metrics: TelemetryMetrics | null;
  agents: AgentItem[];
  performanceMode?: boolean;
  onOpenAgentsWorkspace?: () => void;
}

function RadialArcGauge({
  pct,
  label,
  sub,
  forceColor,
}: {
  pct: number;
  label: string;
  sub?: string;
  forceColor?: string;
}) {
  const clamped = Math.max(0, Math.min(100, pct));
  const r = 22;
  const circ = 2 * Math.PI * r;
  const arcLen = circ * 0.75; // 270 deg
  const filled = arcLen * (clamped / 100);
  const stroke = forceColor || (clamped >= 90 ? '#f43f5e' : clamped >= 80 ? '#f59e0b' : '#22d3ee');

  return (
    <div className="flex flex-col items-center rounded border border-cyan-500/15 bg-slate-950/65 px-1.5 py-1.5">
      <svg width="56" height="52" viewBox="0 0 56 56" className="shrink-0">
        <circle
          cx="28"
          cy="28"
          r={r + 4}
          fill="none"
          stroke="rgba(34,211,238,0.16)"
          strokeWidth="1"
          strokeDasharray="2 4"
        />
        <circle
          cx="28"
          cy="28"
          r={r}
          fill="none"
          stroke="rgba(30,41,59,0.9)"
          strokeWidth="4"
          strokeDasharray={`${arcLen} ${circ}`}
          strokeLinecap="round"
          transform="rotate(135 28 28)"
        />
        <circle
          cx="28"
          cy="28"
          r={r}
          fill="none"
          stroke={stroke}
          strokeWidth="4"
          strokeDasharray={`${filled} ${circ}`}
          strokeLinecap="round"
          transform="rotate(135 28 28)"
        />
        <text
          x="28"
          y="29"
          textAnchor="middle"
          fill="#e2e8f0"
          fontSize="11"
          fontWeight="700"
          className="jarvis-font-mono"
        >
          {Math.round(clamped)}%
        </text>
        <text x="28" y="42" textAnchor="middle" fill="#67e8f9" fontSize="8" fontWeight="600">
          {label}
        </text>
      </svg>
      {sub && <div className="jarvis-font-mono -mt-1 truncate text-[9px] text-slate-400">{sub}</div>}
    </div>
  );
}

export function SidebarTelemetryHUD({
  metrics,
  agents,
  performanceMode = false,
  onOpenAgentsWorkspace,
}: SidebarTelemetryHUDProps) {
  const [history, setHistory] = useState<{ cpu: number; gpu: number }[]>([]);

  const cpu = metrics?.cpu ?? 0;
  const ram = metrics?.ram ?? 0;
  const gpu = metrics?.gpu ?? 0;
  const vramUsed = metrics?.vram_used_mib ?? 0;
  const vramTotal = metrics?.vram_total_mib ?? 12288;
  const vramPct = vramTotal > 0 ? (vramUsed / vramTotal) * 100 : 0;

  useEffect(() => {
    if (!metrics) return;
    setHistory((prev) => [...prev, { cpu: metrics.cpu ?? 0, gpu: metrics.gpu ?? 0 }].slice(-20));
  }, [metrics]);

  const vramCrit = vramPct >= 90;
  const vramWarn = vramPct >= 85;
  const statusTag = vramCrit ? 'CRIT' : vramWarn ? 'HIGH' : 'NOMINAL';
  const statusCls = vramCrit
    ? 'border-rose-500/50 bg-rose-500/15 text-rose-300'
    : vramWarn
      ? 'border-amber-500/50 bg-amber-500/15 text-amber-300'
      : 'border-cyan-500/35 bg-cyan-500/10 text-cyan-300';

  const segTotal = 16;
  const segLit = Math.round((Math.min(100, vramPct) / 100) * segTotal);

  const w = 200;
  const h = 34;
  const toPoints = (vals: number[]) =>
    vals
      .map((v, i) => {
        const x = vals.length <= 1 ? w : (i / (vals.length - 1)) * w;
        const y = h - 3 - (Math.max(0, Math.min(100, v)) / 100) * (h - 6);
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(' ');

  const workingCount = agents.filter((a) => a.status === 'working').length;

  return (
    <div className="jarvis-chamfer jarvis-corner-ticks flex h-full flex-col justify-between gap-2 p-2.5">
      <div className="flex items-center justify-between border-b border-cyan-500/20 pb-1.5">
        <div className="flex items-center gap-1.5">
          <span className={`h-1.5 w-1.5 rounded-full ${performanceMode ? 'bg-amber-400' : 'animate-pulse bg-cyan-400'}`} />
          <span className="jarvis-font-mono text-[10px] font-bold tracking-widest text-cyan-300">
            TELEMETRY // HUD
          </span>
        </div>
        <span className={`jarvis-font-mono rounded border px-1.5 py-0.5 text-[9px] font-semibold ${statusCls}`}>
          {statusTag}
        </span>
      </div>

      {/* 2x2 未來感圓弧儀表矩陣 */}
      <div className="grid grid-cols-2 gap-1.5">
        <RadialArcGauge pct={cpu} label="CPU" />
        <RadialArcGauge pct={ram} label="RAM" sub={metrics?.ramText} />
        <RadialArcGauge pct={gpu} label="GPU" />
        <RadialArcGauge
          pct={vramPct}
          label="VRAM"
          forceColor={vramCrit ? '#f43f5e' : vramWarn ? '#f59e0b' : '#22d3ee'}
        />
      </div>

      {/* 16 格全息 VRAM 矩陣條 */}
      <div className="rounded border border-cyan-500/15 bg-slate-950/65 px-2 py-1.5">
        <div className="mb-1 flex items-center justify-between text-[9px]">
          <span className="jarvis-font-mono text-slate-400">VRAM ALLOC</span>
          <span className={`jarvis-font-mono font-semibold ${vramCrit ? 'text-rose-400' : vramWarn ? 'text-amber-300' : 'text-cyan-200'}`}>
            {vramUsed}/{vramTotal} MiB
          </span>
        </div>
        <div className="flex h-2 gap-0.5">
          {Array.from({ length: segTotal }).map((_, i) => {
            const on = i < segLit;
            const segColor = !on
              ? 'bg-slate-800/80'
              : i >= 14
                ? 'bg-rose-500'
                : i >= 12
                  ? 'bg-amber-400'
                  : 'bg-cyan-400';
            return <span key={i} className={`flex-1 rounded-[1px] ${segColor}`} />;
          })}
        </div>
      </div>

      {/* CPU / GPU 雙線即時波形 */}
      <div className="rounded border border-cyan-500/15 bg-slate-950/65 px-2 py-1.5">
        <div className="mb-1 flex items-center justify-between text-[9px] text-slate-400">
          <span className="jarvis-font-mono">LOAD TRACE</span>
          <span className="jarvis-font-mono flex items-center gap-2">
            <span className="text-cyan-300">● CPU</span>
            <span className="text-emerald-300">● GPU</span>
          </span>
        </div>
        <svg viewBox={`0 0 ${w} ${h}`} className="h-8 w-full">
          <line x1="0" y1={h / 2} x2={w} y2={h / 2} stroke="rgba(34,211,238,0.1)" strokeDasharray="3 3" />
          {history.length > 1 && (
            <>
              <polyline fill="none" stroke="#22d3ee" strokeWidth="1.5" points={toPoints(history.map((d) => d.cpu))} />
              <polyline fill="none" stroke="#34d399" strokeWidth="1.5" points={toPoints(history.map((d) => d.gpu))} />
            </>
          )}
        </svg>
      </div>

      {/* Agent 狀態列 */}
      <button
        type="button"
        onClick={onOpenAgentsWorkspace}
        className="flex items-center justify-between rounded border border-cyan-500/20 bg-slate-950/75 px-2 py-1.5 text-[10px] hover:border-cyan-400/50"
        title="點擊切換至 Agent 與系統監控"
      >
        <span className="jarvis-font-mono text-cyan-300">AGENT MATRIX</span>
        <div className="flex items-center gap-1.5">
          <div className="flex items-center gap-1">
            {agents.slice(0, 6).map((a) => (
              <span
                key={a.id}
                className={`h-1.5 w-1.5 rounded-full ${
                  a.status === 'working'
                    ? 'bg-emerald-400'
                    : a.status === 'waiting'
                      ? 'bg-amber-400'
                      : 'bg-cyan-500/50'
                }`}
              />
            ))}
          </div>
          <span className="jarvis-font-mono text-slate-200">{workingCount}/{agents.length}</span>
        </div>
      </button>
    </div>
  );
}
