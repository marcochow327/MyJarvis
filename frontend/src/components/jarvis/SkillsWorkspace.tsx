import { useCallback, useEffect, useMemo, useState } from 'react';
import { CheckCircle2, Play, RefreshCw, Search, ShieldAlert, ShieldCheck, Sparkles, Terminal } from 'lucide-react';
import { jarvisFetch } from './apiClient';
import type { HoloVisual, PrivacyMode, SkillInputProperty, SkillManifestItem, SkillRunResponse } from './types';

interface SkillsWorkspaceProps {
  privacyMode: PrivacyMode;
  onSendResultToChat?: (summary: string) => void;
  onProjectVisual?: (visual: HoloVisual) => void;
}

export function extractVisualFromSkillResult(res: SkillRunResponse | null): HoloVisual | null {
  if (!res?.ok || !res.structured || typeof res.structured !== 'object') return null;
  const s = res.structured as Record<string, unknown>;
  const glbPath = typeof s.glb_path === 'string' ? s.glb_path.trim() : '';
  if (glbPath && /\.(glb|gltf)$/i.test(glbPath)) {
    const prev = [s.eyelevel_path, s.minimap_path, s.preview_path, s.render_path].find(
      (v): v is string => typeof v === 'string' && v.trim().length > 0,
    );
    return {
      kind: 'model3d',
      title: `3D 模型預覽 · ${res.skill}`,
      glb_url: `/api/jarvis/media/file?path=${encodeURIComponent(glbPath)}`,
      preview_src: prev ? `/api/jarvis/media/file?path=${encodeURIComponent(prev)}` : undefined,
      file_path: glbPath,
      skill: res.skill,
      engine: typeof s.engine === 'string' ? s.engine : undefined,
    };
  }
  for (const key of ['image_path', 'output_path', 'render_path', 'minimap_path', 'preview_path']) {
    const imgPath = typeof s[key] === 'string' ? (s[key] as string).trim() : '';
    if (imgPath && /\.(png|jpe?g|webp)$/i.test(imgPath)) {
      return {
        kind: 'image',
        title: `本機生成圖像 · ${res.skill}`,
        src: `/api/jarvis/media/file?path=${encodeURIComponent(imgPath)}`,
        file_path: imgPath,
        skill: res.skill,
      };
    }
  }
  return null;
}

type SafetyFilter = 'all' | 'offline' | 'read_only' | 'reversible' | 'approval_gated';
export type SkillCategory = 'all' | '3d' | 'image' | 'video' | 'docs' | 'system' | 'dev';

export const SKILL_CATEGORIES: [SkillCategory, string][] = [
  ['all', '全部'],
  ['3d', '3D / MapBible'],
  ['image', 'Image / LoRA'],
  ['video', 'Video / Brag'],
  ['docs', 'Docs / 記憶'],
  ['system', 'System / GPU'],
  ['dev', 'Dev / Code'],
];

export function classifySkillCategory(skill: SkillManifestItem): Exclude<SkillCategory, 'all'> {
  const hay = `${skill.name} ${skill.tags.join(' ')}`.toLowerCase();
  if (/(^|[\s_-])(3d|blender|glb|mapbible|biome|character|rig|lod|game-map)([\s_-]|$)/.test(hay)) return '3d';
  if (/(^|[\s_-])(video|ffmpeg|brag|launch|animate)([\s_-]|$)/.test(hay)) return 'video';
  if (/(^|[\s_-])(image|texture|pbr|lora|media)([\s_-]|$)/.test(hay)) return 'image';
  if (/(^|[\s_-])(docs|doc|pdf|memory|search|notes|summarize|translate|knowledge|research|digest|meeting)([\s_-]|$)/.test(hay)) return 'docs';
  if (/(^|[\s_-])(git|code|lint|test|security|dependency|data|workspace)([\s_-]|$)/.test(hay)) return 'dev';
  return 'system';
}

