import { useCallback, useEffect, useRef, useState } from 'react';
import { FolderLock, Globe, Mic, Plus, RefreshCw, Settings, Trash2, Volume2 } from 'lucide-react';
import { AutoRoutePanel } from './AutoRoutePanel';
import { jarvisFetch } from './apiClient';
import { KnowledgePanel } from './KnowledgePanel';
import { MemoryPanel } from './MemoryPanel';
import { PrivacyPanel } from './PrivacyPanel';
import { ProtonVpnPanel } from './ProtonVpnPanel';
import { RoutinesPanel } from './RoutinesPanel';
import type { LocalModelItem, PrivacyMode, TTSStatus } from './types';

export interface FolderRule {
  path: string;
  access: 'read' | 'write' | 'deny';
}

export interface CloudProviderItem {
  id: string;
  name: string;
  base_url: string;
  model: string;
  key_env: string;
  enabled: boolean;
  has_key: boolean;
}

interface SettingsModalProps {
  open: boolean;
  onClose: () => void;
  selectedMicId: string;
  onSelectMic: (deviceId: string, label: string) => void;
  ttsAutoPlay: boolean;
  ttsMuted: boolean;
  onToggleAutoPlay: () => void;
  onToggleMuted: () => void;
  ttsStatus: TTSStatus;
  ttsMode: 'auto' | 'edge_hk' | 'gemini_tts' | 'cosyvoice' | 'sapi_hk';
  onSelectTtsMode: (mode: 'auto' | 'edge_hk' | 'gemini_tts' | 'cosyvoice' | 'sapi_hk') => void;
  ttsEdgeVoice: string;
  ttsGeminiVoice: string;
  ttsSapiVoice: string;
  onSelectEdgeVoice: (voice: string) => void;
  onSelectGeminiVoice: (voice: string) => void;
  onSelectSapiVoice: (voice: string) => void;
  onTestCantoneseTTS: () => void;
  webSearchEnabled: boolean;
  onToggleWebSearch: () => void;
  folderRules: FolderRule[];
  onSaveFolderRules: (rules: FolderRule[]) => void;
  cloudProviders: CloudProviderItem[];
  onSaveCloudProvider: (id: string, patch: { model?: string; api_key?: string; enabled?: boolean }) => Promise<void>;
  activeModelId?: string;
  onSetDefaultCloudProvider?: (id: string) => Promise<void>;
  webBridgeStatus: { extension_connected: boolean; providers_online: string[]; tabs?: { provider: string; title: string }[] };
  initialTab?: TabId;
  continuousMode?: boolean;
  onToggleContinuous?: () => void;
  bargeIn?: boolean;
  onToggleBargeIn?: () => void;
  vadSensitivity?: number;
  onChangeVadSensitivity?: (v: number) => void;
  models?: LocalModelItem[];
  onPrivacyChanged?: (m: PrivacyMode) => void;
  wakeWordEnabled?: boolean;
  onToggleWakeWord?: () => void;
  kwsStrictMode?: boolean;
  onToggleKwsStrictMode?: () => void;
  knowledgeRagEnabled?: boolean;
  onToggleKnowledgeRag?: () => void;
  chromeBridgeDir?: string;
}

type TabId = 'audio' | 'cloud' | 'search' | 'folders' | 'knowledge' | 'privacy' | 'memory' | 'routines';

