import { Download, Loader2, Play, Square, XCircle } from 'lucide-react';
import type { LocalModelItem, ModelsResponse } from './types';

interface ModelManagerViewProps {
  modelsData: ModelsResponse | null;
  busyModelId: string | null;
  onSelectModel: (model: LocalModelItem) => void;
  onUnload: () => void;
  onCancelDownload: (modelId: string) => void;
}

export function ModelManagerView({
  modelsData,
  busyModelId,
  onSelectModel,
  onUnload,
  onCancelDownload,
}: ModelManagerViewProps) {
  const models = modelsData?.models ?? [];

  return (
    <div className="flex h-full flex-col gap-3 overflow-y-auto rounded-xl border border-cyan-500/25 bg-slate-950/80 p-4">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-base font-bold text-cyan-200">LocModel 與 Ollama 本機模型管理</h2>
          <p className="text-xs text-slate-400">
            模型目錄：{modelsData?.models_dir ?? '本機模型目錄'}（SSD） · 嚴格單模型載入以保護 GPU VRAM
          </p>
        </div>
        {modelsData?.active_model && (
          <button
            type="button"
            onClick={onUnload}
            className="flex items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/15 px-3 py-1.5 text-xs font-semibold text-rose-200 hover:bg-rose-500/25"
          >
            <Square className="h-3.5 w-3.5" />
            卸載目前模型
          </button>
        )}
      </div>

      {modelsData?.last_error && (
        <div className="rounded-lg border border-rose-500/50 bg-rose-950/60 px-3 py-2 text-xs text-rose-200">
          模型載入錯誤：{modelsData.last_error}
        </div>
      )}

      <div className="grid grid-cols-1 gap-2.5">
        {models.map((m) => {
          const isBusy = busyModelId === m.id;
          const dl = m.download_progress;
          return (
            <div
              key={m.id}
              className={`flex items-center justify-between gap-3 rounded-xl border p-3 ${
                m.status === 'running'
                  ? 'border-emerald-500/50 bg-emerald-950/20'
                  : 'border-slate-800 bg-slate-900/70'
              }`}
            >
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <span className="truncate font-semibold text-slate-100">{m.name}</span>
                  <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-300">{m.source}</span>
                  <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-cyan-300">{m.size_gb} GB</span>
                  {m.supports_vision && (
                    <span className="rounded bg-violet-500/20 px-1.5 py-0.5 text-[10px] text-violet-300">視覺</span>
                  )}
                </div>
                <div className="mt-1 truncate text-[11px] text-slate-400">{m.path || m.notes || '本機模型'}</div>
                {m.status === 'downloading' && dl && (
                  <div className="mt-2 flex items-center gap-2">
                    <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-slate-800">
                      <div className="h-full bg-amber-400 transition-all" style={{ width: `${dl.percent}%` }} />
                    </div>
                    <span className="text-[11px] text-amber-300">{dl.percent}%</span>
                  </div>
                )}
              </div>

              <div className="shrink-0">
                {m.status === 'running' ? (
                  <span className="rounded-lg bg-emerald-500/20 px-3 py-1.5 text-xs font-semibold text-emerald-300">運行中</span>
                ) : m.status === 'downloading' ? (
                  <button
                    type="button"
                    onClick={() => onCancelDownload(m.id)}
                    className="flex items-center gap-1 rounded-lg border border-rose-500/40 bg-rose-500/20 px-3 py-1.5 text-xs font-semibold text-rose-200"
                  >
                    <XCircle className="h-3.5 w-3.5" />
                    取消下載
                  </button>
                ) : m.status === 'not_downloaded' ? (
                  <button
                    type="button"
                    onClick={() => onSelectModel(m)}
                    className="flex items-center gap-1 rounded-lg border border-amber-500/40 bg-amber-500/15 px-3 py-1.5 text-xs font-semibold text-amber-200 hover:bg-amber-500/25"
                  >
                    <Download className="h-3.5 w-3.5" />
                    下載至 SSD
                  </button>
                ) : (
                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={() => onSelectModel(m)}
                    className="flex items-center gap-1 rounded-lg border border-cyan-500/40 bg-cyan-500/20 px-3 py-1.5 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/30 disabled:opacity-50"
                  >
                    {isBusy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
                    {isBusy ? '載入中...' : '切換並載入'}
                  </button>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
