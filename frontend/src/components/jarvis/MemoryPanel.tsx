import { useEffect, useState } from 'react';
import { Brain, Plus, Trash2 } from 'lucide-react';
import { jarvisFetch } from './apiClient';
import type { MemoryItem } from './types';

export function MemoryPanel() {
  const [items, setItems] = useState<MemoryItem[]>([]);
  const [newText, setNewText] = useState('');

  const load = async () => {
    try {
      const r = await jarvisFetch('/api/jarvis/memory');
      if (r.ok) {
        const d = await r.json();
        setItems(d.items || []);
      }
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const addItem = async () => {
    const t = newText.trim();
    if (!t) return;
    const r = await jarvisFetch('/api/jarvis/memory', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: t, category: 'fact' }),
    });
    if (r.ok) {
      setNewText('');
      await load();
    }
  };

  const removeItem = async (id: number) => {
    if (!window.confirm('確定刪除呢條記憶？')) return;
    const r = await jarvisFetch(`/api/jarvis/memory/${id}`, { method: 'DELETE' });
    if (r.ok) await load();
  };

  const clearAll = async () => {
    if (!window.confirm('確定一鍵清除所有長期記憶？此操作無法還原。')) return;
    const r = await jarvisFetch('/api/jarvis/memory', { method: 'DELETE' });
    if (r.ok) await load();
  };

  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="mb-2 flex items-center gap-2 text-sm font-semibold text-cyan-200">
          <Brain className="h-4 w-4" />
          跨對話長期記憶（本機 SQLite）
        </div>
        <p className="mb-3 text-xs text-slate-400">
          亦可直接講「記住我鍾意簡短回答」、「忘記…」或「你記得我啲咩」。
        </p>
        <div className="flex gap-2">
          <input
            type="text"
            value={newText}
            onChange={(e) => setNewText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') void addItem();
            }}
            placeholder="輸入想 Jarvis 記住嘅事實或偏好..."
            className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100 outline-none focus:border-cyan-400"
          />
          <button
            type="button"
            onClick={() => void addItem()}
            className="inline-flex items-center gap-1 rounded-lg bg-cyan-500 px-3 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400"
          >
            <Plus className="h-3.5 w-3.5" />
            加入
          </button>
          <button
            type="button"
            onClick={() => void clearAll()}
            className="inline-flex items-center gap-1 rounded-lg border border-rose-500/40 px-3 py-2 text-xs font-semibold text-rose-300 hover:bg-rose-950/40"
          >
            <Trash2 className="h-3.5 w-3.5" />
            全部清除
          </button>
        </div>
      </div>

      <div className="max-h-72 space-y-2 overflow-y-auto pr-1">
        {items.length === 0 ? (
          <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4 text-xs text-slate-500">
            暫時未有長期記憶。
          </div>
        ) : (
          items.map((it) => (
            <div key={it.id} className="flex items-start justify-between gap-3 rounded-lg border border-slate-800 bg-slate-900/70 p-3 text-xs">
              <div>
                <div className="text-slate-100">{it.text}</div>
                <div className="mt-1 text-[10px] text-slate-500">{it.created_at} · {it.source}</div>
              </div>
              <button
                type="button"
                onClick={() => void removeItem(it.id)}
                className="rounded border border-rose-500/40 p-1.5 text-rose-300 hover:bg-rose-950/50"
                title="刪除"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
