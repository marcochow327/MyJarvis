import type { AgentItem, TelemetryMetrics } from './types';

interface SidebarTelemetryHUDProps {
  metrics: TelemetryMetrics | null;
  agents: AgentItem[];
  performanceMode?: boolean;
  onOpenAgentsWorkspace?: () => void;
}

function MetricBar({ label, value, detail }: {
  label: string;
  value: number | null;
  detail?: string;
}) {
  const pct = value === null || !Number.isFinite(value)
    ? null : Math.max(0, Math.min(100, value));
  const segments = 16;
  const lit = pct === null ? 0 : Math.round(pct / 100 * segments);
  return (
    <div className="jarvis-meter rounded border border-cyan-500/15 bg-slate-950/65 px-2 py-1.5">
      <div className="mb-1 flex items-center justify-between gap-2 text-[10px]">
        <span className="jarvis-font-mono text-slate-400">{label}</span>
        <span className="jarvis-font-mono text-right font-semibold text-cyan-200">
          {detail && <span className="jarvis-meter-detail mr-1 text-slate-400">{detail}</span>}
          {pct === null ? '—' : `${Math.round(pct)}%`}
        </span>
      </div>
      <div className="flex h-2 gap-0.5" role="meter" aria-label={label}
        aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct ?? undefined}
        aria-valuetext={pct === null ? '無資料' : `${Math.round(pct)}%`}>
        {Array.from({ length: segments }, (_, i) => (
          <span key={i} className={`flex-1 rounded-[1px] ${
            i >= lit ? 'bg-slate-800/80' : i >= 14 ? 'bg-rose-500' : i >= 12 ? 'bg-amber-400' : 'bg-cyan-400'
          }`} />
        ))}
      </div>
    </div>
  );
}

export function SidebarTelemetryHUD({
  metrics,
  agents,
  performanceMode = false,
  onOpenAgentsWorkspace,
}: SidebarTelemetryHUDProps) {
  const gpuAvailable = !!metrics && metrics.gpu_name !== '未偵測';
  const vramTotal = metrics?.vram_total_mib ?? 0;
  const vramUsed = metrics?.vram_used_mib ?? 0;
  const vramPct = vramTotal > 0 ? (vramUsed / vramTotal) * 100 : null;
  const vramCrit = vramPct !== null && vramPct >= 90;
  const vramWarn = vramPct !== null && vramPct >= 85;
  const statusTag = vramPct === null ? 'N/A' : vramCrit ? 'CRIT' : vramWarn ? 'HIGH' : 'NOMINAL';
  const statusCls = vramCrit
    ? 'border-rose-500/50 bg-rose-500/15 text-rose-300'
    : vramWarn
      ? 'border-amber-500/50 bg-amber-500/15 text-amber-300'
      : 'border-cyan-500/35 bg-cyan-500/10 text-cyan-300';
  const workingCount = agents.filter((a) => a.status === 'working').length;

  return (
    <div className="jarvis-telemetry jarvis-chamfer jarvis-corner-ticks flex flex-col gap-2 p-2.5">
      <div className="flex items-center justify-between border-b border-cyan-500/20 pb-1.5">
        <div className="flex items-center gap-1.5">
          <span className={`h-1.5 w-1.5 rounded-full ${performanceMode ? 'bg-amber-400' : 'animate-pulse bg-cyan-400'}`} />
          <span className="jarvis-font-mono text-[10px] font-bold tracking-widest text-cyan-300">TELEMETRY<span className="jarvis-meter-detail"> // HUD</span></span>
        </div>
        <span className={`jarvis-font-mono rounded border px-1.5 py-0.5 text-[9px] font-semibold ${statusCls}`}>
          {statusTag}
        </span>
      </div>
      <div className="space-y-1.5">
        <MetricBar label="CPU" value={metrics?.cpu ?? null} />
        <MetricBar label="RAM" value={metrics?.ram ?? null} detail={metrics?.ramText} />
        <MetricBar label="GPU" value={gpuAvailable ? metrics!.gpu : null} />
        <MetricBar label="VRAM ALLOC" value={vramPct} detail={vramPct === null ? undefined : `${vramUsed}/${vramTotal} MiB`} />
      </div>
      <button
        type="button"
        onClick={onOpenAgentsWorkspace}
        className="flex items-center justify-between rounded border border-cyan-500/20 bg-slate-950/75 px-2 py-1.5 text-[10px] hover:border-cyan-400/50"
        title="點擊切換至 Agent 與系統監控"
      >
        <span className="jarvis-font-mono text-cyan-300">AGENT<span className="jarvis-meter-detail"> MATRIX</span></span>
        <div className="flex items-center gap-1.5">
          <div className="flex items-center gap-1">
            {agents.slice(0, 6).map((a) => (
              <span key={a.id} className={`h-1.5 w-1.5 rounded-full ${
                a.status === 'working' ? 'bg-emerald-400'
                  : a.status === 'waiting' ? 'bg-amber-400' : 'bg-cyan-500/50'
              }`} />
            ))}
          </div>
          <span className="jarvis-font-mono text-slate-200">{workingCount}/{agents.length}</span>
        </div>
      </button>
    </div>
  );
}