export function SettingsModal({
  open,
  onClose,
  selectedMicId,
  onSelectMic,
  ttsAutoPlay,
  ttsMuted,
  onToggleAutoPlay,
  onToggleMuted,
  ttsStatus,
  ttsMode,
  onSelectTtsMode,
  ttsEdgeVoice,
  ttsGeminiVoice,
  ttsSapiVoice,
  onSelectEdgeVoice,
  onSelectGeminiVoice,
  onSelectSapiVoice,
  onTestCantoneseTTS,
  webSearchEnabled,
  onToggleWebSearch,
  folderRules,
  onSaveFolderRules,
  cloudProviders,
  onSaveCloudProvider,
  activeModelId,
  onSetDefaultCloudProvider,
  webBridgeStatus,
  initialTab,
  continuousMode = false,
  onToggleContinuous,
  bargeIn = true,
  onToggleBargeIn,
  vadSensitivity = 0.5,
  onChangeVadSensitivity,
  models = [],
  onPrivacyChanged,
  wakeWordEnabled = true,
  onToggleWakeWord,
  kwsStrictMode = false,
  onToggleKwsStrictMode,
  knowledgeRagEnabled = true,
  onToggleKnowledgeRag,
  chromeBridgeDir = '',
}: SettingsModalProps) {
  const [tab, setTab] = useState<TabId>('audio');
  const [copiedPath, setCopiedPath] = useState(false);
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]);
  const [testingMic, setTestingMic] = useState(false);
  const [micLevel, setMicLevel] = useState(0);
  const testCleanupRef = useRef<(() => void) | null>(null);

  const [newPath, setNewPath] = useState('');
  const [newAccess, setNewAccess] = useState<'read' | 'write' | 'deny'>('read');
  const [searchTestResult, setSearchTestResult] = useState('');
  const [keyDrafts, setKeyDrafts] = useState<Record<string, string>>({});
  const [modelDrafts, setModelDrafts] = useState<Record<string, string>>({});
  const [vpnStatus, setVpnStatus] = useState<{
    provider: string;
    enabled: boolean;
    region: string;
    installed: boolean;
    running: boolean;
  } | null>(null);
  const [vpnActionResult, setVpnActionResult] = useState('');

  const refreshVpnStatus = useCallback(async () => {
    try {
      const r = await jarvisFetch('/api/jarvis/vpn/status');
      if (r.ok) setVpnStatus(await r.json());
    } catch {
      setVpnStatus(null);
    }
  }, []);

  useEffect(() => {
    if (open && tab === 'cloud') void refreshVpnStatus();
  }, [open, tab, refreshVpnStatus]);

  const scanDevices = useCallback(async (requestPerm = false) => {
    try {
      if (requestPerm) {
        const s = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
        s.getTracks().forEach((t) => t.stop());
      }
      const all = await navigator.mediaDevices.enumerateDevices();
      setDevices(all.filter((d) => d.kind === 'audioinput'));
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    if (open) {
      if (initialTab) setTab(initialTab);
      void scanDevices(false);
    } else {
      testCleanupRef.current?.();
      testCleanupRef.current = null;
      setTestingMic(false);
      setMicLevel(0);
    }
  }, [open, initialTab, scanDevices]);

  const toggleMicTest = useCallback(async () => {
    if (testingMic) {
      testCleanupRef.current?.();
      testCleanupRef.current = null;
      setTestingMic(false);
      setMicLevel(0);
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: selectedMicId ? { deviceId: { exact: selectedMicId } } : true,
        video: false,
      });
      const ctx = new AudioContext();
      const src = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      src.connect(analyser);
      const data = new Uint8Array(analyser.frequencyBinCount);
      let raf = 0;
      const tick = () => {
        raf = requestAnimationFrame(tick);
        analyser.getByteTimeDomainData(data);
        let max = 0;
        for (let i = 0; i < data.length; i++) {
          const v = Math.abs(data[i] - 128) / 128;
          if (v > max) max = v;
        }
        setMicLevel(Math.min(100, Math.round(max * 180)));
      };
      tick();
      testCleanupRef.current = () => {
        cancelAnimationFrame(raf);
        stream.getTracks().forEach((t) => t.stop());
        void ctx.close();
      };
      setTestingMic(true);
    } catch {
      setTestingMic(false);
    }
  }, [selectedMicId, testingMic]);

  const runSearchTest = async () => {
    setSearchTestResult('測試上網搜尋中...');
    try {
      const r = await jarvisFetch('/api/jarvis/web-search/test', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query: '香港今日天氣' }),
      });
      const d = await r.json();
      if (!r.ok) throw new Error(d.detail || '搜尋失敗');
      const first = d.results?.[0];
      setSearchTestResult(first ? `成功：${first.title}` : '成功連線，但無結果');
    } catch (e) {
      setSearchTestResult(`失敗：${e instanceof Error ? e.message : String(e)}`);
    }
  };

  if (!open) return null;

  const tabs: { id: TabId; label: string }[] = [
    { id: 'audio', label: '音訊與語音' },
    { id: 'cloud', label: '網上模型與省算力' },
    { id: 'search', label: '上網搜尋' },
    { id: 'folders', label: '本機資料夾權限' },
    { id: 'knowledge', label: '本機知識庫' },
    { id: 'privacy', label: '私隱與安全' },
    { id: 'memory', label: '長期記憶' },
    { id: 'routines', label: '例行任務' },
  ];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4">
      <div className="flex max-h-[90vh] w-full max-w-5xl flex-col rounded-2xl border border-cyan-500/40 bg-slate-950 p-6 shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-800 pb-3">
          <div className="flex items-center gap-2 text-cyan-200">
            <Settings className="h-5 w-5" />
            <h3 className="text-base font-bold">Jarvis 系統設定（自動保存）</h3>
          </div>
          <button type="button" onClick={onClose} className="text-xs text-slate-400 hover:text-white">
            關閉
          </button>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-2 border-b border-slate-800 pb-3">
          {tabs.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id)}
              className={`shrink-0 whitespace-nowrap rounded-lg px-3.5 py-2 text-xs font-semibold transition ${
                tab === t.id
                  ? 'border border-cyan-400/50 bg-cyan-500/20 text-cyan-200'
                  : 'text-slate-400 hover:bg-slate-900 hover:text-slate-200'
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        <div className="mt-4 min-h-0 flex-1 space-y-4 overflow-y-auto pr-1 text-xs">
          {tab === 'audio' && (
            <>
              <div className="space-y-2 rounded-xl border border-slate-800 bg-slate-900/70 p-3.5">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-1.5 font-semibold text-cyan-300">
                    <Mic className="h-4 w-4" />
                    <span>麥克風輸入裝置</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => void scanDevices(true)}
                    className="flex items-center gap-1 rounded border border-slate-700 bg-slate-800 px-2 py-1 text-[11px] text-slate-200 hover:bg-slate-700"
                  >
                    <RefreshCw className="h-3 w-3" />
                    授權並重新掃描
                  </button>
                </div>

                <select
                  aria-label="選擇麥克風輸入裝置"
                  value={selectedMicId}
                  onChange={(e) => {
                    const id = e.target.value;
                    const found = devices.find((d) => d.deviceId === id);
                    onSelectMic(id, found?.label || '系統預設麥克風');
                  }}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100 outline-none focus:border-cyan-500"
                >
                  <option value="">系統預設麥克風</option>
                  {devices.map((d, idx) => (
                    <option key={d.deviceId || idx} value={d.deviceId}>
                      {d.label || `麥克風裝置 ${idx + 1} (${d.deviceId.slice(0, 8)})`}
                    </option>
                  ))}
                </select>

                <div className="flex items-center gap-2 pt-1">
                  <button
                    type="button"
                    onClick={() => void toggleMicTest()}
                    className="rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-3 py-1.5 text-[11px] font-medium text-cyan-200 hover:bg-cyan-500/25"
                  >
                    {testingMic ? '停止測試音量' : '測試麥克風音量'}
                  </button>
                  <div className="h-2 flex-1 overflow-hidden rounded-full bg-slate-800">
                    <div className="h-full bg-emerald-400 transition-all duration-75" style={{ width: `${micLevel}%` }} />
                  </div>
                  <span className="w-8 text-right text-[11px] text-slate-400">{micLevel}%</span>
                </div>
              </div>

              <div className="space-y-3 rounded-xl border border-slate-800 bg-slate-900/70 p-3.5">
                <div className="flex items-center gap-1.5 font-semibold text-emerald-300">
                  <Volume2 className="h-4 w-4" />
                  <span>廣東話語音回饋（RTX 3060 GPU / 本機即時粵語）</span>
                </div>
                <div className="space-y-1">
                  <label className="text-[11px] text-slate-400">語音引擎模式</label>
                  <select
                    value={ttsMode}
                    onChange={(e) => onSelectTtsMode(e.target.value as 'auto' | 'edge_hk' | 'gemini_tts' | 'cosyvoice' | 'sapi_hk')}
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-100 outline-none focus:border-emerald-500"
                  >
                    <option value="sapi_hk">1. Windows 本機即時粵語（預設・最快 · 0 VRAM · 全離線）</option>
                    <option value="gemini_tts">2. Gemini 3.8 Flash-Lite TTS（更自然粵語人設 · 0 VRAM）</option>
                    <option value="edge_hk">3. Edge Neural 廣東話（0 VRAM · 免費）</option>
                    <option value="cosyvoice">4. CosyVoice2 本機 AI 粵語（RTX 3060 GPU · 全離線）</option>
                    <option value="auto">自動切換</option>
                  </select>
                </div>
                {ttsMode === 'sapi_hk' && (
                  <div className="space-y-1">
                    <label className="text-[11px] text-slate-400">Windows 本機粵語聲線</label>
                    <select
                      value={ttsSapiVoice}
                      onChange={(e) => onSelectSapiVoice(e.target.value)}
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-100 outline-none focus:border-emerald-500"
                    >
                      <option value="Danny">Microsoft Danny（香港男聲・Windows OneCore）</option>
                      <option value="Tracy">Microsoft Tracy（香港女聲・Windows OneCore）</option>
                      <option value="Tracy Desktop">Microsoft Tracy Desktop（香港女聲・傳統 SAPI5）</option>
                    </select>
                  </div>
                )}
                {(ttsMode === 'edge_hk' || ttsMode === 'auto') && (
                  <div className="space-y-1">
                    <label className="text-[11px] text-slate-400">Edge 香港廣東話聲線</label>
                    <select
                      value={ttsEdgeVoice}
                      onChange={(e) => onSelectEdgeVoice(e.target.value)}
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-100 outline-none focus:border-emerald-500"
                    >
                      <option value="zh-HK-WanLungNeural">zh-HK-WanLungNeural（香港男聲・沉穩 Jarvis）</option>
                      <option value="zh-HK-HiuGaaiNeural">zh-HK-HiuGaaiNeural（香港女聲・親切自然）</option>
                      <option value="zh-HK-HiuMaanNeural">zh-HK-HiuMaanNeural（香港女聲・清晰標準）</option>
                    </select>
                  </div>
                )}
                {ttsMode === 'gemini_tts' && (
                  <div className="space-y-1">
                    <label className="text-[11px] text-slate-400">Gemini 3.8 TTS 聲線</label>
                    <select
                      value={ttsGeminiVoice}
                      onChange={(e) => onSelectGeminiVoice(e.target.value)}
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-100 outline-none focus:border-emerald-500"
                    >
                      <option value="Charon">Charon（沉穩男聲 Jarvis）</option>
                      <option value="Fenrir">Fenrir（磁性男聲）</option>
                      <option value="Kore">Kore（自然女聲）</option>
                      <option value="Aoede">Aoede（柔和女聲）</option>
                    </select>
                  </div>
                )}
                <div className="flex items-center justify-between">
                  <span className="text-slate-300">回答後自動朗讀廣東話</span>
                  <button
                    type="button"
                    onClick={onToggleAutoPlay}
                    className={`rounded-full px-3 py-1 text-[11px] font-semibold ${
                      ttsAutoPlay ? 'bg-emerald-500/25 text-emerald-300 border border-emerald-500/40' : 'bg-slate-800 text-slate-400'
                    }`}
                  >
                    {ttsAutoPlay ? '已開啟' : '已關閉'}
                  </button>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-slate-300">語音靜音</span>
                  <button
                    type="button"
                    onClick={onToggleMuted}
                    className={`rounded-full px-3 py-1 text-[11px] font-semibold ${
                      ttsMuted ? 'bg-rose-500/25 text-rose-300 border border-rose-500/40' : 'bg-slate-800 text-slate-300'
                    }`}
                  >
                    {ttsMuted ? '已靜音' : '未靜音'}
                  </button>
                </div>
                <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-2 text-[11px] text-slate-400">
                  目前狀態：
                  {ttsStatus.ready
                    ? ttsStatus.engine === 'edge_hk'
                      ? `Edge 粵語就緒（${ttsStatus.edge_voice || 'zh-HK-WanLungNeural'}）`
                      : ttsStatus.engine === 'gemini_tts'
                        ? `Gemini 3.8 TTS 就緒（${ttsStatus.gemini_voice || 'Charon'}）`
                        : ttsStatus.engine === 'sapi_hk'
                          ? `本機即時粵語就緒（${ttsStatus.sapi_hk_voice || 'zh-HK'}）`
                          : `CosyVoice2 就緒（${ttsStatus.device || 'cuda'}）`
                    : ttsStatus.error || '文字模式'}
                </div>
                <button
                  type="button"
                  onClick={onTestCantoneseTTS}
                  className="w-full rounded-lg border border-emerald-500/40 bg-emerald-500/15 py-2 text-xs font-semibold text-emerald-200 hover:bg-emerald-500/25"
                >
                  測試廣東話語音播放
                </button>
              </div>

              <div className="space-y-2.5 rounded-xl border border-slate-800 bg-slate-900/70 p-3.5">
                <div className="font-bold text-cyan-200">免提連續對話</div>
                <div className="flex items-center justify-between text-xs">
                  <span className="text-slate-300">本機喚醒詞「Jarvis」（0 VRAM・離線）</span>
                  <button
                    type="button"
                    onClick={onToggleWakeWord}
                    className={`rounded-lg px-3 py-1 text-xs font-semibold ${
                      wakeWordEnabled ? 'bg-emerald-600 text-white' : 'border border-slate-700 bg-slate-800 text-slate-300'
                    }`}
                  >
                    {wakeWordEnabled ? '已開啟' : '已關閉'}
                  </button>
                </div>
                <div className="text-[11px] text-slate-400">
                  講「Jarvis」停頓即開始聆聽，或一口氣講「Jarvis 今日天氣點樣」直接執行。
                </div>
                <div className="flex items-center justify-between text-xs">
                  <span className="text-slate-300">KWS 極速省電模式（只偵測英文 Jarvis，省 CPU）</span>
                  <button
                    type="button"
                    onClick={onToggleKwsStrictMode}
                    className={`rounded-lg px-3 py-1 text-xs font-semibold ${
                      kwsStrictMode ? 'bg-emerald-600 text-white' : 'border border-slate-700 bg-slate-800 text-slate-300'
                    }`}
                  >
                    {kwsStrictMode ? '已開啟' : '已關閉'}
                  </button>
                </div>
                <div className="flex items-center justify-between text-xs">
                  <span className="text-slate-300">連續對話模式（播完自動繼續聽）</span>
                  <button
                    type="button"
                    onClick={onToggleContinuous}
                    className={`rounded-lg px-3 py-1 text-xs font-semibold ${
                      continuousMode ? 'bg-emerald-600 text-white' : 'border border-slate-700 bg-slate-800 text-slate-300'
                    }`}
                  >
                    {continuousMode ? '已開啟' : '已關閉'}
                  </button>
                </div>
                <div className="flex items-center justify-between text-xs">
                  <span className="text-slate-300">語音打斷（Barge-in，講話即停播）</span>
                  <button
                    type="button"
                    onClick={onToggleBargeIn}
                    className={`rounded-lg px-3 py-1 text-xs font-semibold ${
                      bargeIn ? 'bg-emerald-600 text-white' : 'border border-slate-700 bg-slate-800 text-slate-300'
                    }`}
                  >
                    {bargeIn ? '已開啟' : '已關閉'}
                  </button>
                </div>
                <div className="space-y-1 text-xs">
                  <div className="flex justify-between text-slate-400">
                    <span>收音靈敏度</span>
                    <span>{Math.round(vadSensitivity * 100)}%</span>
                  </div>
                  <input
                    type="range"
                    min={0}
                    max={1}
                    step={0.05}
                    value={vadSensitivity}
                    onChange={(e) => onChangeVadSensitivity?.(Number(e.target.value))}
                    className="w-full accent-cyan-400"
                  />
                </div>
                <div className="text-[11px] text-amber-300/90">建議使用耳機，避免喇叭聲誤觸打斷。</div>
              </div>
            </>
          )}

          {tab === 'cloud' && (
            <div className="space-y-4">
              <ProtonVpnPanel />
              <div className="space-y-2.5 rounded-xl border border-cyan-500/30 bg-cyan-950/15 p-3.5">
                <div className="flex items-center justify-between">
                  <div className="font-bold text-cyan-300">VPN：hide.me（美國區域）</div>
                  <span className={`rounded-full px-2 py-0.5 text-[10px] ${
                    vpnStatus?.running ? 'bg-emerald-500/20 text-emerald-300' : 'bg-slate-800 text-slate-400'
                  }`}>
                    {vpnStatus?.running ? '用戶端運行中' : vpnStatus?.installed ? '用戶端已安裝' : '未偵測到用戶端'}
                  </span>
                </div>
                <p className="text-[11px] leading-relaxed text-slate-300">
                  Gemini API 可能因區域或供應商政策而限制。開啟 hide.me 後，請手動連接到 United States（美國）伺服器；
                  此頁只負責開啟官方用戶端及記錄偏好，不會讀取或儲存 hide.me 帳號密碼。
                </p>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={async () => {
                      setVpnActionResult('正在開啟 hide.me...');
                      const r = await jarvisFetch('/api/jarvis/vpn/open', { method: 'POST' });
                      const d = await r.json().catch(() => ({}));
                      setVpnActionResult(d.detail || (r.ok ? '已開啟 hide.me' : '無法開啟 hide.me'));
                      await refreshVpnStatus();
                    }}
                    className="rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-3 py-1.5 text-[11px] font-semibold text-cyan-200 hover:bg-cyan-500/25"
                  >
                    開啟 hide.me 並選用美國
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      const next = !vpnStatus?.enabled;
                      void jarvisFetch('/api/jarvis/vpn/preferences', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ vpn_enabled: next, vpn_region: 'United States' }),
                      }).then(refreshVpnStatus);
                    }}
                    className={`rounded-lg px-3 py-1.5 text-[11px] font-semibold ${
                      vpnStatus?.enabled
                        ? 'border border-emerald-500/40 bg-emerald-500/20 text-emerald-300'
                        : 'border border-slate-700 bg-slate-800 text-slate-300'
                    }`}
                  >
                    {vpnStatus?.enabled ? '美國 VPN 偏好已啟用' : '啟用美國 VPN 偏好'}
                  </button>
                </div>
                {vpnActionResult && (
                  <div className="rounded-lg border border-slate-800 bg-slate-950/70 px-2.5 py-2 text-[11px] text-slate-300">
                    {vpnActionResult}
                  </div>
                )}
                <div className="text-[10px] text-slate-500">
                  建議在 hide.me 開啟 Kill Switch；Gemini 使用時保留 VPN 連線，切換後再次測試 API。
                </div>
              </div>

              <div className="space-y-2 rounded-xl border border-emerald-500/30 bg-emerald-950/15 p-3.5">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-emerald-300">Chrome 桌面／分頁橋接（香港免 API Key 推薦）</span>
                  <span className={`rounded-full px-2 py-0.5 text-[10px] ${webBridgeStatus.extension_connected ? 'bg-emerald-500/20 text-emerald-300' : 'bg-slate-800 text-slate-400'}`}>
                    {webBridgeStatus.extension_connected ? `已連線 (${webBridgeStatus.providers_online.join(', ') || '無分頁'})` : '未偵測到擴充功能'}
                  </span>
                </div>
                <p className="text-[11px] text-slate-300 leading-relaxed">
                  可將你在 Chrome 已登入的 <b>Gemini</b>、<b>Grok</b>、<b>Muse</b> 網頁或 Chrome 桌面程式直接連入 Jarvis，免 API Key，並自動卸載本機大模型省算力：
                </p>
                <ol className="list-decimal space-y-1 pl-4 text-[11px] text-slate-400">
                  <li>在 Chrome 開啟 <code className="text-cyan-300">chrome://extensions</code>，開啟右上角「開發人員模式」。</li>
                  <li>按「載入未封裝項目」，選擇：<code className="text-cyan-300">{chromeBridgeDir || 'jarvis-chrome-bridge'}</code></li>
                  <li>打開或保持開啟你的 Gemini / Grok / Muse 桌面程式或分頁，然後於頂部模型下拉選擇對應項目即可。</li>
                </ol>
                <div className="flex flex-wrap gap-2 pt-1.5">
                  <button
                    type="button"
                    onClick={() => void jarvisFetch('/api/jarvis/web-bridge/open-chrome-extensions', { method: 'POST' })}
                    className="rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-2.5 py-1 text-[11px] font-semibold text-cyan-200 hover:bg-cyan-500/25"
                  >
                    開啟 Chrome 擴充功能頁
                  </button>
                  <button
                    type="button"
                    onClick={() => void jarvisFetch('/api/jarvis/web-bridge/open-extensions-folder', { method: 'POST' })}
                    className="rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1 text-[11px] font-semibold text-slate-200 hover:bg-slate-700"
                  >
                    開啟擴充功能資料夾
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      void navigator.clipboard.writeText(chromeBridgeDir || 'jarvis-chrome-bridge');
                      setCopiedPath(true);
                      setTimeout(() => setCopiedPath(false), 2000);
                    }}
                    className="rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1 text-[11px] font-semibold text-slate-200 hover:bg-slate-700"
                  >
                    {copiedPath ? '已複製路徑' : '複製資料夾路徑'}
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      void jarvisFetch('/api/jarvis/web-bridge/open-provider', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ provider: 'gemini' }),
                      })
                    }
                    className="rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-2.5 py-1 text-[11px] font-semibold text-emerald-200 hover:bg-emerald-500/25"
                  >
                    開啟 Gemini 桌面程式
                  </button>
                </div>
              </div>

              <div className="space-y-2.5 rounded-xl border border-slate-800 bg-slate-900/70 p-3.5">
                <div className="font-bold text-cyan-300">API Key 網上模型（選用，Key 只存於本機 cloud-keys.env）</div>
                {cloudProviders.map((cp) => (
                  <div key={cp.id} className="space-y-1.5 rounded-lg border border-slate-800 bg-slate-950/70 p-2.5">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-slate-200">{cp.name}</span>
                      <span className={`text-[10px] ${cp.has_key ? 'text-emerald-400' : 'text-slate-500'}`}>
                        {cp.has_key ? '已設 Key' : '未設 Key'}
                      </span>
                    </div>
                    <div className="flex gap-2">
                      <input
                        type="text"
                        placeholder="模型名稱"
                        value={modelDrafts[cp.id] ?? cp.model}
                        onChange={(e) => setModelDrafts((p) => ({ ...p, [cp.id]: e.target.value }))}
                        className="w-1/2 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[11px] text-slate-200"
                      />
                      <input
                        type="password"
                        placeholder="貼上 API Key（留空保留現有）"
                        value={keyDrafts[cp.id] ?? ''}
                        onChange={(e) => setKeyDrafts((p) => ({ ...p, [cp.id]: e.target.value }))}
                        className="w-1/2 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[11px] text-slate-200"
                      />
                      <button
                        type="button"
                        onClick={() => void onSaveCloudProvider(cp.id, { model: modelDrafts[cp.id] ?? cp.model, api_key: keyDrafts[cp.id], enabled: true })}
                        className="shrink-0 rounded bg-cyan-500/20 px-2.5 py-1 text-[11px] font-semibold text-cyan-200 hover:bg-cyan-500/30"
                      >
                        儲存
                      </button>
                      {(cp.has_key || cp.enabled) && onSetDefaultCloudProvider && (
                        <button
                          type="button"
                          onClick={() => void onSetDefaultCloudProvider(cp.id)}
                          className={`shrink-0 rounded px-2.5 py-1 text-[11px] font-semibold ${
                            activeModelId === cp.id
                              ? 'border border-emerald-500/40 bg-emerald-500/20 text-emerald-300'
                              : 'border border-slate-700 bg-slate-800 text-slate-200 hover:bg-slate-700'
                          }`}
                        >
                          {activeModelId === cp.id ? '目前預設' : '設為預設'}
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>

              <AutoRoutePanel models={models} activeModelId={activeModelId} />
            </div>
          )}

          {tab === 'search' && (
            <div className="space-y-3 rounded-xl border border-slate-800 bg-slate-900/70 p-4">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2 font-bold text-cyan-300">
                  <Globe className="h-4 w-4" />
                  <span>允許模型上網搜尋最新資料（ddgs，免 API Key）</span>
                </div>
                <button
                  type="button"
                  onClick={onToggleWebSearch}
                  className={`rounded-full px-3.5 py-1 text-xs font-semibold ${
                    webSearchEnabled ? 'bg-emerald-500/25 text-emerald-300 border border-emerald-500/40' : 'bg-slate-800 text-slate-400'
                  }`}
                >
                  {webSearchEnabled ? '已開啟' : '已關閉（純離線）'}
                </button>
              </div>
              <p className="text-[11px] text-slate-400">
                開啟後已解除所有本機離線限制：Jarvis 會自動上網搜尋、抓取頭兩頁網頁詳細內文，並直連即時氣象遙測（Open-Meteo）交給目前模型整合回答與投影。
              </p>
              <button
                type="button"
                onClick={() => void runSearchTest()}
                className="rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-3 py-1.5 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/25"
              >
                測試上網搜尋
              </button>
              {searchTestResult && <div className="rounded bg-slate-950 p-2 text-[11px] text-slate-300">{searchTestResult}</div>}
            </div>
          )}

          {tab === 'folders' && (
            <div className="space-y-3 rounded-xl border border-slate-800 bg-slate-900/70 p-3.5">
              <div className="flex items-center gap-1.5 font-bold text-amber-300">
                <FolderLock className="h-4 w-4" />
                <span>本機資料夾讀寫權限（保護敏感專案與系統目錄）</span>
              </div>

              <div className="space-y-1.5">
                {folderRules.map((r, idx) => (
                  <div key={`${r.path}-${idx}`} className="flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-950/70 px-2.5 py-1.5">
                    <span className="min-w-0 flex-1 truncate text-[11px] text-slate-200">{r.path}</span>
                    <select
                      value={r.access}
                      onChange={(e) => {
                        const next = folderRules.map((it, i) =>
                          i === idx ? { ...it, access: e.target.value as FolderRule['access'] } : it,
                        );
                        onSaveFolderRules(next);
                      }}
                      className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-[11px] text-cyan-200"
                    >
                      <option value="read">只讀</option>
                      <option value="write">可讀寫</option>
                      <option value="deny">禁止存取</option>
                    </select>
                    <button
                      type="button"
                      onClick={() => onSaveFolderRules(folderRules.filter((_, i) => i !== idx))}
                      className="text-slate-400 hover:text-rose-400"
                      title="移除規則"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ))}
              </div>

              <div className="flex items-center gap-2 pt-2">
                <input
                  type="text"
                  value={newPath}
                  onChange={(e) => setNewPath(e.target.value)}
                  placeholder="輸入資料夾路徑，例如 D:\Notes"
                  className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-[11px] text-slate-100"
                />
                <select
                  value={newAccess}
                  onChange={(e) => setNewAccess(e.target.value as FolderRule['access'])}
                  className="rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-[11px] text-cyan-200"
                >
                  <option value="read">只讀</option>
                  <option value="write">可讀寫</option>
                  <option value="deny">禁止</option>
                </select>
                <button
                  type="button"
                  onClick={() => {
                    if (!newPath.trim()) return;
                    onSaveFolderRules([...folderRules, { path: newPath.trim(), access: newAccess }]);
                    setNewPath('');
                  }}
                  className="flex items-center gap-1 rounded-lg bg-amber-500/20 px-2.5 py-1.5 text-[11px] font-semibold text-amber-200 hover:bg-amber-500/30"
                >
                  <Plus className="h-3.5 w-3.5" />
                  新增
                </button>
              </div>
            </div>
          )}

          {tab === 'knowledge' && (
            <KnowledgePanel
              ragEnabled={knowledgeRagEnabled}
              onToggleRag={() => onToggleKnowledgeRag?.()}
            />
          )}
          {tab === 'privacy' && <PrivacyPanel onModeChanged={onPrivacyChanged} />}
          {tab === 'memory' && <MemoryPanel />}
          {tab === 'routines' && <RoutinesPanel />}
        </div>
      </div>
    </div>
  );
}
