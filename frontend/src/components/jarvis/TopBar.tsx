import { useEffect, useState } from 'react';
import {
  Code2,
  Globe,
  Maximize2,
  Minimize2,
  OctagonX,
  Settings,
  ShieldCheck,
  Sparkles,
  Zap,
} from 'lucide-react';
import { jarvisFetch } from './apiClient';
import type { JarvisVisualState, LocalModelItem, ModelsResponse, PrivacyMode } from './types';

interface TopBarProps {
  visualState: JarvisVisualState;
  stateMeta: { text: string; dot: string; pill: string };
  privacyMode: PrivacyMode;
  webSearchEnabled: boolean;
  onToggleWebSearch: () => void;
  ecosystemActive: boolean;
  onOpenEcosystem: () => void;
  modelsData: ModelsResponse | null;
  activeModelId: string;
  busyModelId: string | null;
  onSelectModel: (m: LocalModelItem) => void;
  effectivePerfMode: boolean;
  onTogglePerfMode: () => void;
  onRunSelfCheck: () => void;
  onOpenSettings: (tab: 'audio' | 'privacy') => void;
  isFullscreen: boolean;
  onToggleFullscreen: () => void;
}

export function TopBar({
  stateMeta,
  privacyMode,
  webSearchEnabled,
  onToggleWebSearch,
  ecosystemActive,
  onOpenEcosystem,
  modelsData,
  activeModelId,
  busyModelId,
  onSelectModel,
  effectivePerfMode,
  onTogglePerfMode,
  onRunSelfCheck,
  onOpenSettings,
  isFullscreen,
  onToggleFullscreen,
}: TopBarProps) {
  return (
    <header className="jarvis-chamfer jarvis-corner-ticks relative z-10 flex flex-wrap items-center justify-between gap-2 px-3.5 py-2 xl:grid xl:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)]">
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex items-center gap-2 text-cyan-300">
          <Sparkles className="h-4 w-4" />
          <span className="jarvis-font-display text-base font-bold tracking-wider">JARVIS 全息指揮艙</span>
        </div>
        <span className={`flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${stateMeta.pill}`}>
          <span className={`h-2 w-2 rounded-full ${stateMeta.dot}`} />
          {stateMeta.text}
        </span>
        <button
          type="button"
          onClick={() => onOpenSettings('privacy')}
          className={`flex items-center gap-1 rounded border px-2 py-1 text-xs font-medium transition ${
            privacyMode === 'strict'
              ? 'border-emerald-500/50 bg-emerald-500/15 text-emerald-200'
              : privacyMode === 'guarded'
                ? 'border-cyan-500/40 bg-cyan-500/10 text-cyan-200'
                : 'border-amber-500/50 bg-amber-500/15 text-amber-200'
          }`}
          title="私隱模式（點擊切換）"
        >
          <ShieldCheck className="h-3.5 w-3.5" />
          <span className="hidden xl:inline">
            {privacyMode === 'strict' ? '純本機' : privacyMode === 'guarded' ? '脫敏' : '標準'}
          </span>
        </button>

        <button
          type="button"
          onClick={onToggleWebSearch}
          className={`flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition ${
            webSearchEnabled
              ? 'border-cyan-500/40 bg-cyan-500/15 text-cyan-300 hover:bg-cyan-500/25'
              : 'border-slate-700 bg-slate-800/80 text-slate-400 hover:text-slate-200'
          }`}
          title="點擊切換聯網搜尋開關"
        >
          <Globe className="h-3 w-3" />
          {webSearchEnabled ? '聯網搜尋：開' : '聯網搜尋：關'}
        </button>

        <button
          type="button"
          onClick={onOpenEcosystem}
          className={`flex items-center gap-1 rounded border px-2 py-1 text-xs font-medium transition ${
            ecosystemActive
              ? 'border-cyan-400/70 bg-cyan-500/20 text-cyan-100'
              : 'border-slate-700 bg-slate-900/80 text-slate-300 hover:border-cyan-500/40 hover:text-cyan-200'
          }`}
          title="切換至整合與程式碼工作區"
        >
          <Code2 className="h-3.5 w-3.5" />
          <span>整合與程式碼</span>
        </button>
      </div>

      <LiveClock />

      <div className="flex min-w-0 flex-wrap items-center justify-end gap-2">
        <div className="flex items-center gap-2 rounded-full border border-cyan-400/45 bg-slate-950/90 px-3 py-1 shadow-[0_0_14px_rgba(34,211,238,0.16)]">
          <span
            className={`h-2 w-2 rounded-full ${
              activeModelId ? 'animate-pulse bg-emerald-400 shadow-[0_0_8px_#34d399]' : 'bg-slate-600'
            }`}
          />
          <select
            id="model-select"
            aria-label="目前模型"
            value={activeModelId}
            disabled={busyModelId !== null}
            onChange={(e) => {
              const found = modelsData?.models.find((m) => m.id === e.target.value);
              if (found) onSelectModel(found);
            }}
            className="max-w-[230px] bg-transparent text-xs font-medium text-cyan-100 outline-none"
          >
            <option value="" className="bg-slate-950">-- 請選擇模型 --</option>
            {(modelsData?.models ?? []).map((m) => {
              if (m.source === 'web_bridge') {
                const onlineTag = m.bridge_online ? '已連線' : '未連線';
                const useTag = m.status === 'running' ? '使用中' : '省算力';
                return (
                  <option key={m.id} value={m.id} className="bg-slate-950">
                    {m.name} · [{useTag} · {onlineTag}]
                  </option>
                );
              }
              const stLabel =
                m.status === 'running'
                  ? '運行中'
                  : m.status === 'downloading'
                    ? `下載中 ${m.download_progress?.percent ?? 0}%`
                    : m.status === 'not_downloaded'
                      ? '未下載'
                      : '已下載';
              return (
                <option key={m.id} value={m.id} className="bg-slate-950">
                  {m.name} · {m.size_gb} GB · [{stLabel}]
                </option>
              );
            })}
          </select>
        </div>

        <button
          type="button"
          onClick={onTogglePerfMode}
          className={`flex items-center gap-1 rounded border px-2 py-1 text-xs font-medium transition ${
            effectivePerfMode
              ? 'border-amber-500/50 bg-amber-500/15 text-amber-200'
              : 'border-slate-700 bg-slate-900/80 text-slate-300 hover:border-cyan-500/40'
          }`}
          title="關閉粒子、模糊與動畫以節省 GPU/VRAM"
        >
          <Zap className="h-3.5 w-3.5" />
          <span>{effectivePerfMode ? '效能模式：開' : '效能模式'}</span>
        </button>

        <button
          type="button"
          onClick={onRunSelfCheck}
          className="flex items-center gap-1 rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-2.5 py-1.5 text-xs font-medium text-cyan-200 hover:bg-cyan-500/25"
        >
          <ShieldCheck className="h-3.5 w-3.5" />
          自檢
        </button>

        <button
          type="button"
          onClick={() => void jarvisFetch('/api/jarvis/emergency-stop', { method: 'POST' })}
          className="flex items-center gap-1 rounded border border-rose-500/60 bg-rose-600/20 px-2 py-1 text-xs font-semibold text-rose-200 hover:bg-rose-600/35"
          title="緊急停止（Ctrl+Alt+Shift+J）"
        >
          <OctagonX className="h-3.5 w-3.5" />
          <span className="hidden xl:inline">急停</span>
        </button>

        <button
          type="button"
          onClick={() => onOpenSettings('audio')}
          className="flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:border-cyan-500/40 hover:text-white"
          title="音訊與廣東話語音設定"
        >
          <Settings className="h-3.5 w-3.5" />
          設定
        </button>
        <button
          type="button"
          onClick={onToggleFullscreen}
          className="rounded-lg border border-slate-700 bg-slate-800 p-1.5 text-slate-300 hover:text-white"
          title="切換全螢幕"
        >
          {isFullscreen ? <Minimize2 className="h-4 w-4" /> : <Maximize2 className="h-4 w-4" />}
        </button>
      </div>
    </header>
  );
}

