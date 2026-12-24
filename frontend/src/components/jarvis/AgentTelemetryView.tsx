import { useCallback, useEffect, useState } from 'react';
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { jarvisFetch } from './apiClient';
import { assessResourcePressure } from './resourcePolicy';
import type { AgentItem, TelemetryMetrics } from './types';

interface AgentTelemetryViewProps {
  metrics: TelemetryMetrics | null;
  agents: AgentItem[];
  onCycleAgentStatus: (agent: AgentItem) => void;
  performanceMode: boolean;
  onEnablePerformanceMode: () => void;
}

const STATUS_STYLE: Record<string, { label: string; cls: string }> = {
  working: { label: '執行中', cls: 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40' },
  waiting: { label: '等你確認', cls: 'bg-amber-500/20 text-amber-300 border-amber-500/40' },
  done: { label: '已完成', cls: 'bg-cyan-500/20 text-cyan-300 border-cyan-500/40' },
  idle: { label: '待機', cls: 'bg-slate-700/40 text-slate-300 border-slate-600' },
};

export function AgentTelemetryView({
  metrics,
  agents,
  onCycleAgentStatus,
  performanceMode,
  onEnablePerformanceMode,
}: AgentTelemetryViewProps) {
  const [perf, setPerf] = useState<{
    recent: { ts: string; kind: string; duration_ms: number; ttft_ms?: number; model?: string; vram_mib?: number }[];
    stats: { stt_avg_ms: number; llm_avg_ms: number; llm_ttft_avg_ms: number; tts_avg_ms: number; vram_peak_mib: number; count: number };
  } | null>(null);
  const [statusFilter, setStatusFilter] = useState<string>('all');
  const [agentQuery, setAgentQuery] = useState('');
  const [editingAgentId, setEditingAgentId] = useState<string | null>(null);
  const [editingTaskText, setEditingTaskText] = useState('');

  const loadPerf = useCallback(async () => {
    try {
      const r = await jarvisFetch('/api/jarvis/perf');
      if (r.ok) setPerf(await r.json());
    } catch { /* ignore */ }
  }, []);

  useEffect(() => {
    void loadPerf();
    const id = window.setInterval(() => void loadPerf(), 10000);
    return () => window.clearInterval(id);
  }, [loadPerf]);

  const cards = [
    { label: 'CPU 使用率', val: `${metrics?.cpu ?? 0}%`, sub: '本機處理器負載', pct: metrics?.cpu ?? 0, color: 'text-cyan-400 border-cyan-500/40' },
    { label: 'RAM 記憶體', val: `${metrics?.ram ?? 0}%`, sub: metrics?.ramText ?? '--', pct: metrics?.ram ?? 0, color: 'text-fuchsia-400 border-fuchsia-500/40' },
    {
      label: 'GPU / VRAM',
      val: `${metrics?.gpu ?? 0}%`,
      sub: metrics?.gpuText ?? '偵測中...',
      pct: metrics?.vram_total_mib ? Math.round(((metrics.vram_used_mib ?? 0) / metrics.vram_total_mib) * 100) : metrics?.gpu ?? 0,
      color: 'text-emerald-400 border-emerald-500/40',
    },
    { label: 'SSD 磁碟與 I/O', val: `${metrics?.diskActive ?? 0}%`, sub: metrics?.diskActiveText ?? '--', pct: metrics?.diskActive ?? 0, color: 'text-amber-400 border-amber-500/40' },
    { label: '本機網路介面', val: '離線安全', sub: metrics?.networkText ?? '--', pct: 100, color: 'text-sky-400 border-sky-500/40' },
  ];
  const resourcePressure = assessResourcePressure(metrics);
  const filteredAgents = agents.filter((ag) => {
    if (statusFilter !== 'all' && ag.status !== statusFilter) return false;
    const q = agentQuery.trim().toLowerCase();
    if (!q) return true;
    return ag.name.toLowerCase().includes(q) || ag.task.toLowerCase().includes(q);
  });

  const updateAgent = async (agentId: string, body: Record<string, unknown>) => {
    try {
      await jarvisFetch(`/api/jarvis/agents/${encodeURIComponent(agentId)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
    } catch { /* ignore */ }
  };

  return (
    <div className="flex h-full flex-col gap-4 overflow-y-auto rounded-xl border border-cyan-500/25 bg-slate-950/80 p-4">
      <div>
        <h2 className="text-base font-bold text-cyan-200">MyJarvis 系統資源與 Agent 戰情監控</h2>
        <p className="text-xs text-slate-400">即時監察 GPU／VRAM、RAM、SSD 與本機 Agent 任務狀態；資源緊張時先提示，不會自行卸載模型。</p>
      </div>

      {resourcePressure ? (
        <div role="status" className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-500/40 bg-amber-950/30 p-3 text-xs">
          <span className="text-amber-100">
            {resourcePressure === 'vram-critical'
              ? 'VRAM 已達安全門檻，效能模式已自動啟用。'
              : resourcePressure === 'ram-critical'
                ? 'RAM 已達安全門檻，效能模式已自動啟用。'
                : '資源使用偏高；可啟用效能模式降低動畫與背景負載。'}
          </span>
          {!performanceMode && resourcePressure === 'elevated' && (
            <button type="button" onClick={onEnablePerformanceMode} className="rounded border border-amber-400/50 px-2.5 py-1.5 font-semibold text-amber-100 hover:bg-amber-500/10">
              啟用效能模式
            </button>
          )}
        </div>
      ) : null}

      <div className="grid grid-cols-5 gap-3">
        {cards.map((c) => (
          <div key={c.label} className={`rounded-xl border bg-slate-900/80 p-3 ${c.color}`}>
            <div className="text-xs font-semibold">{c.label}</div>
            <div className="mt-1 text-xl font-bold text-white">{c.val}</div>
            <div className="my-2 h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
              <div className="h-full bg-current transition-all" style={{ width: `${Math.min(100, Math.max(0, c.pct))}%` }} />
            </div>
            <div className="truncate text-[11px] text-slate-400">{c.sub}</div>
          </div>
        ))}
      </div>

      <div className="mt-1">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-slate-200">Agent 任務狀態</h3>
          <div className="flex flex-wrap items-center gap-1.5">
            <input
              type="text"
              value={agentQuery}
              onChange={(e) => setAgentQuery(e.target.value)}
              placeholder="搜尋 Agent 或任務..."
              className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-100 outline-none focus:border-cyan-500"
            />
            {[
              ['all', '全部'],
              ['working', '執行中'],
              ['waiting', '等你確認'],
              ['idle', '待機'],
              ['done', '已完成'],
            ].map(([id, label]) => (
              <button
                key={id}
                type="button"
                onClick={() => setStatusFilter(id)}
                className={`rounded border px-2 py-0.5 text-[11px] ${
                  statusFilter === id
                    ? 'border-cyan-400 bg-cyan-500/20 text-cyan-100'
                    : 'border-slate-800 bg-slate-900 text-slate-400 hover:text-slate-200'
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>
        <div className="grid grid-cols-2 gap-3">
          {filteredAgents.map((ag) => {
            const st = STATUS_STYLE[ag.status] || STATUS_STYLE.idle;
            const isEditing = editingAgentId === ag.id;
            return (
              <div key={ag.id} className="flex flex-col gap-2 rounded-xl border border-slate-800 bg-slate-900/70 p-3">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-slate-100">{ag.name}</span>
                  <button
                    type="button"
                    onClick={() => onCycleAgentStatus(ag)}
                    className={`rounded-full border px-2.5 py-0.5 text-xs font-medium ${st.cls}`}
                  >
                    {st.label}
                  </button>
                </div>
                {isEditing ? (
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      setEditingAgentId(null);
                      void updateAgent(ag.id, { task: editingTaskText });
                    }}
                    className="flex items-center gap-1"
                  >
                    <input
                      type="text"
                      value={editingTaskText}
                      onChange={(e) => setEditingTaskText(e.target.value)}
                      className="min-w-0 flex-1 rounded border border-cyan-500/50 bg-slate-950 px-2 py-1 text-xs text-slate-100 outline-none"
                    />
                    <button type="submit" className="rounded bg-cyan-500 px-2 py-1 text-[11px] font-semibold text-slate-950">儲存</button>
                    <button type="button" onClick={() => setEditingAgentId(null)} className="rounded border border-slate-700 px-2 py-1 text-[11px] text-slate-300">取消</button>
                  </form>
                ) : (
                  <div className="text-xs text-slate-300 line-clamp-2">{ag.task}</div>
                )}
                <div className="flex items-center gap-2 text-[11px] text-slate-400">
                  <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-slate-800">
                    <div className="h-full bg-cyan-400" style={{ width: `${ag.progress}%` }} />
                  </div>
                  <span>{ag.progress}%</span>
                </div>
                <div className="flex flex-wrap items-center gap-1.5 pt-1 text-[11px]">
                  <button type="button" onClick={() => void updateAgent(ag.id, { delta_progress: -20 })} className="rounded border border-slate-700 bg-slate-800 px-2 py-0.5 text-slate-200 hover:border-cyan-500/40">-20%</button>
                  <button type="button" onClick={() => void updateAgent(ag.id, { delta_progress: 20 })} className="rounded border border-slate-700 bg-slate-800 px-2 py-0.5 text-slate-200 hover:border-cyan-500/40">+20%</button>
                  <button
                    type="button"
                    onClick={() => {
                      setEditingAgentId(ag.id);
                      setEditingTaskText(ag.task);
                    }}
                    className="rounded border border-slate-700 bg-slate-800 px-2 py-0.5 text-slate-200 hover:border-cyan-500/40"
                  >
                    編輯
                  </button>
                  <button type="button" onClick={() => void updateAgent(ag.id, { reset: true })} className="rounded border border-rose-500/40 bg-rose-500/10 px-2 py-0.5 text-rose-200 hover:bg-rose-500/20">重置</button>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      <div className="mt-1 rounded-xl border border-slate-800 bg-slate-900/70 p-3.5">
        <div className="mb-2 flex items-center justify-between">
          <div>
            <h3 className="text-sm font-semibold text-cyan-200">效能遙測面板（延遲與 VRAM 峰值）</h3>
            <p className="text-[11px] text-slate-400">統計最近 {perf?.stats.count ?? 0} 次語音與推論紀錄</p>
          </div>
          <button
            type="button"
            onClick={async () => {
              await jarvisFetch('/api/jarvis/perf', { method: 'DELETE' });
              await loadPerf();
            }}
            className="rounded border border-slate-700 bg-slate-800 px-2.5 py-1 text-[11px] text-slate-300 hover:border-cyan-500/40"
          >
            重設統計
          </button>
        </div>

        <div className="mb-3 grid grid-cols-5 gap-2 text-xs">
          <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-2">
            <div className="text-[10px] text-slate-400">STT 平均</div>
            <div className="jarvis-font-mono text-sm font-bold text-emerald-300">{perf?.stats.stt_avg_ms ?? 0} ms</div>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-2">
            <div className="text-[10px] text-slate-400">LLM 首字 TTFT</div>
            <div className="jarvis-font-mono text-sm font-bold text-cyan-300">{perf?.stats.llm_ttft_avg_ms ?? 0} ms</div>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-2">
            <div className="text-[10px] text-slate-400">LLM 總耗時</div>
            <div className="jarvis-font-mono text-sm font-bold text-sky-300">{perf?.stats.llm_avg_ms ?? 0} ms</div>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-2">
            <div className="text-[10px] text-slate-400">TTS 平均</div>
            <div className="jarvis-font-mono text-sm font-bold text-amber-300">{perf?.stats.tts_avg_ms ?? 0} ms</div>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-2">
            <div className="text-[10px] text-slate-400">VRAM 峰值</div>
            <div className="jarvis-font-mono text-sm font-bold text-rose-300">{perf?.stats.vram_peak_mib ?? 0} MiB</div>
          </div>
        </div>

        {(perf?.recent.length ?? 0) > 0 && (
          <div className="h-36 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={(perf?.recent ?? []).slice(-20)}>
                <XAxis dataKey="kind" tick={{ fontSize: 10, fill: '#94a3b8' }} />
                <YAxis tick={{ fontSize: 10, fill: '#94a3b8' }} width={42} />
                <Tooltip contentStyle={{ backgroundColor: '#020617', borderColor: '#0891b2', fontSize: 11 }} />
                <Bar dataKey="duration_ms" fill="#22d3ee" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}
      </div>
    </div>
  );
}
