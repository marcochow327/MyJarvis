import { useEffect, useMemo, useState } from 'react';
import { Clipboard, LoaderCircle, RotateCcw, Search } from 'lucide-react';
import { jarvisFetch } from './apiClient';
import type { ActionLogItem, ChatMessage } from './types';

interface Plan {
  plan_id: string;
  title: string;
  status: string;
  created_at?: string;
  steps: { step_id: string; state: string }[];
}

export function ActivityCenter({
  actions,
  messages,
  onRetry,
  onClear,
}: {
  actions: ActionLogItem[];
  messages: ChatMessage[];
  onRetry: (text: string) => void;
  onClear: () => void;
}) {
  const [query, setQuery] = useState('');
  const [plans, setPlans] = useState<Plan[]>([]);
  const [error, setError] = useState('');
  const [busyPlan, setBusyPlan] = useState('');
  const [copied, setCopied] = useState('');
  const [storageError, setStorageError] = useState('');

  const refreshPlans = async () => {
    const response = await jarvisFetch('/api/jarvis/plans');
    const body = await response.json();
    if (!response.ok) throw new Error(body.detail || '無法載入操作計劃');
    setPlans(body.plans || []);
  };

  useEffect(() => {
    void refreshPlans().catch((cause: unknown) => {
      setError(cause instanceof Error ? cause.message : String(cause));
    });
    void jarvisFetch('/api/jarvis/actions/log')
      .then(async (response) => {
        const body = await response.json();
        if (!response.ok) throw new Error(body.detail || '無法檢查操作紀錄儲存狀態');
        setStorageError(body.storage_error || '');
      })
      .catch((cause: unknown) => setError(cause instanceof Error ? cause.message : String(cause)));
  }, []);

  const term = query.trim().toLocaleLowerCase();
  const filteredActions = useMemo(
    () => actions.slice().reverse().filter((item) =>
      `${item.kind} ${item.title} ${item.status} ${item.detail}`.toLocaleLowerCase().includes(term),
    ),
    [actions, term],
  );
  const filteredPlans = plans.filter((plan) =>
    `${plan.title} ${plan.status}`.toLocaleLowerCase().includes(term),
  );
  const filteredMessages = messages.filter((message) => message.text.trim().length > 0 &&
    message.text.toLocaleLowerCase().includes(term),
  );

  const copy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(text);
      window.setTimeout(() => setCopied(''), 1500);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '複製失敗');
    }
  };

  const undo = async (planId: string) => {
    setBusyPlan(planId);
    setError('');
    try {
      const response = await jarvisFetch(`/api/jarvis/plans/${encodeURIComponent(planId)}/undo`, { method: 'POST' });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || '還原失敗');
      await refreshPlans();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusyPlan('');
    }
  };

  const clearHistory = async () => {
    if (!window.confirm('清除已保存的本機操作紀錄？檔案整理計劃及其還原能力不會被刪除。')) return;
    try {
      const response = await jarvisFetch('/api/jarvis/actions/log', { method: 'DELETE' });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || '清除操作紀錄失敗');
      onClear();
      setStorageError('');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    }
  };

  return (
    <section className="flex h-full min-h-0 flex-col gap-3 rounded-xl border border-cyan-500/25 bg-slate-950/80 p-4">
      <header>
        <h2 className="text-base font-bold text-cyan-200">操作活動與復原中心</h2>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-xs text-slate-400">搜尋本機操作紀錄、複製結果、重試提示，或還原已完成的檔案整理。</p>
          <button type="button" onClick={() => void clearHistory()} className="text-xs text-rose-300 hover:text-rose-100">清除操作紀錄</button>
        </div>
      </header>
      <label className="flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2">
        <Search className="h-4 w-4 text-slate-400" />
        <input
          aria-label="搜尋活動紀錄"
          value={query}
          onChange={(event) => setQuery(event.currentTarget.value)}
          placeholder="搜尋指令、結果或計劃..."
          className="min-w-0 flex-1 bg-transparent text-sm text-slate-100 outline-none"
        />
      </label>
      {error && <p role="alert" className="rounded border border-rose-500/40 bg-rose-950/40 p-2 text-xs text-rose-200">{error}</p>}
      {storageError && <p role="alert" className="rounded border border-amber-500/40 bg-amber-950/30 p-2 text-xs text-amber-200">操作紀錄未能保存：{storageError}</p>}
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto pr-1">
        <section>
          <h3 className="mb-2 text-xs font-semibold tracking-wide text-cyan-300">本機操作紀錄 · {filteredActions.length}</h3>
          <div className="space-y-2">
            {filteredActions.map((item, index) => (
              <article key={`${item.ts}-${index}`} className="rounded-lg border border-slate-800 bg-slate-900/70 p-3 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <strong className="text-slate-100">{item.title}</strong>
                  <span className="text-slate-400">{item.ts} · {item.status}</span>
                </div>
                <p className="mt-1 break-words text-slate-300">{item.detail}</p>
                <button type="button" onClick={() => void copy(`${item.title}\n${item.detail}`)} className="mt-2 inline-flex items-center gap-1 text-cyan-300 hover:text-cyan-100">
                  <Clipboard className="h-3.5 w-3.5" />{copied === `${item.title}\n${item.detail}` ? '已複製' : '複製結果'}
                </button>
              </article>
            ))}
            {filteredActions.length === 0 && <p className="text-xs text-slate-500">沒有符合的操作紀錄。</p>}
          </div>
        </section>

        <section>
          <h3 className="mb-2 text-xs font-semibold tracking-wide text-amber-300">檔案整理計劃 · {filteredPlans.length}</h3>
          <div className="space-y-2">
            {filteredPlans.map((plan) => {
              const canUndo = ['done', 'aborted'].includes(plan.status) && plan.steps.some((step) => step.state === 'done');
              return (
                <article key={plan.plan_id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-900/70 p-3 text-xs">
                  <div>
                    <strong className="text-slate-100">{plan.title}</strong>
                    <p className="mt-1 text-slate-400">{plan.created_at || plan.plan_id} · {plan.status}</p>
                  </div>
                  {canUndo && (
                    <button type="button" disabled={!!busyPlan} onClick={() => void undo(plan.plan_id)} className="inline-flex items-center gap-1 rounded border border-amber-500/40 px-2.5 py-1.5 text-amber-200 hover:bg-amber-500/10 disabled:opacity-50">
                      {busyPlan === plan.plan_id ? <LoaderCircle className="h-3.5 w-3.5 animate-spin" /> : <RotateCcw className="h-3.5 w-3.5" />}
                      還原已完成步驟
                    </button>
                  )}
                </article>
              );
            })}
            {filteredPlans.length === 0 && <p className="text-xs text-slate-500">沒有符合的整理計劃。</p>}
          </div>
        </section>

        <section>
          <h3 className="mb-2 text-xs font-semibold tracking-wide text-violet-300">本次對話 · {filteredMessages.length}</h3>
          <div className="space-y-2">
            {filteredMessages.slice(-30).reverse().map((message) => (
              <article key={message.id} className="rounded-lg border border-slate-800 bg-slate-900/70 p-3 text-xs">
                <div className="mb-1 font-semibold text-slate-300">{message.role === 'user' ? '你' : 'Jarvis'}{message.model ? ` · ${message.model}` : ''}</div>
                <p className="whitespace-pre-wrap break-words text-slate-200">{message.text}</p>
                {message.role === 'user' && (
                  <button type="button" onClick={() => onRetry(message.text)} className="mt-2 text-violet-300 hover:text-violet-100">重試此指令</button>
                )}
              </article>
            ))}
            {filteredMessages.length === 0 && <p className="text-xs text-slate-500">沒有符合的對話。對話只保留於目前工作階段。</p>}
          </div>
        </section>
      </div>
    </section>
  );
}