function LiveClock() {
  const [nowTime, setNowTime] = useState(() => new Date());
  useEffect(() => {
    const id = window.setInterval(() => setNowTime(new Date()), 1000);
    return () => window.clearInterval(id);
  }, []);

  const clockTime = nowTime.toLocaleTimeString('zh-HK', {
    hour12: false,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
  const clockDate = `${nowTime.getFullYear()}-${String(nowTime.getMonth() + 1).padStart(2, '0')}-${String(
    nowTime.getDate(),
  ).padStart(2, '0')} 週${['日', '一', '二', '三', '四', '五', '六'][nowTime.getDay()]}`;

  return (
    <div className="flex items-center justify-self-center gap-2 rounded-full border border-cyan-500/35 bg-slate-950/85 px-3.5 py-1 shadow-[0_0_12px_rgba(34,211,238,0.12)]">
      <ClockIcon />
      <span className="jarvis-font-mono text-lg font-bold tracking-wider text-cyan-200 tabular-nums">{clockTime}</span>
      <span className="jarvis-font-mono hidden text-[11px] text-slate-400 xl:inline">{clockDate}</span>
    </div>
  );
}

function ClockIcon() {
  return (
    <svg className="h-3.5 w-3.5 text-cyan-400" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <circle cx="12" cy="12" r="10" />
      <polyline points="12 6 12 12 16 14" />
    </svg>
  );
}
