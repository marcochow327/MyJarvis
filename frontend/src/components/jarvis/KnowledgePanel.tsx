import { useCallback, useEffect, useState } from 'react';
import { BookOpen, FolderPlus, Search, Trash2 } from 'lucide-react';
import { jarvisFetch } from './apiClient';
import type { KnowledgeHitItem, KnowledgeSourceItem } from './types';

interface KnowledgePanelProps {
  ragEnabled: boolean;
  onToggleRag: () => void;
}

export function KnowledgePanel({ ragEnabled, onToggleRag }: KnowledgePanelProps) {
  const [sources, setSources] = useState<KnowledgeSourceItem[]>([]);
  const [stats, setStats] = useState({ sources: 0, files: 0, chunks: 0 });
  const [folderInput, setFolderInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState('');
  const [query, setQuery] = useState('');
  const [hits, setHits] = useState<KnowledgeHitItem[]>([]);

  const refresh = useCallback(async () => {
    try {
      const r = await jarvisFetch('/api/jarvis/knowledge/sources');
      if (!r.ok) return;
      const d = await r.json();
      setSources(d.sources || []);
      if (d.stats) setStats(d.stats);
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const indexFolder = async () => {
    const target = folderInput.trim();
    if (!target || busy) return;
    setBusy(true);
    setStatusMsg('正在建立本機 FTS5 知識庫索引...');
    try {
      const r = await jarvisFetch('/api/jarvis/knowledge/index', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ folder: target }),
      });
      const d = await r.json();
      if (!r.ok) throw new Error(d.detail || '索引失敗');
      setStatusMsg(`索引完成：新增 ${d.added}、更新 ${d.updated}、略過 ${d.skipped} 個檔案。`);
      setFolderInput('');
      await refresh();
    } catch (err) {
      setStatusMsg(`錯誤：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setBusy(false);
    }
  };

  const removeSource = async (folder: string) => {
    await jarvisFetch(`/api/jarvis/knowledge?folder=${encodeURIComponent(folder)}`, { method: 'DELETE' });
    await refresh();
  };

  const runSearch = async () => {
    if (!query.trim()) return;
    const r = await jarvisFetch('/api/jarvis/knowledge/search', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ query: query.trim(), limit: 5 }),
    });
    if (r.ok) {
      const d = await r.json();
      setHits(d.hits || []);
    }
  };

  return (
    <div className="space-y-3 rounded-xl border border-slate-800 bg-slate-900/70 p-3.5 text-xs">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-1.5 font-bold text-cyan-300">
          <BookOpen className="h-4 w-4" />
          <span>本機知識庫 RAG（SQLite FTS5 · 純離線）</span>
        </div>
        <button
          type="button"
          onClick={onToggleRag}
          className={`rounded-full px-3 py-1 text-[11px] font-semibold ${
            ragEnabled
              ? 'border border-emerald-500/40 bg-emerald-500/25 text-emerald-300'
              : 'bg-slate-800 text-slate-400'
          }`}
        >
          {ragEnabled ? '對話自動檢索：開' : '對話自動檢索：關'}
        </button>
      </div>

      <p className="text-[11px] text-slate-400">
        只會索引「本機資料夾權限」允許讀取的目錄（目前共 {stats.sources} 個資料夾 · {stats.files} 個檔案 · {stats.chunks} 段）。
      </p>

      <div className="flex gap-2">
        <input
          type="text"
          value={folderInput}
          onChange={(e) => setFolderInput(e.target.value)}
          placeholder="輸入已授權資料夾路徑以建立索引..."
          className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-[11px] text-slate-100"
        />
        <button
          type="button"
          disabled={busy || !folderInput.trim()}
          onClick={() => void indexFolder()}
          className="flex items-center gap-1 rounded-lg bg-cyan-500/20 px-3 py-1.5 text-[11px] font-semibold text-cyan-200 hover:bg-cyan-500/30 disabled:opacity-40"
        >
          <FolderPlus className="h-3.5 w-3.5" />
          建立索引
        </button>
      </div>

      {statusMsg && <div className="rounded bg-slate-950 px-2.5 py-1.5 text-[11px] text-slate-300">{statusMsg}</div>}

      <div className="space-y-1.5">
        {sources.map((s) => (
          <div key={s.folder} className="flex items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-950/70 px-2.5 py-1.5">
            <div className="min-w-0 flex-1">
              <div className="truncate text-[11px] text-slate-200">{s.folder}</div>
              <div className="text-[10px] text-slate-500">{s.file_count} 檔 · {s.chunk_count} 段 · {s.indexed_at}</div>
            </div>
            <button
              type="button"
              onClick={() => void removeSource(s.folder)}
              className="text-slate-400 hover:text-rose-400"
              title="移除索引"
            >
              <Trash2 className="h-3.5 w-3.5" />
            </button>
          </div>
        ))}
      </div>

      <div className="space-y-2 border-t border-slate-800 pt-2.5">
        <div className="flex gap-2">
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="測試搜尋本機知識庫..."
            className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-[11px] text-slate-100"
          />
          <button
            type="button"
            onClick={() => void runSearch()}
            className="flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1.5 text-[11px] text-slate-200 hover:bg-slate-700"
          >
            <Search className="h-3.5 w-3.5" />
            搜尋
          </button>
        </div>
        {hits.map((h, i) => (
          <div key={`${h.path}-${h.chunk_index}-${i}`} className="rounded border border-slate-800 bg-slate-950/80 p-2 text-[11px]">
            <div className="truncate font-semibold text-cyan-300">{h.path}</div>
            <div className="mt-0.5 line-clamp-2 text-slate-300">{h.snippet}</div>
          </div>
        ))}
      </div>
    </div>
  );
}