const SAFETY_BADGE: Record<string, { label: string; cls: string }> = {
  read_only: { label: '唯讀', cls: 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300' },
  reversible: { label: '可還原', cls: 'border-cyan-500/40 bg-cyan-500/15 text-cyan-300' },
  approval_gated: { label: '需批核', cls: 'border-amber-500/45 bg-amber-500/15 text-amber-300' },
};

export function buildDefaultSkillInputs(skill: SkillManifestItem | null): Record<string, unknown> {
  if (!skill?.input_schema?.properties) return {};
  const defaults: Record<string, unknown> = {};
  for (const [key, prop] of Object.entries(skill.input_schema.properties)) {
    if (prop.default !== undefined) {
      defaults[key] = prop.default;
    } else if (prop.enum && prop.enum.length > 0) {
      defaults[key] = prop.enum[0];
    } else if (prop.type === 'boolean') {
      defaults[key] = false;
    } else if (prop.type === 'integer' || prop.type === 'number') {
      defaults[key] = prop.minimum ?? 0;
    } else if (prop.type === 'object') {
      defaults[key] = {};
    } else if (prop.type === 'array') {
      defaults[key] = [];
    } else {
      defaults[key] = '';
    }
  }
  return defaults;
}

export function filterSkills(
  skills: SkillManifestItem[],
  query: string,
  safetyFilter: SafetyFilter,
  category: SkillCategory = 'all',
): SkillManifestItem[] {
  const q = query.trim().toLowerCase();
  return skills.filter((s) => {
    if (category !== 'all' && classifySkillCategory(s) !== category) return false;
    if (safetyFilter === 'offline' && !s.offline_ready) return false;
    if (
      (safetyFilter === 'read_only' || safetyFilter === 'reversible' || safetyFilter === 'approval_gated') &&
      s.safety_level !== safetyFilter
    ) {
      return false;
    }
    if (!q) return true;
    const hay = `${s.name} ${s.description} ${s.tags.join(' ')}`.toLowerCase();
    return hay.includes(q);
  });
}

export function SkillsWorkspace({ privacyMode, onSendResultToChat, onProjectVisual }: SkillsWorkspaceProps) {
  const [skills, setSkills] = useState<SkillManifestItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState('');
  const [query, setQuery] = useState('');
  const [category, setCategory] = useState<SkillCategory>('all');
  const [safetyFilter, setSafetyFilter] = useState<SafetyFilter>('all');
  const [selectedName, setSelectedName] = useState<string>('');
  const [formValues, setFormValues] = useState<Record<string, unknown>>({});
  const [rawJsonInput, setRawJsonInput] = useState('{}');
  const [useRawJson, setUseRawJson] = useState(false);
  const [localOnly, setLocalOnly] = useState(privacyMode === 'strict');
  const [approved, setApproved] = useState(false);
  const [running, setRunning] = useState(false);
  const [runResult, setRunResult] = useState<SkillRunResponse | null>(null);
  const [autoGoal, setAutoGoal] = useState('');
  const [autoBusy, setAutoBusy] = useState(false);
  const [autoResult, setAutoResult] = useState<Record<string, unknown> | null>(null);

  const runVisual = useMemo(() => extractVisualFromSkillResult(runResult), [runResult]);

  const handleAutonomy = async (mode: 'plan' | 'run') => {
    const g = autoGoal.trim();
    if (!g) return;
    setAutoBusy(true);
    setAutoResult(null);
    try {
      const r = await jarvisFetch(`/api/jarvis/autonomy/${mode}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ goal: g, approved: mode === 'run' }),
      });
      const d = await r.json().catch(() => ({}));
      setAutoResult(d);
    } catch (e) {
      setAutoResult({ ok: false, error: e instanceof Error ? e.message : String(e) });
    } finally {
      setAutoBusy(false);
    }
  };

  useEffect(() => {
    if (privacyMode === 'strict') setLocalOnly(true);
  }, [privacyMode]);

  const loadSkills = useCallback(async () => {
    setLoading(true);
    setLoadError('');
    try {
      const r = await jarvisFetch('/api/jarvis/skills');
      if (!r.ok) {
        setLoadError(`無法載入技能清單（HTTP ${r.status}）`);
        return;
      }
      const d = await r.json();
      const list: SkillManifestItem[] = Array.isArray(d.skills) ? d.skills : [];
      setSkills(list);
      if (list.length > 0 && !list.some((s) => s.name === selectedName)) {
        setSelectedName(list[0].name);
      }
    } catch (e) {
      setLoadError(e instanceof Error ? e.message : '載入技能失敗');
    } finally {
      setLoading(false);
    }
  }, [selectedName]);

  useEffect(() => {
    void loadSkills();
  }, [loadSkills]);

  const categoryCounts = useMemo(() => {
    const counts: Record<SkillCategory, number> = {
      all: skills.length,
      '3d': 0,
      image: 0,
      video: 0,
      docs: 0,
      system: 0,
      dev: 0,
    };
    for (const s of skills) {
      counts[classifySkillCategory(s)] += 1;
    }
    return counts;
  }, [skills]);

  const filtered = useMemo(
    () => filterSkills(skills, query, safetyFilter, category),
    [skills, query, safetyFilter, category],
  );
  const selectedSkill = useMemo(
    () => skills.find((s) => s.name === selectedName) ?? filtered[0] ?? null,
    [skills, selectedName, filtered],
  );

  useEffect(() => {
    if (!selectedSkill) return;
    const defaults = buildDefaultSkillInputs(selectedSkill);
    setFormValues(defaults);
    setRawJsonInput(JSON.stringify(defaults, null, 2));
    setUseRawJson(!selectedSkill.input_schema?.properties || Object.keys(selectedSkill.input_schema.properties).length === 0);
    setApproved(false);
    setRunResult(null);
  }, [selectedSkill?.name]); // eslint-disable-line react-hooks/exhaustive-deps

  const handleRun = async () => {
    if (!selectedSkill) return;
    let inputs: Record<string, unknown> = formValues;
    if (useRawJson) {
      try {
        const parsed = JSON.parse(rawJsonInput || '{}');
        if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
          setRunResult({ ok: false, skill: selectedSkill.name, error_code: 'invalid_json', error: 'JSON 輸入必須是物件 {}' });
          return;
        }
        inputs = parsed;
      } catch (e) {
        setRunResult({
          ok: false,
          skill: selectedSkill.name,
          error_code: 'invalid_json',
          error: `JSON 格式錯誤：${e instanceof Error ? e.message : String(e)}`,
        });
        return;
      }
    }

    setRunning(true);
    setRunResult(null);
    try {
      const r = await jarvisFetch(`/api/jarvis/skills/${encodeURIComponent(selectedSkill.name)}/run`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          inputs,
          local_only: localOnly,
          approved,
        }),
      });
      const data = (await r.json().catch(() => ({}))) as SkillRunResponse;
      if (!r.ok && data.ok !== false) {
        setRunResult({ ok: false, skill: selectedSkill.name, error: `HTTP ${r.status}` });
      } else {
        setRunResult(data);
      }
    } catch (e) {
      setRunResult({
        ok: false,
        skill: selectedSkill.name,
        error: e instanceof Error ? e.message : '執行技能失敗',
      });
    } finally {
      setRunning(false);
    }
  };

  const schemaProps: [string, SkillInputProperty][] = selectedSkill?.input_schema?.properties
    ? Object.entries(selectedSkill.input_schema.properties)
    : [];
  const requiredFields = new Set(selectedSkill?.input_schema?.required ?? []);

  return (
    <div className="flex h-full flex-col gap-3 overflow-hidden rounded-xl border border-cyan-500/25 bg-slate-950/80 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="flex items-center gap-2 text-base font-bold text-cyan-200">
            <Sparkles className="h-4 w-4 text-cyan-400" />
            Agent / 技能呼叫中心（{skills.length} 個已整合技能）
          </h2>
          <p className="text-xs text-slate-400">直接檢視並呼叫 MyJarvis 本機與內建技能，支援純本機離線鎖定與批核門檻。</p>
        </div>
        <button
          type="button"
          onClick={() => void loadSkills()}
          disabled={loading}
          className="flex items-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-3 py-1.5 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/25 disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          重新整理
        </button>
      </div>

      {loadError && (
        <div className="rounded-lg border border-rose-500/50 bg-rose-950/50 px-3 py-2 text-xs text-rose-200">
          {loadError}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-1.5 border-b border-slate-800/80 pb-2">
        {SKILL_CATEGORIES.map(([id, label]) => (
          <button
            key={id}
            type="button"
            onClick={() => setCategory(id)}
            className={`rounded-lg border px-2.5 py-1 text-xs font-semibold transition ${
              category === id
                ? 'border-cyan-400 bg-cyan-500/20 text-cyan-100'
                : 'border-slate-800 bg-slate-900/70 text-slate-400 hover:text-slate-200'
            }`}
          >
            {label} ({categoryCounts[id]})
          </button>
        ))}
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-[200px] flex-1">
          <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="搜尋技能名稱、描述或標籤..."
            className="w-full rounded-lg border border-slate-700 bg-slate-900 py-1.5 pl-8 pr-3 text-xs text-slate-100 outline-none focus:border-cyan-500"
          />
        </div>
        {(
          [
            ['all', '全部'],
            ['offline', '本機離線'],
            ['read_only', '唯讀'],
            ['reversible', '可還原'],
            ['approval_gated', '需批核'],
          ] as [SafetyFilter, string][]
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            onClick={() => setSafetyFilter(id)}
            className={`rounded-lg border px-2.5 py-1 text-xs font-medium transition ${
              safetyFilter === id
                ? 'border-cyan-400 bg-cyan-500/20 text-cyan-100'
                : 'border-slate-800 bg-slate-900/70 text-slate-400 hover:text-slate-200'
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      <div className="grid min-h-0 flex-1 grid-cols-12 gap-3">
        {/* 左欄：技能清單 */}
        <div className="col-span-5 flex min-h-0 flex-col gap-1.5 overflow-y-auto pr-1">
          {filtered.length === 0 && (
            <div className="rounded-lg border border-slate-800 bg-slate-900/50 p-4 text-center text-xs text-slate-500">
              沒有符合條件的技能
            </div>
          )}
          {filtered.map((s) => {
            const active = selectedSkill?.name === s.name;
            const badge = SAFETY_BADGE[s.safety_level] ?? { label: s.safety_level, cls: 'border-slate-600 text-slate-300' };
            return (
              <button
                key={s.name}
                type="button"
                onClick={() => setSelectedName(s.name)}
                className={`flex flex-col gap-1 rounded-xl border p-2.5 text-left transition ${
                  active
                    ? 'border-cyan-400/70 bg-cyan-500/15'
                    : 'border-slate-800 bg-slate-900/70 hover:border-slate-700'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="jarvis-font-mono truncate text-xs font-bold text-slate-100">{s.name}</span>
                  <div className="flex shrink-0 items-center gap-1">
                    {s.offline_ready && (
                      <span className="rounded border border-sky-500/40 bg-sky-500/15 px-1.5 py-0.5 text-[10px] text-sky-300">
                        離線
                      </span>
                    )}
                    <span className={`rounded border px-1.5 py-0.5 text-[10px] ${badge.cls}`}>{badge.label}</span>
                  </div>
                </div>
                <p className="line-clamp-2 text-[11px] text-slate-400">{s.description}</p>
              </button>
            );
          })}
        </div>

        {/* 右欄：技能參數與執行結果 */}
        <div className="col-span-7 flex min-h-0 flex-col gap-3 overflow-y-auto rounded-xl border border-slate-800 bg-slate-900/60 p-3.5">
          {!selectedSkill ? (
            <div className="m-auto text-xs text-slate-500">請從左側選擇一個技能</div>
          ) : (
            <>
              <div className="border-b border-slate-800 pb-2.5">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="jarvis-font-mono text-sm font-bold text-cyan-200">{selectedSkill.name}</h3>
                  <span className="jarvis-font-mono text-[10px] text-slate-400">
                    v{selectedSkill.version} · timeout {selectedSkill.timeout_seconds}s
                  </span>
                </div>
                <p className="mt-1 text-xs text-slate-300">{selectedSkill.description}</p>
                {selectedSkill.tags.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1">
                    {selectedSkill.tags.map((t) => (
                      <span key={t} className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-300">
                        #{t}
                      </span>
                    ))}
                  </div>
                )}
              </div>

              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-slate-200">輸入參數</span>
                {schemaProps.length > 0 && (
                  <button
                    type="button"
                    onClick={() => {
                      if (!useRawJson) setRawJsonInput(JSON.stringify(formValues, null, 2));
                      setUseRawJson((v) => !v);
                    }}
                    className="text-[11px] text-cyan-300 hover:underline"
                  >
                    {useRawJson ? '切換表單模式' : '切換 JSON 模式'}
                  </button>
                )}
              </div>

              {useRawJson ? (
                <textarea
                  value={rawJsonInput}
                  onChange={(e) => setRawJsonInput(e.target.value)}
                  rows={5}
                  className="jarvis-font-mono w-full rounded-lg border border-slate-700 bg-slate-950 p-2.5 text-xs text-slate-100 outline-none focus:border-cyan-500"
                />
              ) : (
                <div className="space-y-2.5">
                  {schemaProps.map(([key, prop]) => {
                    const val = formValues[key];
                    const isReq = requiredFields.has(key);
                    return (
                      <div key={key} className="space-y-1">
                        <label className="flex items-center gap-1.5 text-xs font-medium text-slate-200">
                          <span className="jarvis-font-mono">{key}</span>
                          {isReq && <span className="text-rose-400">*</span>}
                          {prop.description && <span className="text-[11px] text-slate-400">— {prop.description}</span>}
                        </label>
                        {prop.enum && prop.enum.length > 0 ? (
                          <select
                            value={String(val ?? prop.enum[0])}
                            onChange={(e) => setFormValues((prev) => ({ ...prev, [key]: e.target.value }))}
                            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100 outline-none focus:border-cyan-500"
                          >
                            {prop.enum.map((opt) => (
                              <option key={opt} value={opt}>{opt}</option>
                            ))}
                          </select>
                        ) : prop.type === 'boolean' ? (
                          <label className="flex items-center gap-2 text-xs text-slate-300">
                            <input
                              type="checkbox"
                              checked={Boolean(val)}
                              onChange={(e) => setFormValues((prev) => ({ ...prev, [key]: e.target.checked }))}
                            />
                            啟用
                          </label>
                        ) : prop.type === 'integer' || prop.type === 'number' ? (
                          <input
                            type="number"
                            value={Number(val ?? 0)}
                            onChange={(e) => setFormValues((prev) => ({ ...prev, [key]: Number(e.target.value) }))}
                            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100 outline-none focus:border-cyan-500"
                          />
                        ) : prop.type === 'object' || prop.type === 'array' ? (
                          <textarea
                            rows={3}
                            value={typeof val === 'string' ? val : JSON.stringify(val ?? (prop.type === 'array' ? [] : {}), null, 2)}
                            onChange={(e) => {
                              try {
                                const parsed = JSON.parse(e.target.value);
                                setFormValues((prev) => ({ ...prev, [key]: parsed }));
                              } catch {
                                setFormValues((prev) => ({ ...prev, [key]: e.target.value }));
                              }
                            }}
                            className="jarvis-font-mono w-full rounded-lg border border-slate-700 bg-slate-950 p-2 text-xs text-slate-100 outline-none focus:border-cyan-500"
                          />
                        ) : (
                          <input
                            type="text"
                            value={String(val ?? '')}
                            onChange={(e) => setFormValues((prev) => ({ ...prev, [key]: e.target.value }))}
                            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100 outline-none focus:border-cyan-500"
                          />
                        )}
                      </div>
                    );
                  })}
                </div>
              )}

              <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-2 text-xs">
                <label className="flex items-center gap-2 text-slate-300">
                  <input
                    type="checkbox"
                    checked={localOnly}
                    disabled={privacyMode === 'strict'}
                    onChange={(e) => setLocalOnly(e.target.checked)}
                  />
                  <span>純本機模式 (local_only)</span>
                </label>
                {selectedSkill.safety_level === 'approval_gated' && (
                  <label className="flex items-center gap-2 text-amber-300">
                    <input
                      type="checkbox"
                      checked={approved}
                      onChange={(e) => setApproved(e.target.checked)}
                    />
                    <ShieldAlert className="h-3.5 w-3.5" />
                    <span>我已確認並批核此操作</span>
                  </label>
                )}
              </div>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={running || (selectedSkill.safety_level === 'approval_gated' && !approved)}
                  onClick={() => void handleRun()}
                  className="flex items-center gap-1.5 rounded-lg bg-cyan-500 px-3.5 py-2 text-xs font-bold text-slate-950 hover:bg-cyan-400 disabled:opacity-40"
                >
                  <Play className="h-3.5 w-3.5" />
                  {running ? '執行中...' : '執行技能'}
                </button>
                {runResult?.ok && runResult.content && onSendResultToChat && (
                  <button
                    type="button"
                    onClick={() => onSendResultToChat(`請根據技能「${runResult.skill}」的輸出幫我總結：\n${runResult.content}`)}
                    className="rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-3 py-2 text-xs text-cyan-200 hover:bg-cyan-500/20"
                  >
                    送至對話總結
                  </button>
                )}
                {runVisual && onProjectVisual && (
                  <button
                    type="button"
                    onClick={() => onProjectVisual(runVisual)}
                    className="rounded-lg border border-violet-500/45 bg-violet-500/15 px-3 py-2 text-xs font-semibold text-violet-200 hover:bg-violet-500/25"
                  >
                    投影至全息區
                  </button>
                )}
              </div>

              {runResult && (
                <div
                  className={`space-y-2 rounded-xl border p-3 text-xs ${
                    runResult.ok
                      ? 'border-emerald-500/40 bg-emerald-950/20'
                      : 'border-rose-500/45 bg-rose-950/30'
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="flex items-center gap-1.5 font-semibold">
                      {runResult.ok ? (
                        <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                      ) : (
                        <ShieldCheck className="h-4 w-4 text-rose-400" />
                      )}
                      {runResult.ok ? '執行成功' : `執行失敗${runResult.error_code ? ` (${runResult.error_code})` : ''}`}
                    </span>
                    {typeof runResult.elapsed_ms === 'number' && (
                      <span className="jarvis-font-mono text-[10px] text-slate-400">{Math.round(runResult.elapsed_ms)} ms</span>
                    )}
                  </div>
                  {runResult.content && (
                    <pre className="whitespace-pre-wrap break-words rounded border border-slate-800 bg-slate-950/80 p-2 text-slate-100">
                      {runResult.content}
                    </pre>
                  )}
                  {runResult.error && (
                    <div className="text-rose-200">{runResult.error}</div>
                  )}
                  {runResult.structured !== undefined && runResult.structured !== null && (
                    <details className="rounded border border-slate-800 bg-slate-950/70 p-2">
                      <summary className="flex cursor-pointer items-center gap-1.5 text-[11px] text-cyan-300">
                        <Terminal className="h-3 w-3" />
                        檢視結構化輸出 (JSON)
                      </summary>
                      <pre className="jarvis-font-mono mt-2 max-h-56 overflow-auto text-[11px] text-slate-300">
                        {JSON.stringify(runResult.structured, null, 2)}
                      </pre>
                    </details>
                  )}
                </div>
              )}
            </>
          )}
        </div>
      </div>

      <details className="rounded-xl border border-slate-800 bg-slate-900/60 px-3 py-2 text-xs">
        <summary className="cursor-pointer select-none font-semibold text-cyan-300">
          離線多步驟任務規劃（Agentic Plan → Run）
        </summary>
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <input
            type="text"
            value={autoGoal}
            onChange={(e) => setAutoGoal(e.target.value)}
            placeholder="輸入多步驟目標（例如：建立角色 glb 並檢查骨骼）..."
            className="min-w-[240px] flex-1 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100 outline-none focus:border-cyan-500"
          />
          <button
            type="button"
            disabled={autoBusy || !autoGoal.trim()}
            onClick={() => void handleAutonomy('plan')}
            className="rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-2.5 py-1.5 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/25 disabled:opacity-40"
          >
            預覽計劃
          </button>
          <button
            type="button"
            disabled={autoBusy || !autoGoal.trim()}
            onClick={() => void handleAutonomy('run')}
            className="rounded-lg bg-cyan-500 px-2.5 py-1.5 text-xs font-bold text-slate-950 hover:bg-cyan-400 disabled:opacity-40"
          >
            執行工作流
          </button>
        </div>
        {autoResult && (
          <pre className="jarvis-font-mono mt-2 max-h-36 overflow-auto rounded border border-slate-800 bg-slate-950/80 p-2 text-[11px] text-slate-300">
            {JSON.stringify(autoResult, null, 2)}
          </pre>
        )}
      </details>
    </div>
  );
}
