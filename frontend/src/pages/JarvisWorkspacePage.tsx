import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  BarChart3,
  Box,
  Clock,
  Cpu,
  Globe,
  History,
  Maximize2,
  Minimize2,
  OctagonX,
  Radar,
  Send,
  Settings,
  ShieldCheck,
  Sparkles,
  Volume2,
  Zap,
} from 'lucide-react';
import { AgentTelemetryView } from '../components/jarvis/AgentTelemetryView';
import { AudioReactiveController } from '../components/jarvis/audioReactive';
import { DeckBackdropCanvas } from '../components/jarvis/DeckBackdropCanvas';
import { HoloVisualHUD } from '../components/jarvis/HoloVisualHUD';
import { SidebarTelemetryHUD } from '../components/jarvis/SidebarTelemetryHUD';
import {
  DownloadConfirmModal,
  type DownloadPreview,
  PilotConfirmModal,
  PlanPreviewModal,
  SelfCheckModal,
} from '../components/jarvis/Modals';
import {
  type CloudProviderItem,
  type FolderRule,
  SettingsModal,
} from '../components/jarvis/SettingsModal';
import { ModelManagerView } from '../components/jarvis/ModelManagerView';
import type {
  ActionLogItem,
  AgentItem,
  ChatMessage,
  HoloVisual,
  JarvisVisualState,
  LocalModelItem,
  ModelsResponse,
  PendingAction,
  PlanPreview,
  PrivacyMode,
  TelemetryMetrics,
  TTSStatus,
  WorkspaceId,
} from '../components/jarvis/types';
import { Viewport3D } from '../components/jarvis/Viewport3D';
import { VoiceSubtitleBar } from '../components/jarvis/VoiceSubtitleBar';
import { playWakeChime, thresholdFromSensitivity, VoiceActivityMonitor, WakeWordListener, WavRecorder } from '../components/jarvis/wavRecorder';
import { WebcamGesturePiP } from '../components/jarvis/WebcamGesturePiP';
import { clampZoom } from '../components/jarvis/handControls';

const WORKSPACES: { id: WorkspaceId; label: string; icon: typeof Box }[] = [
  { id: 'holo', label: '全息指揮艙', icon: Radar },
  { id: '3d', label: '3D 核心檢視', icon: Box },
  { id: 'agents', label: 'Agent 與系統監控', icon: Activity },
  { id: 'models', label: '本機模型管理', icon: Cpu },
  { id: 'logs', label: '指令與 Pilot 紀錄', icon: History },
];

const STATE_LABEL: Record<JarvisVisualState, { text: string; dot: string; pill: string }> = {
  idle: { text: '待機中', dot: 'bg-cyan-400', pill: 'border-cyan-500/40 bg-cyan-500/10 text-cyan-200' },
  listening: { text: '聆聽廣東話', dot: 'bg-emerald-400 animate-ping', pill: 'border-emerald-500/50 bg-emerald-500/15 text-emerald-200' },
  thinking: { text: '思考／推論中', dot: 'bg-amber-400 animate-pulse', pill: 'border-amber-500/50 bg-amber-500/15 text-amber-200' },
  answering: { text: '回答中', dot: 'bg-cyan-100 animate-pulse', pill: 'border-cyan-200/50 bg-cyan-200/15 text-cyan-100' },
  error: { text: '系統錯誤', dot: 'bg-rose-500', pill: 'border-rose-500/60 bg-rose-500/20 text-rose-200' },
};

