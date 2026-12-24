import { useEffect, useState } from 'react';
import { Keyboard, ShieldCheck, Trash2 } from 'lucide-react';
import { jarvisFetch } from './apiClient';
import type { CloudCallLogItem, PrivacyMode } from './types';

const MODES: { id: PrivacyMode; title: string; desc: string; badge: string }[] = [
  {
    id: 'strict',
    title: '純本機（Strict）',
    desc: '完全封鎖雲端 AI 模型與網上語音（Edge／Gemini TTS），只可使用本機模型及 Windows／CosyVoice2 語音。',
    badge: '最私隱',
  },
  {
    id: 'guarded',
    title: '雲端脫敏（Guarded・建議）',
    desc: '允許使用網上模型，但送出前會自動遮罩 API Key、密碼、Token、私鑰及信用卡號。',
    badge: '建議',
  },
  {
    id: 'standard',
    title: '標準（Standard）',
    desc: '直接傳送訊息至所選模型，不作脫敏處理（適合非機密日常查詢）。',
    badge: '標準',
  },
];

export function PrivacyPanel({ onModeChanged }: { onModeChanged?: (m: PrivacyMode) => void }) {
  const [mode, setMode] = useState<PrivacyMode>('guarded');
  const [log, setLog] = useState<CloudCallLogItem[]>([]);
  const [hotkeys, setHotkeys] = useState<Record<string, { combo: string; ok: boolean; error: string }>>({});
  const [retentionDays, setRetentionDays] = useState<number>(90);

  const load = async () => {
    try {
      const [pr, hk, rt] = await Promise.all([
        jarvisFetch('/api/jarvis/privacy'),
        jarvisFetch('/api/jarvis/hotkeys'),
        jarvisFetch('/api/jarvis/retention'),
      ]);
      if (pr.ok) {
        const d = await pr.json();
        setMode(d.mode || 'guarded');
        setLog(d.log || []);
      }
      if (hk.ok) {
        setHotkeys(await hk.json());
      }
      if (rt.ok) {
        const rd = await rt.json();
        if (typeof rd.retention_days === 'number') setRetentionDays(rd.retention_days);
      }
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    void load();
  }, []);

  const selectMode = async (m: PrivacyMode) => {
    setMode(m);
    const r = await jarvisFetch('/api/jarvis/privacy', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mode: m }),
    });
    if (r.ok) onModeChanged?.(m);
  };

  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-cyan-200">
          <ShieldCheck className="h-4 w-4" />
          三段式私隱護欄
        </div>
        <div className="space-y-2">
          {MODES.map((m) => (
            <label
              key={m.id}
              className={`flex cursor-pointer items-start gap-3 rounded-lg border p-3 text-xs transition ${
                mode === m.id ? 'border-cyan-400/70 bg-cyan-950/35' : 'border-slate-800 bg-slate-950/60 hover:border-slate-700'
              }`}
            >
              <input
                type="radio"
                name="privacy_mode"
                checked={mode === m.id}
                onChange={() => void selectMode(m.id)}
                className="mt-0.5 accent-cyan-400"
              />
              <div className="flex-1">
                <div className="flex items-center gap-2 font-semibold text-slate-100">
                  <span>{m.title}</span>
                  <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-cyan-300">{m.badge}</span>
                </div>
                <div className="mt-1 text-slate-400">{m.desc}</div>
              </div>
            </label>
          ))}
        </div>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="mb-2 flex items-center gap-2 text-sm font-semibold text-cyan-200">
          <Keyboard className="h-4 w-4" />
          全域熱鍵狀態
        </div>
        <div className="grid grid-cols-1 gap-2 text-xs sm:grid-cols-2">
          {Object.entries(hotkeys).map(([k, v]) => (
            <div key={k} className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5">
              <div className="font-semibold text-slate-200">
                {k === 'talk' ? '語音切換' : '緊急急停'}：<span className="font-mono text-cyan-300">{v.combo}</span>
              </div>
              <div className={v.ok ? 'text-emerald-400' : 'text-amber-400'}>
                {v.ok ? '已註冊就緒' : v.error || '未註冊'}
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="mb-2 flex items-center justify-between">
          <div className="text-sm font-semibold text-cyan-200">本機資料保留期限與一鍵清除</div>
          <select
            value={retentionDays}
            onChange={async (e) => {
              const days = Number(e.target.value);
              setRetentionDays(days);
              await jarvisFetch('/api/jarvis/retention', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ days }),
              });
            }}
            className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1 text-xs text-cyan-200"
          >
            <option value={30}>保留 30 天</option>
            <option value={90}>保留 90 天（預設）</option>
            <option value={180}>保留 180 天</option>
            <option value={0}>永不自動清除</option>
          </select>
        </div>
        <div className="flex flex-wrap gap-2 text-xs">
          <button
            type="button"
            onClick={async () => {
              if (!window.confirm('確定清除所有雲端呼叫紀錄？')) return;
              await jarvisFetch('/api/jarvis/privacy/log', { method: 'DELETE' });
              await load();
            }}
            className="inline-flex items-center gap-1 rounded border border-rose-500/40 px-2.5 py-1 text-rose-300 hover:bg-rose-950/40"
          >
            <Trash2 className="h-3.5 w-3.5" /> 一鍵清除雲端紀錄
          </button>
          <button
            type="button"
            onClick={async () => {
              if (!window.confirm('確定清除所有多步驟操作日誌？')) return;
              await jarvisFetch('/api/jarvis/plans', { method: 'DELETE' });
            }}
            className="inline-flex items-center gap-1 rounded border border-rose-500/40 px-2.5 py-1 text-rose-300 hover:bg-rose-950/40"
          >
            <Trash2 className="h-3.5 w-3.5" /> 一鍵清除操作日誌
          </button>
        </div>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="mb-2 text-sm font-semibold text-cyan-200">本機雲端呼叫紀錄（僅記元數據，不存內容）</div>
        {log.length === 0 ? (
          <div className="text-xs text-slate-500">暫無雲端呼叫紀錄。</div>
        ) : (
          <div className="max-h-48 overflow-y-auto">
            <table className="w-full text-left text-[11px]">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="py-1 pr-2">時間</th>
                  <th className="py-1 pr-2">供應商 / 模型</th>
                  <th className="py-1 pr-2">訊息</th>
                  <th className="py-1 pr-2">遮罩</th>
                  <th className="py-1">狀態</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70 text-slate-300">
                {log.map((row, idx) => (
                  <tr key={`${row.ts}-${idx}`}>
                    <td className="py-1 pr-2 font-mono text-slate-400">{row.ts}</td>
                    <td className="py-1 pr-2 truncate max-w-[180px]">{row.model || row.provider}</td>
                    <td className="py-1 pr-2">{row.n_messages}</td>
                    <td className="py-1 pr-2 text-amber-300">{row.redactions}</td>
                    <td className="py-1">{row.blocked ? <span className="text-rose-400">已封鎖</span> : <span className="text-emerald-400">已送出</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
