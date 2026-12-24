import { useEffect, useState } from 'react';
import { GitBranch } from 'lucide-react';
import { jarvisFetch } from './apiClient';
import type { LocalModelItem } from './types';

export function AutoRoutePanel({
  models,
}: {
  models: LocalModelItem[];
  activeModelId?: string;
}) {
  const [enabled, setEnabled] = useState(false);
  const [fastId, setFastId] = useState('');
  const [strongId, setStrongId] = useState('');

  useEffect(() => {
    fetch('/api/jarvis/state')
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d?.auto_route) {
          setEnabled(!!d.auto_route.enabled);
          setFastId(d.auto_route.fast_model_id || '');
          setStrongId(d.auto_route.strong_model_id || '');
        }
      })
      .catch(() => {});
  }, []);

  const save = async (nextEnabled: boolean, nextFast: string, nextStrong: string) => {
    setEnabled(nextEnabled);
    setFastId(nextFast);
    setStrongId(nextStrong);
    await jarvisFetch('/api/jarvis/auto-route', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        enabled: nextEnabled,
        fast_model_id: nextFast,
        strong_model_id: nextStrong,
      }),
    });
  };

  const usable = models.filter((m) => m.status === 'downloaded' || m.status === 'running');

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-sm font-semibold text-cyan-200">
          <GitBranch className="h-4 w-4" />
          智慧自動路由模型
        </div>
        <button
          type="button"
          onClick={() => void save(!enabled, fastId, strongId)}
          className={`rounded-lg px-3 py-1 text-xs font-semibold ${
            enabled ? 'bg-emerald-600 text-white' : 'border border-slate-700 bg-slate-800 text-slate-300'
          }`}
        >
          {enabled ? '已開啟' : '已關閉'}
        </button>
      </div>
      <p className="mt-1.5 text-[11px] text-slate-400">
        本機模型只會喺已載入時使用，唔會自動載入第二個本機模型；純本機模式會鎖定本機。
      </p>
      <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
        <div>
          <div className="mb-1 text-[11px] text-slate-400">日常簡短（快速模型）</div>
          <select
            value={fastId}
            onChange={(e) => void save(enabled, e.target.value, strongId)}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-2 text-xs text-slate-100"
          >
            <option value="">沿用目前模型</option>
            {usable.map((m) => (
              <option key={m.id} value={m.id}>{m.name}</option>
            ))}
          </select>
        </div>
        <div>
          <div className="mb-1 text-[11px] text-slate-400">複雜推理（強模型）</div>
          <select
            value={strongId}
            onChange={(e) => void save(enabled, fastId, e.target.value)}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-2 text-xs text-slate-100"
          >
            <option value="">沿用目前模型</option>
            {usable.map((m) => (
              <option key={m.id} value={m.id}>{m.name}</option>
            ))}
          </select>
        </div>
      </div>
    </div>
  );
}