export function JarvisWorkspacePage() {
  const [workspace, setWorkspace] = useState<WorkspaceId>('holo');
  const [deckSubView, setDeckSubView] = useState<'core' | 'data'>('core');
  const [performanceMode, setPerformanceMode] = useState(() => localStorage.getItem('jarvis_perf_mode') === 'true');
  const [prefersReducedMotion, setPrefersReducedMotion] = useState(false);
  const [errorFlash, setErrorFlash] = useState(false);
  const [lastRealError, setLastRealError] = useState('');
  const [answeringPulse, setAnsweringPulse] = useState(false);
  const [modelsData, setModelsData] = useState<ModelsResponse | null>(null);
  const [busyModelId, setBusyModelId] = useState<string | null>(null);
  const [modelError, setModelError] = useState<string>('');
  const [metrics, setMetrics] = useState<TelemetryMetrics | null>(null);
  const [agents, setAgents] = useState<AgentItem[]>([]);
  const [actionsLog, setActionsLog] = useState<ActionLogItem[]>([]);
  const [ttsStatus, setTtsStatus] = useState<TTSStatus>({
    ready: false,
    mode: 'text_only',
    engine: 'cosyvoice',
  });

  const [heardText, setHeardText] = useState('等待語音或文字輸入...');
  const [plannedText, setPlannedText] = useState('待機中');
  const [doneText, setDoneText] = useState('尚未執行任務');
  const [subtitle, setSubtitle] = useState('');
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [inputText, setInputText] = useState('');
  const [sending, setSending] = useState(false);

  const [explodeTarget, setExplodeTarget] = useState(0);
  const [zoom, setZoom] = useState(1);
  const adjustZoom = useCallback((factor: number) => {
    setZoom((current) => clampZoom(current * factor));
  }, []);
  const [rotateDelta, setRotateDelta] = useState({ dx: 0, dy: 0, seq: 0 });
  const [cameraOn, setCameraOn] = useState(false);
  const [micOn, setMicOn] = useState(true);
  const [recording, setRecording] = useState(false);
  const [micStream, setMicStream] = useState<MediaStream | null>(null);
  const recorderRef = useRef<WavRecorder | null>(null);

  const [downloadPreview, setDownloadPreview] = useState<DownloadPreview | null>(null);
  const [pendingAction, setPendingAction] = useState<PendingAction | null>(null);
  const [checkReport, setCheckReport] = useState<{ ok: boolean; items: { name: string; ok: boolean; detail: string }[] } | null>(null);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settingsInitialTab, setSettingsInitialTab] = useState<'audio' | 'cloud' | 'search' | 'folders' | 'privacy' | 'memory' | 'routines'>('audio');
  const [privacyMode, setPrivacyMode] = useState<PrivacyMode>('guarded');
  const [planPreview, setPlanPreview] = useState<PlanPreview | null>(null);
  const [continuousMode, setContinuousMode] = useState(() => localStorage.getItem('jarvis_continuous') === 'true');
  const [bargeIn, setBargeIn] = useState(() => localStorage.getItem('jarvis_barge_in') !== 'false');
  const [vadSensitivity, setVadSensitivity] = useState(() => Number(localStorage.getItem('jarvis_vad_sens') || '0.5'));
  const [wakeWordEnabled, setWakeWordEnabled] = useState(() => localStorage.getItem('jarvis_wake_word') !== 'false');
  const [wakeWordText, setWakeWordText] = useState('Jarvis');
  const continuousModeRef = useRef(continuousMode);
  const bargeInRef = useRef(bargeIn);
  const vadSensitivityRef = useRef(vadSensitivity);
  useEffect(() => { continuousModeRef.current = continuousMode; }, [continuousMode]);
  useEffect(() => { bargeInRef.current = bargeIn; }, [bargeIn]);
  useEffect(() => { vadSensitivityRef.current = vadSensitivity; }, [vadSensitivity]);
  const handleStartTalkRef = useRef<(opts?: { autoStop?: boolean; wakeActivated?: boolean }) => Promise<void>>(async () => {});
  const handleStopTalkRef = useRef<() => Promise<void>>(async () => {});
  const sendPromptRef = useRef<(text: string) => Promise<void>>(async () => {});
  const [selectedMicId, setSelectedMicId] = useState(() => localStorage.getItem('jarvis_mic_id') || '');
  const [selectedMicLabel, setSelectedMicLabel] = useState(() => localStorage.getItem('jarvis_mic_label') || '系統預設');
  const [ttsAutoPlay, setTtsAutoPlay] = useState(() => localStorage.getItem('jarvis_tts_autoplay') !== 'false');
  const [ttsMuted, setTtsMuted] = useState(() => localStorage.getItem('jarvis_tts_muted') === 'true');
  const ttsMutedRef = useRef(ttsMuted);
  useEffect(() => { ttsMutedRef.current = ttsMuted; }, [ttsMuted]);
  const [ttsMode, setTtsMode] = useState<'auto' | 'edge_hk' | 'gemini_tts' | 'cosyvoice' | 'sapi_hk'>('sapi_hk');
  const [ttsEdgeVoice, setTtsEdgeVoice] = useState('zh-HK-WanLungNeural');
  const [ttsGeminiVoice, setTtsGeminiVoice] = useState('Charon');
  const [ttsSapiVoice, setTtsSapiVoice] = useState('Danny');
  const [ttsPhase, setTtsPhase] = useState<'idle' | 'synthesizing' | 'playing'>('idle');
  const [visualHistory, setVisualHistory] = useState<HoloVisual[]>([]);
  const [activeVisual, setActiveVisual] = useState<HoloVisual | null>(null);
  const activeAudioRef = useRef<HTMLAudioElement | null>(null);
  const audioCtrlRef = useRef<AudioReactiveController | null>(null);
  if (!audioCtrlRef.current) {
    audioCtrlRef.current = new AudioReactiveController();
  }
  const [webSearchEnabled, setWebSearchEnabled] = useState(true);
  const [folderRules, setFolderRules] = useState<FolderRule[]>([]);
  const [cloudProviders, setCloudProviders] = useState<CloudProviderItem[]>([]);
  const [webBridgeStatus, setWebBridgeStatus] = useState<{ extension_connected: boolean; providers_online: string[]; tabs?: { provider: string; title: string }[] }>({
    extension_connected: false,
    providers_online: [],
  });

  const refreshState = useCallback(async () => {
    const r = await fetch('/api/jarvis/state');
    if (!r.ok) return;
    const data = await r.json();
    setModelsData(data.models);
    setTtsStatus(data.tts);
    setActionsLog(data.actions_log || []);
    setModelError(data.models?.last_error || '');
    if (data.web_bridge) setWebBridgeStatus(data.web_bridge);
    if (data.cloud_providers) setCloudProviders(data.cloud_providers);
    if (data.folder_permissions) setFolderRules(data.folder_permissions);
    const p = data.persisted || {};
    if (typeof p.selected_mic_id === 'string') setSelectedMicId(p.selected_mic_id);
    if (typeof p.selected_mic_label === 'string') setSelectedMicLabel(p.selected_mic_label);
    if (typeof p.tts_auto_play === 'boolean') setTtsAutoPlay(p.tts_auto_play);
    if (typeof p.tts_muted === 'boolean') setTtsMuted(p.tts_muted);
    if (typeof p.tts_mode === 'string') {
      setTtsMode(p.tts_mode as 'auto' | 'edge_hk' | 'gemini_tts' | 'cosyvoice' | 'sapi_hk');
    }
    if (typeof p.tts_edge_voice === 'string') setTtsEdgeVoice(p.tts_edge_voice);
    if (typeof p.tts_gemini_voice === 'string') setTtsGeminiVoice(p.tts_gemini_voice);
    if (typeof p.tts_sapi_voice === 'string') setTtsSapiVoice(p.tts_sapi_voice);
    if (typeof p.web_search_enabled === 'boolean') setWebSearchEnabled(p.web_search_enabled);
    if (typeof p.performance_mode === 'boolean') setPerformanceMode(p.performance_mode);
    if (typeof p.workspace === 'string') setWorkspace(p.workspace as WorkspaceId);
    if (typeof data.privacy_mode === 'string') setPrivacyMode(data.privacy_mode as PrivacyMode);
    if (typeof p.continuous_mode === 'boolean') setContinuousMode(p.continuous_mode);
    if (typeof p.barge_in === 'boolean') setBargeIn(p.barge_in);
    if (typeof p.vad_sensitivity === 'number') setVadSensitivity(p.vad_sensitivity);
    if (typeof data.wake_word?.enabled === 'boolean') setWakeWordEnabled(data.wake_word.enabled);
    if (typeof data.wake_word?.word === 'string' && data.wake_word.word) setWakeWordText(data.wake_word.word);
  }, []);

  useEffect(() => {
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    setPrefersReducedMotion(mq.matches);
    const onChange = (e: MediaQueryListEvent) => setPrefersReducedMotion(e.matches);
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);

  useEffect(() => {
    const ctrl = audioCtrlRef.current;
    if (!ctrl) return;
    if (recording && micOn && micStream) {
      ctrl.attachMic(micStream);
    } else {
      ctrl.detachMic();
    }
  }, [recording, micOn, micStream]);

  useEffect(() => {
    audioCtrlRef.current?.setTextSimActive(answeringPulse && ttsPhase !== 'playing');
  }, [answeringPulse, ttsPhase]);

  useEffect(() => {
    return () => {
      audioCtrlRef.current?.dispose();
    };
  }, []);

  const triggerError = useCallback((msg: string) => {
    setLastRealError(msg);
    setErrorFlash(true);
    window.setTimeout(() => setErrorFlash(false), 1000);
  }, []);

  useEffect(() => {
    void refreshState();
    const es = new EventSource('/api/jarvis/events');
    es.addEventListener('metrics', (e) => {
      try {
        setMetrics(JSON.parse((e as MessageEvent).data));
      } catch {
        // ignore
      }
    });
    es.addEventListener('agents', (e) => {
      try {
        const d = JSON.parse((e as MessageEvent).data);
        setAgents(d.agents || []);
      } catch {
        // ignore
      }
    });
    es.addEventListener('models', (e) => {
      try {
        const d = JSON.parse((e as MessageEvent).data);
        setModelsData(d);
        setModelError(d.last_error || '');
      } catch {
        // ignore
      }
    });
    es.addEventListener('actions', (e) => {
      try {
        setActionsLog(JSON.parse((e as MessageEvent).data));
      } catch {
        // ignore
      }
    });
    es.addEventListener('tts', (e) => {
      try {
        setTtsStatus(JSON.parse((e as MessageEvent).data));
      } catch {
        // ignore
      }
    });
    es.addEventListener('web_bridge', (e) => {
      try {
        setWebBridgeStatus(JSON.parse((e as MessageEvent).data));
      } catch {
        // ignore
      }
    });
    es.addEventListener('privacy', (e) => {
      try {
        const d = JSON.parse((e as MessageEvent).data);
        if (d.mode) setPrivacyMode(d.mode as PrivacyMode);
      } catch {
        // ignore
      }
    });
    es.addEventListener('hotkey', (e) => {
      try {
        const d = JSON.parse((e as MessageEvent).data);
        if (d.action === 'toggle_talk') {
          if (recorderRef.current && micStream) {
            void handleStopTalkRef.current();
          } else {
            void handleStartTalkRef.current({ autoStop: true, wakeActivated: true });
          }
        }
      } catch {
        // ignore
      }
    });
    es.addEventListener('emergency_stop', (e) => {
      try {
        const d = JSON.parse((e as MessageEvent).data);
        if (activeAudioRef.current) {
          activeAudioRef.current.pause();
          activeAudioRef.current = null;
        }
        setTtsPhase('idle');
        if (recorderRef.current) {
          try { recorderRef.current.stop(); } catch { /* ignore */ }
          recorderRef.current = null;
        }
        setRecording(false);
        setMicStream(null);
        setContinuousMode(false);
        setPendingAction(null);
        setPlanPreview(null);
        triggerError('已緊急停止所有動作');
        setMessages((prev) => [
          ...prev,
          { id: `${Date.now()}-em`, role: 'assistant', text: `🛑 已緊急停止所有動作（已取消 ${d.cancelled ?? 0} 項待確認操作）。` },
        ]);
      } catch {
        // ignore
      }
    });
    es.addEventListener('routine_result', (e) => {
      try {
        const d = JSON.parse((e as MessageEvent).data);
        const rName = d.routine?.name || '例行任務';
        if (d.error) {
          setMessages((prev) => [
            ...prev,
            { id: `${Date.now()}-rt`, role: 'assistant', text: `〔例行任務：${rName}〕失敗：${d.error}` },
          ]);
          return;
        }
        const reply = d.reply || '';
        const enrichedVisual: HoloVisual | null = d.visual
          ? { ...d.visual, id: `${Date.now()}-rv`, timestamp: new Date().toLocaleTimeString(), source_model: d.model }
          : null;
        if (enrichedVisual) {
          setVisualHistory((prev) => [enrichedVisual, ...prev].slice(0, 8));
          setActiveVisual(enrichedVisual);
          setDeckSubView('data');
          setWorkspace('holo');
        }
        setMessages((prev) => [
          ...prev,
          {
            id: `${Date.now()}-rt`,
            role: 'assistant',
            text: `〔例行任務：${rName}〕\n${reply}`,
            spoken_text: d.spoken_text || reply,
            visual: enrichedVisual,
            model: d.model,
            elapsed_ms: d.elapsed_ms,
          },
        ]);
      } catch {
        // ignore
      }
    });
    es.addEventListener('folder_watch', (e) => {
      try {
        const d = JSON.parse((e as MessageEvent).data);
        const files = (d.new_files || []).join(', ');
        setDoneText(`📂 ${d.path} 有 ${d.count} 個新檔案`);
        setMessages((prev) => [
          ...prev,
          { id: `${Date.now()}-fw`, role: 'assistant', text: `📂 ${d.path} 有 ${d.count} 個新檔案：${files}` },
        ]);
      } catch {
        // ignore
      }
    });
    es.addEventListener('download', (e) => {
      try {
        const prog = JSON.parse((e as MessageEvent).data);
        setModelsData((prev) => {
          if (!prev) return prev;
          return {
            ...prev,
            models: prev.models.map((m) =>
              m.id === prog.id ? { ...m, status: prog.status, download_progress: prog } : m,
            ),
          };
        });
      } catch {
        // ignore
      }
    });
    return () => es.close();
  }, [refreshState]);

  const handleSelectModel = useCallback(async (model: LocalModelItem) => {
    if (model.status === 'not_downloaded') {
      const r = await fetch(`/api/jarvis/models/${encodeURIComponent(model.id)}/download-preview`);
      if (r.ok) {
        setDownloadPreview(await r.json());
      }
      return;
    }
    setBusyModelId(model.id);
    setModelError('');
    setPlannedText(`卸載舊模型並載入 ${model.name}`);
    try {
      const r = await fetch('/api/jarvis/models/load', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ model_id: model.id }),
      });
      const data = await r.json();
      if (!r.ok) {
        throw new Error(data.detail || '模型載入失敗');
      }
      setDoneText(`已載入本機模型：${model.name}`);
      await refreshState();
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setModelError(msg);
      triggerError(msg);
      setDoneText(`載入失敗：${msg}`);
    } finally {
      setBusyModelId(null);
    }
  }, [refreshState]);

  const handleUnloadModel = useCallback(async () => {
    await fetch('/api/jarvis/models/unload', { method: 'POST' });
    setDoneText('已卸載目前模型，釋放 VRAM');
    await refreshState();
  }, [refreshState]);

  const handleConfirmDownload = useCallback(async () => {
    if (!downloadPreview) return;
    const id = downloadPreview.id;
    setDownloadPreview(null);
    await fetch('/api/jarvis/models/download', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ model_id: id }),
    });
    setDoneText(`開始下載 ${downloadPreview.name} 至 SSD`);
    await refreshState();
  }, [downloadPreview, refreshState]);

  const handleCancelDownload = useCallback(async (modelId: string) => {
    await fetch('/api/jarvis/models/download/cancel', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ model_id: modelId }),
    });
    setDoneText('已取消下載並清理暫存檔');
    await refreshState();
  }, [refreshState]);

  const playCantoneseTTS = useCallback(async (text: string, force = false) => {
    if (!force && (ttsMuted || !ttsAutoPlay)) return;
    if (activeAudioRef.current) {
      activeAudioRef.current.pause();
      activeAudioRef.current = null;
    }
    setTtsPhase('synthesizing');
    try {
      const r = await fetch('/api/jarvis/tts/speak', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text }),
      });
      if (!r.ok) {
        const err = await r.json().catch(() => ({}));
        setTtsStatus((prev) => ({ ...prev, ready: false, mode: 'text_only', error: err.error || '文字模式' }));
        setTtsPhase('idle');
        return;
      }
      const blob = await r.blob();
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      activeAudioRef.current = audio;
      audioCtrlRef.current?.attachTtsAudio(audio);
      setTtsPhase('playing');
      audio.onended = () => {
        audioCtrlRef.current?.detachTtsAudio();
        URL.revokeObjectURL(url);
        if (activeAudioRef.current === audio) activeAudioRef.current = null;
        setTtsPhase('idle');
        if (continuousModeRef.current && micOn && !pendingAction) {
          window.setTimeout(() => void handleStartTalkRef.current({ autoStop: true }), 400);
        }
      };
      audio.onerror = () => {
        audioCtrlRef.current?.detachTtsAudio();
        URL.revokeObjectURL(url);
        setTtsPhase('idle');
      };
      await audio.play();
    } catch (err) {
      setTtsPhase('idle');
      setDoneText(`語音播放失敗：${err instanceof Error ? err.message : String(err)}`);
    }
  }, [ttsAutoPlay, ttsMuted]);

  const sendPrompt = useCallback(async (text: string) => {
    const q = text.trim();
    if (!q || sending) return;
    setSending(true);
    setHeardText(q);
    setSubtitle(q);
    setPlannedText('分析指令與本機模型推論中...');
    setMessages((prev) => [...prev, { id: `${Date.now()}-u`, role: 'user', text: q }]);

    try {
      const history = messages.slice(-8).map((m) => ({ role: m.role, content: m.text }));
      const r = await fetch('/api/jarvis/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: q, history, speak: true }),
      });
      const data = await r.json();
      if (!r.ok) {
        throw new Error(data.detail || '推論失敗');
      }
      if (data.tts) setTtsStatus(data.tts);

      if (data.kind === 'confirm_required' && data.pending_action) {
        setPendingAction(data.pending_action);
        setPlannedText(`等待確認：${data.pending_action.title}`);
        setDoneText('未確認前不執行');
        return;
      }

      if (data.kind === 'plan_preview' && data.plan) {
        setPlanPreview(data.plan);
        setPlannedText(`等待批核：${data.plan.title}`);
        setDoneText('未批核前不執行');
        return;
      }

      if (data.kind === 'whitelist' && data.ui_event) {
        const ev = data.ui_event;
        if (ev.type === 'control_3d') {
          if (ev.action === 'explode') setExplodeTarget(1);
          if (ev.action === 'assemble') setExplodeTarget(0);
          if (ev.action === 'rotate') setRotateDelta((p) => ({ dx: 0.9, dy: 0.15, seq: p.seq + 1 }));
        } else if (ev.type === 'switch_workspace') {
          setWorkspace(ev.workspace);
        } else if (ev.type === 'switch_model') {
          const found = modelsData?.models.find((m) => m.id === ev.model_id);
          if (found) void handleSelectModel(found);
        }
      }

      const reply = data.reply || '';
      const enrichedVisual: HoloVisual | null = data.visual
        ? {
            ...data.visual,
            id: `${Date.now()}-v`,
            timestamp: new Date().toLocaleTimeString(),
            source_model: data.model,
          }
        : null;
      if (enrichedVisual) {
        setVisualHistory((prev) => [enrichedVisual, ...prev].slice(0, 8));
        setActiveVisual(enrichedVisual);
        setDeckSubView('data');
        setWorkspace('holo');
      }
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-a`,
          role: 'assistant',
          text: reply,
          spoken_text: data.spoken_text || reply,
          visual: enrichedVisual,
          model: data.model,
          elapsed_ms: data.elapsed_ms,
          route_reason: data.route_reason,
        },
      ]);
      setDoneText(`已回覆（${data.elapsed_ms ?? 0} ms）`);
      setAnsweringPulse(true);
      window.setTimeout(() => setAnsweringPulse(false), 2200);
      const toSpeak = data.spoken_text || reply;
      if (toSpeak && !ttsMuted && ttsAutoPlay) {
        void playCantoneseTTS(toSpeak);
      } else if (continuousModeRef.current && micOn && !pendingAction) {
        window.setTimeout(() => void handleStartTalkRef.current({ autoStop: true }), 400);
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      triggerError(msg);
      setMessages((prev) => [...prev, { id: `${Date.now()}-e`, role: 'assistant', text: `錯誤：${msg}` }]);
      setDoneText(`發生錯誤：${msg}`);
    } finally {
      setSending(false);
    }
  }, [handleSelectModel, messages, modelsData?.models, playCantoneseTTS, sending]);

  const handleConfirmPilot = useCallback(async (approved: boolean) => {
    if (!pendingAction) return;
    const id = pendingAction.action_id;
    setPendingAction(null);
    setPlannedText(approved ? '執行 OpenUltron Pilot 中...' : '已取消操作');
    const r = await fetch(`/api/jarvis/actions/${id}/confirm`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ approved }),
    });
    const data = await r.json();
    setDoneText(data.reply || (approved ? 'Pilot 完成' : '已取消'));
    setMessages((prev) => [...prev, { id: `${Date.now()}-p`, role: 'assistant', text: data.reply || '' }]);
  }, [pendingAction]);

  const handleStartTalk = useCallback(async (opts?: { autoStop?: boolean; wakeActivated?: boolean }) => {
    if ((!micOn && !opts?.wakeActivated) || recording) return;
    if (activeAudioRef.current) {
      activeAudioRef.current.pause();
      activeAudioRef.current = null;
      audioCtrlRef.current?.detachTtsAudio();
      setTtsPhase('idle');
    }
    try {
      const rec = new WavRecorder();
      recorderRef.current = rec;
      const useAutoStop = opts?.autoStop || continuousModeRef.current;
      const stream = await rec.start(
        selectedMicId || undefined,
        useAutoStop
          ? {
              autoStop: {
                threshold: thresholdFromSensitivity(vadSensitivityRef.current),
                silenceMs: 1400,
                noSpeechTimeoutMs: 8000,
                maxMs: 20000,
                onAutoStop: (reason) => {
                  if (reason === 'no_speech') {
                    try { recorderRef.current?.stop(); } catch { /* ignore */ }
                    recorderRef.current = null;
                    setRecording(false);
                    setMicStream(null);
                    setDoneText('連續對話已暫停（冇聽到聲音）');
                  } else {
                    void handleStopTalkRef.current();
                  }
                },
              },
            }
          : undefined,
      );
      setMicStream(stream);
      setRecording(true);
      setHeardText('正在聆聽廣東話...');
    } catch (err) {
      setDoneText(`麥克風錯誤：${err instanceof Error ? err.message : String(err)}`);
    }
  }, [micOn, recording, selectedMicId]);

  const handleStopTalk = useCallback(async () => {
    if (!recording || !recorderRef.current) return;
    setRecording(false);
    const wavBlob = recorderRef.current.stop();
    setMicStream(null);
    setPlannedText('SenseVoiceSmall 本機廣東話聽寫中...');

    const fd = new FormData();
    fd.append('file', wavBlob, 'speech.wav');
    try {
      const r = await fetch('/api/jarvis/stt/transcribe', { method: 'POST', body: fd });
      const data = await r.json();
      if (!r.ok) throw new Error(data.detail || '聽寫失敗');
      const text = (data.text || '').trim();
      setSubtitle(text || '（未能辨識出語音）');
      if (text) {
        await sendPrompt(text);
      } else {
        setDoneText('未聽清楚，請再講一次');
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setDoneText(`聽寫失敗：${msg}`);
    }
  }, [recording, sendPrompt]);

  useEffect(() => {
    handleStartTalkRef.current = handleStartTalk;
  }, [handleStartTalk]);

  useEffect(() => {
    handleStopTalkRef.current = handleStopTalk;
  }, [handleStopTalk]);

  useEffect(() => {
    sendPromptRef.current = sendPrompt;
  }, [sendPrompt]);

  const wakeWordListening = wakeWordEnabled && !recording;

  useEffect(() => {
    if (!wakeWordListening) return;
    const listener = new WakeWordListener();
    void listener.start({
      deviceId: selectedMicId || undefined,
      threshold: Math.max(0.012, thresholdFromSensitivity(vadSensitivity) * 0.9),
      onBurst: async (wav) => {
        const fd = new FormData();
        fd.append('file', wav, 'wake.wav');
        try {
          const r = await fetch('/api/jarvis/wake/check', { method: 'POST', body: fd });
          if (!r.ok) return;
          const data = await r.json();
          if (!data.matched) return;
          listener.setCooldown(1500);
          if (!ttsMutedRef.current) playWakeChime();
          const ww = data.wake_word || 'Jarvis';
          setMicOn(true);
          setHeardText(`已喚醒（${ww}）`);
          if (data.command) {
            setSubtitle(data.command);
            void sendPromptRef.current(data.command);
          } else {
            setSubtitle(`${ww}，請講指令…`);
            void handleStartTalkRef.current({ autoStop: true, wakeActivated: true });
          }
        } catch {
          // ignore transient network errors
        }
      },
    });
    return () => listener.stop();
  }, [wakeWordListening, selectedMicId, vadSensitivity]);

  const toggleWakeWord = useCallback(() => {
    const next = !wakeWordEnabled;
    setWakeWordEnabled(next);
    localStorage.setItem('jarvis_wake_word', String(next));
    void fetch('/api/jarvis/preferences', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ wake_word_enabled: next }),
    });
  }, [wakeWordEnabled]);

  useEffect(() => {
    if (ttsPhase !== 'playing' || !bargeIn || !micOn || recording) return;
    const mon = new VoiceActivityMonitor();
    void mon.start(
      selectedMicId || undefined,
      thresholdFromSensitivity(vadSensitivity) + 0.01,
      300,
      () => {
        mon.stop();
        void handleStartTalkRef.current({ autoStop: true });
      },
    );
    return () => mon.stop();
  }, [ttsPhase, bargeIn, micOn, recording, selectedMicId, vadSensitivity]);

  const handleGestureRotate = useCallback((dx: number, dy: number) => {
    setRotateDelta((p) => ({ dx, dy, seq: p.seq + 1 }));
  }, []);

  const handleGestureWaveWorkspace = useCallback(() => {
    setWorkspace((prev) => {
      const idx = WORKSPACES.findIndex((w) => w.id === prev);
      return WORKSPACES[(idx + 1) % WORKSPACES.length].id;
    });
  }, []);

  const handleCycleAgentStatus = useCallback(async (ag: AgentItem) => {
    const order: AgentItem['status'][] = ['idle', 'working', 'waiting', 'done'];
    const next = order[(order.indexOf(ag.status) + 1) % order.length];
    await fetch('/api/jarvis/agents', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: ag.id, status: next }),
    });
  }, []);

  const runSelfCheck = useCallback(async () => {
    const r = await fetch('/api/jarvis/check');
    if (r.ok) setCheckReport(await r.json());
  }, []);

  const handleGestureExplode = useCallback(() => setExplodeTarget(1), []);
  const handleGestureAssemble = useCallback(() => setExplodeTarget(0), []);

  const toggleVoiceDisabled = useCallback(() => {
    const nextMuted = !ttsMuted;
    if (nextMuted && activeAudioRef.current) {
      activeAudioRef.current.pause();
      activeAudioRef.current = null;
      setTtsPhase('idle');
    }
    setTtsMuted(nextMuted);
    setTtsAutoPlay(!nextMuted);
    localStorage.setItem('jarvis_tts_muted', String(nextMuted));
    localStorage.setItem('jarvis_tts_autoplay', String(!nextMuted));
    void fetch('/api/jarvis/preferences', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ tts_muted: nextMuted, tts_auto_play: !nextMuted }),
    });
  }, [ttsMuted]);

  const toggleFullscreen = useCallback(() => {
    if (!document.fullscreenElement) {
      void document.documentElement.requestFullscreen().then(() => setIsFullscreen(true)).catch(() => {});
    } else {
      void document.exitFullscreen().then(() => setIsFullscreen(false)).catch(() => {});
    }
  }, []);

  const activeModelId = useMemo(() => modelsData?.active_model?.id ?? '', [modelsData]);
  const vramRatio = useMemo(() => {
    const used = metrics?.vram_used_mib ?? 0;
    const total = metrics?.vram_total_mib ?? 1;
    return total > 0 ? used / total : 0;
  }, [metrics]);
  const vramWarn = vramRatio >= 0.85;
  const vramCrit = vramRatio >= 0.9;
  const effectivePerfMode = performanceMode || prefersReducedMotion || vramRatio >= 0.92;

  const [nowTime, setNowTime] = useState(() => new Date());
  useEffect(() => {
    const id = window.setInterval(() => setNowTime(new Date()), 1000);
    return () => window.clearInterval(id);
  }, []);
  const clockTime = nowTime.toLocaleTimeString('zh-HK', { hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' });
  const clockDate = `${nowTime.getFullYear()}-${String(nowTime.getMonth() + 1).padStart(2, '0')}-${String(nowTime.getDate()).padStart(2, '0')} 週${['日', '一', '二', '三', '四', '五', '六'][nowTime.getDay()]}`;

  const visualState: JarvisVisualState = errorFlash
    ? 'error'
    : recording
      ? 'listening'
      : sending || busyModelId !== null || ttsPhase === 'synthesizing'
        ? 'thinking'
        : ttsPhase === 'playing' || answeringPulse
          ? 'answering'
          : 'idle';
  const stMeta = STATE_LABEL[visualState];

  return (
    <div
      className={`jarvis-deck jarvis-grid-bg jarvis-state-${visualState} ${
        effectivePerfMode ? 'jarvis-perf-mode' : ''
      } relative flex h-screen w-screen flex-col gap-2.5 overflow-hidden p-2.5 text-slate-100 select-none`}
    >
      <DeckBackdropCanvas disabled={effectivePerfMode} visualState={visualState} />
      {errorFlash && (
        <div className="jarvis-error-overlay pointer-events-none fixed inset-0 z-50 bg-rose-500/25" />
      )}

      {/* 頂部列：左側狀態、中央系統時間、右側模型及控制 */}
      <header className="jarvis-chamfer jarvis-corner-ticks relative z-10 flex flex-wrap items-center justify-between gap-2 px-3.5 py-2 xl:grid xl:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)]">
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-2 text-cyan-300">
            <Sparkles className="h-4 w-4" />
            <span className="jarvis-font-display text-base font-bold tracking-wider">JARVIS 全息指揮艙</span>
          </div>
          <span className={`flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${stMeta.pill}`}>
            <span className={`h-2 w-2 rounded-full ${stMeta.dot}`} />
            {stMeta.text}
          </span>
          <button
            type="button"
            onClick={() => {
              setSettingsInitialTab('privacy');
              setSettingsOpen(true);
            }}
            className={`flex items-center gap-1 rounded border px-2 py-1 text-xs font-medium transition ${
              privacyMode === 'strict'
                ? 'border-emerald-500/50 bg-emerald-500/15 text-emerald-200'
                : privacyMode === 'guarded'
                  ? 'border-cyan-500/40 bg-cyan-500/10 text-cyan-200'
                  : 'border-amber-500/50 bg-amber-500/15 text-amber-200'
            }`}
            title="私隱模式（點擊切換）"
          >
            <ShieldCheck className="h-3.5 w-3.5" />
            <span className="hidden xl:inline">
              {privacyMode === 'strict' ? '純本機' : privacyMode === 'guarded' ? '脫敏' : '標準'}
            </span>
          </button>

          <button
            type="button"
            onClick={() => {
              const next = !webSearchEnabled;
              setWebSearchEnabled(next);
              void fetch('/api/jarvis/preferences', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ web_search_enabled: next }),
              });
            }}
            className={`flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition ${
              webSearchEnabled
                ? 'border-cyan-500/40 bg-cyan-500/15 text-cyan-300 hover:bg-cyan-500/25'
                : 'border-slate-700 bg-slate-800/80 text-slate-400 hover:text-slate-200'
            }`}
            title="點擊切換聯網搜尋開關"
          >
            <Globe className="h-3 w-3" />
            {webSearchEnabled ? '聯網搜尋：開' : '聯網搜尋：關'}
          </button>
        </div>

        <div className="flex items-center gap-2 rounded-full border border-cyan-500/35 bg-slate-950/85 px-3.5 py-1 shadow-[0_0_12px_rgba(34,211,238,0.12)]">
          <Clock className="h-4 w-4 text-cyan-400" />
          <span className="jarvis-font-mono text-lg font-bold tracking-wider text-cyan-200 tabular-nums">{clockTime}</span>
          <span className="jarvis-font-mono hidden text-[11px] text-slate-400 xl:inline">{clockDate}</span>
        </div>

        <div className="flex min-w-0 flex-wrap items-center justify-end gap-2">
          <div className="flex items-center gap-2 rounded-full border border-cyan-400/45 bg-slate-950/90 px-3 py-1 shadow-[0_0_14px_rgba(34,211,238,0.16)]">
            <span
              className={`h-2 w-2 rounded-full ${
                activeModelId ? 'animate-pulse bg-emerald-400 shadow-[0_0_8px_#34d399]' : 'bg-slate-600'
              }`}
            />
            <select
              id="model-select"
              aria-label="目前模型"
              value={activeModelId}
              disabled={busyModelId !== null}
              onChange={(e) => {
                const found = modelsData?.models.find((m) => m.id === e.target.value);
                if (found) void handleSelectModel(found);
              }}
              className="max-w-[230px] bg-transparent text-xs font-medium text-cyan-100 outline-none"
            >
              <option value="" className="bg-slate-950">-- 請選擇模型 --</option>
              {(modelsData?.models ?? []).map((m) => {
                if (m.source === 'web_bridge') {
                  const onlineTag = m.bridge_online ? '已連線' : '未連線';
                  const useTag = m.status === 'running' ? '使用中' : '省算力';
                  return (
                    <option key={m.id} value={m.id} className="bg-slate-950">
                      {m.name} · [{useTag} · {onlineTag}]
                    </option>
                  );
                }
                const stLabel =
                  m.status === 'running'
                    ? '運行中'
                    : m.status === 'downloading'
                      ? `下載中 ${m.download_progress?.percent ?? 0}%`
                      : m.status === 'not_downloaded'
                        ? '未下載'
                        : '已下載';
                return (
                  <option key={m.id} value={m.id} className="bg-slate-950">
                    {m.name} · {m.size_gb} GB · [{stLabel}]
                  </option>
                );
              })}
            </select>
          </div>
          <button
            type="button"
            onClick={() => {
              const next = !performanceMode;
              setPerformanceMode(next);
              localStorage.setItem('jarvis_perf_mode', String(next));
              void fetch('/api/jarvis/preferences', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ performance_mode: next }),
              });
            }}
            className={`flex items-center gap-1 rounded border px-2 py-1 text-xs font-medium transition ${
              effectivePerfMode
                ? 'border-amber-500/50 bg-amber-500/15 text-amber-200'
                : 'border-slate-700 bg-slate-900/80 text-slate-300 hover:border-cyan-500/40'
            }`}
            title="關閉粒子、模糊與動畫以節省 GPU/VRAM"
          >
            <Zap className="h-3.5 w-3.5" />
            <span>{effectivePerfMode ? '效能模式：開' : '效能模式'}</span>
          </button>

          <button
            type="button"
            onClick={() => void runSelfCheck()}
            className="flex items-center gap-1 rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-2.5 py-1.5 text-xs font-medium text-cyan-200 hover:bg-cyan-500/25"
          >
            <ShieldCheck className="h-3.5 w-3.5" />
            自檢
          </button>

          <button
            type="button"
            onClick={() => void fetch('/api/jarvis/emergency-stop', { method: 'POST' })}
            className="flex items-center gap-1 rounded border border-rose-500/60 bg-rose-600/20 px-2 py-1 text-xs font-semibold text-rose-200 hover:bg-rose-600/35"
            title="緊急停止（Ctrl+Alt+Shift+J）"
          >
            <OctagonX className="h-3.5 w-3.5" />
            <span className="hidden xl:inline">急停</span>
          </button>

          <button
            type="button"
            onClick={() => {
              setSettingsInitialTab('audio');
              setSettingsOpen(true);
            }}
            className="flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:border-cyan-500/40 hover:text-white"
            title="音訊與廣東話語音設定"
          >
            <Settings className="h-3.5 w-3.5" />
            設定
          </button>
          <button
            type="button"
            onClick={toggleFullscreen}
            className="rounded-lg border border-slate-700 bg-slate-800 p-1.5 text-slate-300 hover:text-white"
            title="切換全螢幕"
          >
            {isFullscreen ? <Minimize2 className="h-4 w-4" /> : <Maximize2 className="h-4 w-4" />}
          </button>
        </div>
      </header>

      {modelError && (
        <div className="rounded-lg border border-rose-500/60 bg-rose-950/70 px-3 py-1.5 text-xs text-rose-200">
          模型載入失敗（真實錯誤）：{modelError}
        </div>
      )}

      {modelsData?.active_model?.source === 'web_bridge' &&
        (!webBridgeStatus.extension_connected ||
          !webBridgeStatus.providers_online.includes(modelsData.active_model.id.replace('web-bridge:', ''))) && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-500/50 bg-amber-950/40 px-3 py-1.5 text-xs text-amber-200">
            <span>
              {!webBridgeStatus.extension_connected
                ? '未偵測到 Chrome 橋接擴充功能：請於 Chrome 載入 jarvis-chrome-bridge 資料夾。'
                : `擴充功能已連線，但未偵測到 ${modelsData.active_model.id.replace('web-bridge:', '').toUpperCase()} 視窗或分頁。`}
            </span>
            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                onClick={() => void fetch('/api/jarvis/web-bridge/open-chrome-extensions', { method: 'POST' })}
                className="rounded border border-cyan-500/40 bg-cyan-500/15 px-2 py-0.5 text-[11px] font-semibold text-cyan-200 hover:bg-cyan-500/25"
              >
                1. 開啟 Chrome 擴充功能頁
              </button>
              <button
                type="button"
                onClick={() => void fetch('/api/jarvis/web-bridge/open-extensions-folder', { method: 'POST' })}
                className="rounded border border-slate-700 bg-slate-800 px-2 py-0.5 text-[11px] font-semibold text-slate-200 hover:bg-slate-700"
              >
                2. 開啟擴充功能資料夾
              </button>
              <button
                type="button"
                onClick={() =>
                  void fetch('/api/jarvis/web-bridge/open-provider', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ provider: modelsData.active_model?.id.replace('web-bridge:', '') || 'gemini' }),
                  })
                }
                className="rounded border border-emerald-500/40 bg-emerald-500/15 px-2 py-0.5 text-[11px] font-semibold text-emerald-200 hover:bg-emerald-500/25"
              >
                開啟 Gemini 桌面程式
              </button>
              <button
                type="button"
                onClick={() => {
                  setSettingsInitialTab('cloud');
                  setSettingsOpen(true);
                }}
                className="rounded border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 text-[11px] font-semibold text-amber-200 hover:bg-amber-500/25"
              >
                設定說明
              </button>
            </div>
          </div>
        )}

      {/* 主工作區：左欄切換 + 中央檢視 + 右側 AI 助理 */}
      <div className="relative z-10 grid min-h-0 flex-1 grid-cols-12 gap-2.5">
        {/* 左側：工作區切換 + 未來感遙測 HUD + Webcam 手勢小窗 */}
        <aside className="z-10 col-span-2 flex min-h-0 flex-col gap-2.5 [container-name:sidebar] [container-type:size]">
          <div className="jarvis-workspaces jarvis-chamfer jarvis-corner-ticks shrink-0 flex flex-col gap-1 p-2.5">
            <div className="jarvis-font-mono mb-1 text-[10px] font-semibold uppercase tracking-widest text-cyan-400/75">
              工作區切換
            </div>
            {WORKSPACES.map((ws) => {
              const Icon = ws.icon;
              const active = workspace === ws.id;
              return (
                <button
                  key={ws.id}
                  title={ws.label}
                  aria-label={ws.label}
                  type="button"
                  onClick={() => setWorkspace(ws.id)}
                  className={`relative flex items-center gap-2 rounded px-3 py-2 text-left text-xs font-semibold transition ${
                    active
                      ? 'bg-cyan-500/15 text-cyan-200 shadow-[inset_3px_0_0_#22d3ee]'
                      : 'text-slate-300 hover:bg-slate-900/70'
                  }`}
                >
                  <Icon className="h-4 w-4 shrink-0" />
                  <span className="truncate">{ws.label}</span>
                </button>
              );
            })}
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto">
            <SidebarTelemetryHUD
              metrics={metrics}
              agents={agents}
              performanceMode={effectivePerfMode}
              onOpenAgentsWorkspace={() => setWorkspace('agents')}
            />
          </div>

          <WebcamGesturePiP
            projectionVisible={workspace === '3d' || (workspace === 'holo' && !(activeVisual && deckSubView === 'data'))}
            cameraOn={cameraOn}
            micOn={micOn}
            onToggleCamera={() => setCameraOn((v) => !v)}
            onToggleMic={() => setMicOn((v) => !v)}
            onGestureRotate={handleGestureRotate}
            onGestureZoom={adjustZoom}
            onGestureExplode={handleGestureExplode}
            onGestureAssemble={handleGestureAssemble}
            onGestureWaveWorkspace={handleGestureWaveWorkspace}
          />
        </aside>

        {/* 中央：全息指揮艙 / 3D / Agent 監控 / 模型管理 / 指令紀錄 */}
        <main className="col-span-7 min-h-0">
          {workspace === 'holo' && (
            activeVisual && deckSubView === 'data' ? (
              <HoloVisualHUD
                activeVisual={activeVisual}
                history={visualHistory}
                onSelectVisual={(v) => {
                  setActiveVisual(v);
                  setDeckSubView('data');
                }}
                onBackTo3D={() => setDeckSubView('core')}
              />
            ) : (
              <Viewport3D
                zoom={zoom}
                onZoom={adjustZoom}
                cameraOn={cameraOn}
                explodeTarget={explodeTarget}
                rotateDelta={rotateDelta}
                visualState={visualState}
                performanceMode={effectivePerfMode}
                audioController={audioCtrlRef.current}
                micEnabled={micOn}
                headerBadge="全息指揮艙 // 核心投影台"
                hasDataVisual={Boolean(activeVisual)}
                onSwitchToData={() => setDeckSubView('data')}
                onExplosionChange={setExplodeTarget}
                onRotateStep={() => setRotateDelta((p) => ({ dx: 0.9, dy: 0.1, seq: p.seq + 1 }))}
                onResetRequest={() => {
                  setZoom(1);
                  setExplodeTarget(0);
                  setRotateDelta((p) => ({ dx: 0, dy: 0, seq: p.seq + 1 }));
                }}
              />
            )
          )}
          {workspace === '3d' && (
            <Viewport3D
              zoom={zoom}
              onZoom={adjustZoom}
              cameraOn={cameraOn}
              explodeTarget={explodeTarget}
              rotateDelta={rotateDelta}
              visualState={visualState}
              performanceMode={effectivePerfMode}
              audioController={audioCtrlRef.current}
              micEnabled={micOn}
              onExplosionChange={setExplodeTarget}
              onRotateStep={() => setRotateDelta((p) => ({ dx: 0.9, dy: 0.1, seq: p.seq + 1 }))}
              onResetRequest={() => {
                setZoom(1);
                setExplodeTarget(0);
                setRotateDelta((p) => ({ dx: 0, dy: 0, seq: p.seq + 1 }));
              }}
            />
          )}
          {workspace === 'agents' && (
            <AgentTelemetryView metrics={metrics} agents={agents} onCycleAgentStatus={handleCycleAgentStatus} />
          )}
          {workspace === 'models' && (
            <ModelManagerView
              modelsData={modelsData}
              busyModelId={busyModelId}
              onSelectModel={handleSelectModel}
              onUnload={handleUnloadModel}
              onCancelDownload={handleCancelDownload}
            />
          )}
          {workspace === 'logs' && (
            <div className="flex h-full flex-col gap-2 overflow-y-auto rounded-xl border border-cyan-500/25 bg-slate-950/80 p-4">
              <h2 className="text-base font-bold text-cyan-200">白名單與 OpenUltron Pilot 指令紀錄</h2>
              {actionsLog.length === 0 && <div className="text-xs text-slate-400">暫無指令紀錄</div>}
              {actionsLog.slice().reverse().map((item, i) => (
                <div key={`${item.ts}-${i}`} className="rounded-lg border border-slate-800 bg-slate-900/70 p-2.5 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-cyan-200">{item.title}</span>
                    <span className="text-[11px] text-slate-400">{item.ts} · {item.status}</span>
                  </div>
                  <div className="mt-1 text-slate-300">{item.detail}</div>
                </div>
              ))}
            </div>
          )}
        </main>

        {/* 右側：AI 助理面板（狀態燈列 + 對話氣泡） */}
        <aside className="jarvis-chamfer jarvis-corner-ticks col-span-3 flex min-h-0 flex-col gap-2.5 p-3">
          <div className="grid grid-cols-1 gap-1.5 text-xs">
            <div className="flex items-center gap-2 rounded border border-slate-800/90 bg-slate-950/75 px-2.5 py-1.5">
              <span className={`h-2 w-2 shrink-0 rounded-full ${recording ? 'bg-emerald-400 animate-ping' : 'bg-cyan-400'}`} />
              <span className="shrink-0 text-[10px] font-semibold text-cyan-400">聽到</span>
              <span className="min-w-0 flex-1 truncate text-slate-200">{heardText}</span>
            </div>
            <div className="relative flex items-center gap-2 overflow-hidden rounded border border-slate-800/90 bg-slate-950/75 px-2.5 py-1.5">
              {visualState === 'thinking' && !effectivePerfMode && (
                <span className="jarvis-scan-x pointer-events-none absolute inset-y-0 left-0 w-1/3 bg-gradient-to-r from-transparent via-amber-400/20 to-transparent" />
              )}
              <span className={`h-2 w-2 shrink-0 rounded-full ${visualState === 'thinking' ? 'bg-amber-400 animate-pulse' : 'bg-amber-500/60'}`} />
              <span className="shrink-0 text-[10px] font-semibold text-amber-400">準備</span>
              <span className="min-w-0 flex-1 truncate text-slate-200">{plannedText}</span>
            </div>
            <div className="flex items-center gap-2 rounded border border-slate-800/90 bg-slate-950/75 px-2.5 py-1.5">
              <span className={`h-2 w-2 shrink-0 rounded-full ${lastRealError ? 'bg-rose-500' : 'bg-emerald-400'}`} />
              <span className="shrink-0 text-[10px] font-semibold text-emerald-400">完成</span>
              <span className="min-w-0 flex-1 truncate text-slate-200">{doneText}</span>
            </div>
          </div>

          {lastRealError && (
            <div className="flex items-start justify-between gap-2 rounded border border-rose-500/50 bg-rose-950/60 px-2.5 py-1.5 text-[11px] text-rose-200">
              <span className="break-all">真實錯誤：{lastRealError}</span>
              <button type="button" onClick={() => setLastRealError('')} className="shrink-0 text-rose-300 hover:text-white">×</button>
            </div>
          )}

          <div className="min-h-0 flex-1 space-y-2 overflow-y-auto rounded border border-slate-800/80 bg-slate-950/55 p-2.5">
            {messages.length === 0 && (
              <div className="mt-8 text-center text-xs text-slate-500">
                你好 Marco！請喺下方講廣東話或者輸入問題。
              </div>
            )}
            {messages.map((m) => (
              <div
                key={m.id}
                className={`rounded p-2.5 text-xs leading-relaxed ${
                  m.role === 'user'
                    ? 'ml-8 border border-cyan-400/45 bg-cyan-500/15 text-cyan-50'
                    : 'mr-4 border border-cyan-500/20 bg-slate-900/85 text-slate-100'
                }`}
              >
                <div className="whitespace-pre-wrap">{m.text}</div>
                {m.role === 'assistant' && (
                  <div className="mt-1.5 flex items-center justify-between text-[10px] text-slate-400">
                    <span className="jarvis-font-mono">
                      {m.model ? `${m.model} · ${m.elapsed_ms ?? 0} ms` : ''}
                      {m.route_reason ? ` · ${m.route_reason}` : ''}
                    </span>
                    <div className="flex items-center gap-1">
                      {m.plan_id && (
                        <button
                          type="button"
                          onClick={async () => {
                            const r = await fetch(`/api/jarvis/plans/${encodeURIComponent(m.plan_id!)}/undo`, { method: 'POST' });
                            const d = await r.json().catch(() => ({}));
                            setMessages((prev) => [
                              ...prev,
                              { id: `${Date.now()}-undo`, role: 'assistant', text: `已還原 ${d.restored ?? 0} 項檔案操作（錯誤 ${d.errors ?? 0} 項）。` },
                            ]);
                          }}
                          className="rounded border border-amber-500/40 bg-amber-500/10 px-1.5 py-0.5 text-[10px] text-amber-200 hover:bg-amber-500/20"
                        >
                          還原
                        </button>
                      )}
                      {m.visual && (
                        <button
                          type="button"
                          onClick={() => {
                            setActiveVisual(m.visual!);
                            setWorkspace('holo');
                          }}
                          className="flex items-center gap-1 rounded border border-cyan-500/40 bg-cyan-500/10 px-1.5 py-0.5 text-[10px] text-cyan-300 hover:bg-cyan-500/20"
                        >
                          <BarChart3 className="h-3 w-3" />
                          投影圖表
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => void playCantoneseTTS(m.spoken_text || m.text, true)}
                        className="flex items-center gap-1 rounded border border-slate-700 bg-slate-900/80 px-1.5 py-0.5 text-[10px] text-emerald-300 hover:border-emerald-500/40"
                      >
                        <Volume2 className="h-3 w-3" />
                        朗讀
                      </button>
                    </div>
                  </div>
                )}
              </div>
            ))}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              const txt = inputText;
              setInputText('');
              void sendPrompt(txt);
            }}
            className="flex items-center gap-2"
          >
            <input
              type="text"
              value={inputText}
              onChange={(e) => setInputText(e.target.value)}
              placeholder="輸入廣東話指令或問題..."
              className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100 outline-none focus:border-cyan-500"
            />
            <button
              type="submit"
              disabled={sending || !inputText.trim()}
              className="rounded-lg bg-cyan-500 p-2 text-slate-950 hover:bg-cyan-400 disabled:opacity-40"
            >
              <Send className="h-4 w-4" />
            </button>
          </form>
        </aside>
      </div>

      {/* 底部：語音波形 + 廣東話字幕 */}
      <VoiceSubtitleBar
        recording={recording}
        micEnabled={micOn}
        selectedMicLabel={selectedMicLabel}
        subtitle={subtitle}
        ttsStatus={ttsStatus}
        ttsPhase={ttsPhase}
        ttsMuted={ttsMuted}
        visualState={visualState}
        performanceMode={effectivePerfMode}
        audioController={audioCtrlRef.current}
        onToggleMuted={toggleVoiceDisabled}
        onStartTalk={() => void handleStartTalk()}
        onStopTalk={() => void handleStopTalk()}
        stream={micStream}
        wakeWordEnabled={wakeWordEnabled}
        wakeWordListening={wakeWordListening}
        wakeWord={wakeWordText}
        onToggleWakeWord={toggleWakeWord}
      />

      <SettingsModal
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        selectedMicId={selectedMicId}
        onSelectMic={(id, label) => {
          setSelectedMicId(id);
          setSelectedMicLabel(label);
          localStorage.setItem('jarvis_mic_id', id);
          localStorage.setItem('jarvis_mic_label', label);
          void fetch('/api/jarvis/preferences', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ selected_mic_id: id, selected_mic_label: label }),
          });
        }}
        ttsAutoPlay={ttsAutoPlay}
        ttsMuted={ttsMuted}
        onToggleAutoPlay={() => {
          const next = !ttsAutoPlay;
          setTtsAutoPlay(next);
          localStorage.setItem('jarvis_tts_autoplay', String(next));
          void fetch('/api/jarvis/preferences', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ tts_auto_play: next }),
          });
        }}
        onToggleMuted={() => {
          const next = !ttsMuted;
          setTtsMuted(next);
          localStorage.setItem('jarvis_tts_muted', String(next));
          void fetch('/api/jarvis/preferences', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ tts_muted: next }),
          });
        }}
        ttsStatus={ttsStatus}
        ttsMode={ttsMode}
        onSelectTtsMode={(mode) => {
          setTtsMode(mode);
          void fetch('/api/jarvis/preferences', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ tts_mode: mode }),
          }).then(() => refreshState());
        }}
        ttsEdgeVoice={ttsEdgeVoice}
        ttsGeminiVoice={ttsGeminiVoice}
        ttsSapiVoice={ttsSapiVoice}
        onSelectEdgeVoice={(voice) => {
          setTtsEdgeVoice(voice);
          void fetch('/api/jarvis/preferences', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ tts_edge_voice: voice }),
          }).then(() => refreshState());
        }}
        onSelectGeminiVoice={(voice) => {
          setTtsGeminiVoice(voice);
          void fetch('/api/jarvis/preferences', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ tts_gemini_voice: voice }),
          }).then(() => refreshState());
        }}
        onSelectSapiVoice={(voice) => {
          setTtsSapiVoice(voice);
          void fetch('/api/jarvis/preferences', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ tts_sapi_voice: voice }),
          }).then(() => refreshState());
        }}
        onTestCantoneseTTS={() => void playCantoneseTTS('你好 Marco，廣東話語音回饋已經正常運作。', true)}
        webSearchEnabled={webSearchEnabled}
        onToggleWebSearch={() => {
          const next = !webSearchEnabled;
          setWebSearchEnabled(next);
          void fetch('/api/jarvis/preferences', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ web_search_enabled: next }),
          });
        }}
        folderRules={folderRules}
        onSaveFolderRules={(rules) => {
          setFolderRules(rules);
          void fetch('/api/jarvis/folder-permissions', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ rules }),
          });
        }}
        cloudProviders={cloudProviders}
        activeModelId={activeModelId}
        onSetDefaultCloudProvider={async (id) => {
          const r = await fetch('/api/jarvis/models/load', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ model_id: id }),
          });
          if (r.ok) {
            setDoneText(`已設為預設模型：${id}`);
            await refreshState();
          }
        }}
        onSaveCloudProvider={async (id, patch) => {
          const r = await fetch('/api/jarvis/cloud-providers', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ id, ...patch }),
          });
          if (r.ok) {
            const d = await r.json();
            setCloudProviders(d.providers || []);
            await refreshState();
          }
        }}
        webBridgeStatus={webBridgeStatus}
        initialTab={settingsInitialTab}
        continuousMode={continuousMode}
        onToggleContinuous={() => {
          const next = !continuousMode;
          setContinuousMode(next);
          localStorage.setItem('jarvis_continuous', String(next));
          void fetch('/api/jarvis/preferences', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ continuous_mode: next }),
          });
        }}
        bargeIn={bargeIn}
        onToggleBargeIn={() => {
          const next = !bargeIn;
          setBargeIn(next);
          localStorage.setItem('jarvis_barge_in', String(next));
          void fetch('/api/jarvis/preferences', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ barge_in: next }),
          });
        }}
        vadSensitivity={vadSensitivity}
        onChangeVadSensitivity={(v) => {
          setVadSensitivity(v);
          localStorage.setItem('jarvis_vad_sens', String(v));
          void fetch('/api/jarvis/preferences', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ vad_sensitivity: v }),
          });
        }}
        models={modelsData?.models ?? []}
        onPrivacyChanged={(m) => setPrivacyMode(m)}
        wakeWordEnabled={wakeWordEnabled}
        onToggleWakeWord={toggleWakeWord}
      />

      <PlanPreviewModal
        plan={planPreview}
        onApprove={async (stepIds) => {
          if (!planPreview) return;
          const pid = planPreview.plan_id;
          setPlanPreview(null);
          setPlannedText('執行多步驟操作中...');
          const r = await fetch(`/api/jarvis/plans/${encodeURIComponent(pid)}/approve`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ step_ids: stepIds }),
          });
          const d = await r.json().catch(() => ({}));
          setDoneText(`已完成 ${d.done ?? 0} 項，失敗 ${d.errors ?? 0} 項`);
          setMessages((prev) => [
            ...prev,
            {
              id: `${Date.now()}-pl`,
              role: 'assistant',
              text: `已完成 ${d.done ?? 0} 項，失敗 ${d.errors ?? 0} 項。`,
              plan_id: pid,
            },
          ]);
        }}
        onCancel={async () => {
          if (!planPreview) return;
          const pid = planPreview.plan_id;
          setPlanPreview(null);
          await fetch(`/api/jarvis/plans/${encodeURIComponent(pid)}/cancel`, { method: 'POST' });
          setDoneText('已取消多步驟操作');
        }}
      />

      <DownloadConfirmModal
        preview={downloadPreview}
        onConfirm={() => void handleConfirmDownload()}
        onCancel={() => setDownloadPreview(null)}
      />
      <PilotConfirmModal
        action={pendingAction}
        onConfirm={() => void handleConfirmPilot(true)}
        onCancel={() => void handleConfirmPilot(false)}
      />
      <SelfCheckModal report={checkReport} onClose={() => setCheckReport(null)} />
    </div>
  );
}
