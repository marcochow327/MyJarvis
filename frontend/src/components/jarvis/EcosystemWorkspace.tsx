import { useCallback, useEffect, useState } from 'react';
import { Clipboard, Code2, Puzzle, Smartphone } from 'lucide-react';
import { jarvisFetch } from './apiClient';

interface GitWorkspace {
  branch: string;
  changed: { state: string; path: string }[];
  diff: string;
  diff_truncated: boolean;
  recent_commits: string[];
}

interface IntegrationState {
  mcp: { available: boolean; detail?: string; tools: { name: string; description: string }[] } | null;
  phone: { paired: boolean } | null;
  selfDev: Record<string, unknown> | null;
  git: GitWorkspace | null;
  errors: string[];
}

const EMPTY: IntegrationState = { mcp: null, phone: null, selfDev: null, git: null, errors: [] };

export function EcosystemWorkspace({
  onSummarizeDiff,
  activeModelName,
  privacyMode,
}: {
  onSummarizeDiff: (prompt: string) => void;
  activeModelName: string;
  privacyMode: string;
}) {
  const [state, setState] = useState(EMPTY);
  const [copied, setCopied] = useState(false);

  const refresh = useCallback(async () => {
    const endpoints = [
      ['MCP', '/api/jarvis/integrations/mcp'],
      ['手機配對', '/v1/ultron/phone'],
      ['Self-dev', '/v1/ultron/selfdev'],
      ['Git', '/api/jarvis/workspace/git'],
    ] as const;
    const results = await Promise.all(endpoints.map(async ([label, url]) => {
      try {
        const response = await jarvisFetch(url);
        const body = await response.json();
        if (!response.ok) throw new Error(body.detail || `HTTP ${response.status}`);
        return { label, body, error: '' };
      } catch (cause) {
        return { label, body: null, error: `${label}：${cause instanceof Error ? cause.message : String(cause)}` };
      }
    }));
    setState({
      mcp: results[0].body,
      phone: results[1].body,
      selfDev: results[2].body,
      git: results[3].body,
      errors: results.flatMap((result) => result.error ? [result.error] : []),
    });
  }, []);

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => void refresh(), 15000);
    return () => window.clearInterval(timer);
  }, [refresh]);

  const copyDiff = async () => {
    if (!state.git?.diff) return;
    try {
      await navigator.clipboard.writeText(state.git.diff);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch (cause) {
      setState((current) => ({
        ...current,
        errors: [...current.errors, `複製 Git diff 失敗：${cause instanceof Error ? cause.message : String(cause)}`],
      }));
    }
  };

  const summarizeDiff = () => {
    const git = state.git;
    if (!git?.diff) return;
    const truncatedNotice = git.diff_truncated ? '\n（注意：以下 diff 已截斷）' : '';
    const prompt = `請檢視目前 Git 分支 ${git.branch} 的變更，提供簡短摘要及一個建議 commit message。只分析以下內容，不要執行修改：\n\n${git.diff}${truncatedNotice}`;
    if (window.confirm(`將 Git diff 傳送至「${activeModelName}」分析？私隱模式：${privacyMode}。若此模型連接雲端，程式碼可能會送往服務供應商。`)) {
      onSummarizeDiff(prompt);
    }
  };

  const jobState = typeof state.selfDev?.state === 'string' ? state.selfDev.state : '目前沒有自動開發工作';
  const jobRequest = typeof state.selfDev?.request === 'string' ? state.selfDev.request : '';

  return (
    <div className="flex h-full min-h-0 flex-col gap-3 overflow-y-auto rounded-xl border border-cyan-500/25 bg-slate-950/80 p-4">
      <header>
        <h2 className="text-base font-bold text-cyan-200">整合與程式碼工作區</h2>
        <p className="text-xs text-slate-400">本地唯讀 Git 檢視、MCP 工具狀態、手機配對及受審批的 Self-dev 狀態。</p>
      </header>
      {state.errors.length > 0 && (
        <div role="alert" className="space-y-1 rounded-lg border border-rose-500/40 bg-rose-950/30 p-2 text-xs text-rose-200">
          {state.errors.map((error) => <p key={error}>{error}</p>)}
        </div>
      )}
      <div className="grid gap-3 xl:grid-cols-2">
        <section className="rounded-xl border border-cyan-500/25 bg-slate-900/70 p-3">
          <h3 className="mb-2 flex items-center gap-2 font-semibold text-cyan-200"><Puzzle className="h-4 w-4" />MCP 工具</h3>
          {!state.mcp?.tools.length ? (
            <p className="text-xs text-slate-400">{state.mcp?.detail || (state.mcp?.available
              ? 'MCP 管理器就緒，但目前沒有已載入工具。請在 ~/.openjarvis/config.toml 設定 [tools.mcp]；Jarvis 不會自行啟動未信任的外部工具。'
              : '尚未發現已設定的 MCP 工具。請在 ~/.openjarvis/config.toml 設定 [tools.mcp]；Jarvis 不會自行啟動未信任的外部工具。')}</p>
          ) : (
            <ul className="max-h-40 space-y-2 overflow-y-auto">
              {state.mcp.tools.map((tool) => <li key={tool.name} className="rounded border border-slate-800 p-2 text-xs">
                <strong className="text-slate-100">{tool.name}</strong>
                <p className="mt-0.5 text-slate-400">{tool.description || '沒有描述'}</p>
              </li>)}
            </ul>
          )}
          <p className="mt-2 text-[11px] text-slate-500">只列出已載入工具；執行權限沿用 Agent 的既有安全政策。</p>
        </section>

        <section className="rounded-xl border border-sky-500/25 bg-slate-900/70 p-3">
          <h3 className="mb-2 flex items-center gap-2 font-semibold text-sky-200"><Smartphone className="h-4 w-4" />手機遙控</h3>
          <p className="text-xs text-slate-300">{state.phone?.paired ? '本機已有配對；遠端使用須經 Tailscale 及配對金鑰驗證。' : '尚未配對手機。可在 MyJarvis 手機頁完成配對設定。'}</p>
          <a href="/ultron" className="mt-2 inline-block text-xs text-sky-300 hover:text-sky-100">開啟手機連結設定</a>
        </section>

        <section className="rounded-xl border border-violet-500/25 bg-slate-900/70 p-3">
          <h3 className="mb-2 flex items-center gap-2 font-semibold text-violet-200"><Code2 className="h-4 w-4" />Self-dev 狀態</h3>
          <p className="text-xs text-slate-300">{jobState}</p>
          {jobRequest && <p className="mt-1 break-words text-xs text-slate-400">{jobRequest}</p>}
          {typeof state.selfDev?.branch === 'string' && <p className="mt-1 text-xs text-slate-400">工作分支：{state.selfDev.branch}</p>}
          <p className="mt-2 text-[11px] text-slate-500">工作區只讀；開始、確認執行及套用變更仍須透過對話明確操作。</p>
        </section>

        <section className="min-w-0 rounded-xl border border-emerald-500/25 bg-slate-900/70 p-3 xl:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="font-semibold text-emerald-200">Git 工作樹</h3>
              <p className="text-xs text-slate-400">分支：{state.git?.branch || '讀取中'}</p>
            </div>
            <div className="flex gap-2">
              <button type="button" disabled={!state.git?.diff} onClick={() => void copyDiff()} className="rounded border border-slate-700 px-2.5 py-1.5 text-xs text-slate-200 disabled:opacity-40">
                <Clipboard className="mr-1 inline h-3.5 w-3.5" />{copied ? '已複製 diff' : '複製 diff'}
              </button>
              <button type="button" disabled={!state.git?.diff || !activeModelName} onClick={summarizeDiff} className="rounded border border-emerald-500/40 px-2.5 py-1.5 text-xs text-emerald-200 disabled:opacity-40">
                摘要／草擬 commit
              </button>
            </div>
          </div>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {(state.git?.changed || []).map((file) => <code key={`${file.state}-${file.path}`} className="rounded bg-slate-950 px-2 py-1 text-[11px] text-slate-300">{file.state} {file.path}</code>)}
            {state.git && state.git.changed.length === 0 && <p className="text-xs text-slate-500">工作樹乾淨。</p>}
          </div>
          <pre className="mt-3 max-h-64 overflow-auto rounded bg-slate-950 p-3 text-[11px] text-slate-300">{state.git?.diff || '沒有已追蹤檔案的 diff。'}</pre>
          {state.git?.diff_truncated && <p className="mt-1 text-[11px] text-amber-300">Diff 超過 30,000 字元，已截斷；請複製 diff 前確認顯示內容。</p>}
          {!!state.git?.recent_commits.length && <p className="mt-2 text-[11px] text-slate-500">近期提交：{state.git.recent_commits.join(' · ')}</p>}
        </section>
      </div>
    </div>
  );
}
