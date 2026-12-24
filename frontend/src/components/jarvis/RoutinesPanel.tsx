import { useEffect, useState } from 'react';
import { CalendarClock, FolderSearch, Play, Plus, Save, Trash2 } from 'lucide-react';
import { jarvisFetch } from './apiClient';
import type { FolderWatchItem, RoutineItem } from './types';

export function RoutinesPanel() {
  const [routines, setRoutines] = useState<RoutineItem[]>([]);
  const [watches, setWatches] = useState<FolderWatchItem[]>([]);
  const [watchPath, setWatchPath] = useState('');
  const [errMsg, setErrMsg] = useState('');

  const load = async () => {
    try {
      const r = await fetch('/api/jarvis/routines');
      if (r.ok) {
        const d = await r.json();
        setRoutines(d.routines || []);
        setWatches(d.watches || []);
      }
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const saveRoutine = async (item: RoutineItem) => {
    setErrMsg('');
    const r = await jarvisFetch('/api/jarvis/routines', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(item),
    });
    if (!r.ok) {
      const d = await r.json().catch(() => ({}));
      setErrMsg(d.detail || '儲存失敗');
      return;
    }
    const d = await r.json();
    setRoutines(d.routines || []);
  };

  const addRoutine = () => {
    setRoutines((prev) => [
      ...prev,
      {
        id: `r_${Date.now()}`,
        name: '新例行任務',
        cron: '0 9 * * *',
        prompt: '用廣東話簡短報告今日香港天氣。',
        enabled: false,
      },
    ]);
  };

  const runNow = async (id: string) => {
    setErrMsg('');
    const r = await jarvisFetch(`/api/jarvis/routines/${encodeURIComponent(id)}/run`, { method: 'POST' });
    if (!r.ok) {
      const d = await r.json().catch(() => ({}));
      setErrMsg(d.detail || '執行失敗');
    }
  };

  const removeRoutine = async (id: string) => {
    const r = await jarvisFetch(`/api/jarvis/routines/${encodeURIComponent(id)}`, { method: 'DELETE' });
    if (r.ok) {
      const d = await r.json();
      setRoutines(d.routines || []);
    }
  };

  const addWatch = async () => {
    const p = watchPath.trim();
    if (!p) return;
    setErrMsg('');
    const r = await jarvisFetch('/api/jarvis/folder-watches', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path: p, enabled: true }),
    });
    if (!r.ok) {
      const d = await r.json().catch(() => ({}));
      setErrMsg(d.detail || '新增監控失敗');
      return;
    }
    setWatchPath('');
    const d = await r.json();
    setWatches(d.watches || []);
  };

  const removeWatch = async (id: string) => {
    const r = await jarvisFetch(`/api/jarvis/folder-watches/${encodeURIComponent(id)}`, { method: 'DELETE' });
    if (r.ok) {
      const d = await r.json();
      setWatches(d.watches || []);
    }
  };

  return (
    <div className="space-y-4">
      {errMsg && <div className="rounded-lg border border-rose-500/40 bg-rose-950/40 px-3 py-2 text-xs text-rose-300">{errMsg}</div>}

      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="mb-2 flex items-center justify-between">
          <div className="flex items-center gap-2 text-sm font-semibold text-cyan-200">
            <CalendarClock className="h-4 w-4" />
            排程例行任務
          </div>
          <button
            type="button"
            onClick={addRoutine}
            className="inline-flex items-center gap-1 rounded-lg border border-cyan-500/40 px-2.5 py-1 text-xs text-cyan-200 hover:bg-cyan-950/50"
          >
            <Plus className="h-3.5 w-3.5" />
            新增
          </button>
        </div>
        <p className="mb-3 text-[11px] text-slate-400">Cron 格式：分 時 日 月 星期，例如 <code className="text-cyan-300">0 9 * * *</code> = 每日 9:00</p>
        <div className="max-h-60 space-y-2.5 overflow-y-auto pr-1">
          {routines.map((rt, idx) => (
            <div key={rt.id} className="space-y-2 rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs">
              <div className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={rt.enabled}
                  onChange={(e) => {
                    const next = { ...rt, enabled: e.target.checked };
                    setRoutines((prev) => prev.map((x, i) => (i === idx ? next : x)));
                    void saveRoutine(next);
                  }}
                  className="accent-cyan-400"
                />
                <input
                  type="text"
                  value={rt.name}
                  onChange={(e) => setRoutines((prev) => prev.map((x, i) => (i === idx ? { ...x, name: e.target.value } : x)))}
                  className="flex-1 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-100"
                />
                <input
                  type="text"
                  value={rt.cron}
                  onChange={(e) => setRoutines((prev) => prev.map((x, i) => (i === idx ? { ...x, cron: e.target.value } : x)))}
                  className="w-28 rounded border border-slate-700 bg-slate-900 px-2 py-1 font-mono text-cyan-300"
                />
              </div>
              <textarea
                rows={2}
                value={rt.prompt}
                onChange={(e) => setRoutines((prev) => prev.map((x, i) => (i === idx ? { ...x, prompt: e.target.value } : x)))}
                className="w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-200"
              />
              <div className="flex justify-end gap-2">
                <button type="button" onClick={() => void saveRoutine(rt)} className="inline-flex items-center gap-1 rounded border border-cyan-500/40 px-2.5 py-1 text-cyan-200 hover:bg-cyan-950/40">
                  <Save className="h-3 w-3" /> 儲存
                </button>
                <button type="button" onClick={() => void runNow(rt.id)} className="inline-flex items-center gap-1 rounded border border-emerald-500/40 px-2.5 py-1 text-emerald-300 hover:bg-emerald-950/40">
                  <Play className="h-3 w-3" /> 立即執行
                </button>
                <button type="button" onClick={() => void removeRoutine(rt.id)} className="inline-flex items-center gap-1 rounded border border-rose-500/40 px-2.5 py-1 text-rose-300 hover:bg-rose-950/40">
                  <Trash2 className="h-3 w-3" /> 刪除
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="mb-2 flex items-center gap-2 text-sm font-semibold text-cyan-200">
          <FolderSearch className="h-4 w-4" />
          資料夾新檔案監控
        </div>
        <div className="mb-2 flex gap-2">
          <input
            type="text"
            value={watchPath}
            onChange={(e) => setWatchPath(e.target.value)}
            placeholder="輸入已授權讀取嘅資料夾路徑..."
            className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-100"
          />
          <button
            type="button"
            onClick={() => void addWatch()}
            className="rounded-lg bg-cyan-500 px-3 py-1.5 text-xs font-semibold text-slate-950 hover:bg-cyan-400"
          >
            新增監控
          </button>
        </div>
        <div className="space-y-1.5">
          {watches.map((w) => (
            <div key={w.id} className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-2 text-xs">
              <span className="truncate text-slate-200">{w.path}</span>
              <button type="button" onClick={() => void removeWatch(w.id)} className="text-rose-300 hover:text-rose-200">
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
