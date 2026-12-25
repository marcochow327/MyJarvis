import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  BarChart3,
  Check,
  Copy,
  Cpu,
  Download,
  History,
  ImagePlus,
  Monitor,
  Plus,
  Radar,
  Send,
  Sparkles,
  Square,
  Trash2,
  Volume2,
  X,
  type LucideIcon,
} from 'lucide-react';
import { AgentTelemetryView } from '../components/jarvis/AgentTelemetryView';
import { ActivityCenter } from '../components/jarvis/ActivityCenter';
import { AudioReactiveController } from '../components/jarvis/audioReactive';
import { jarvisFetch } from '../components/jarvis/apiClient';
import { DeckBackdropCanvas } from '../components/jarvis/DeckBackdropCanvas';
import { EcosystemWorkspace } from '../components/jarvis/EcosystemWorkspace';
import { HoloVisualHUD } from '../components/jarvis/HoloVisualHUD';
import { SidebarTelemetryHUD } from '../components/jarvis/SidebarTelemetryHUD';
import { TopBar } from '../components/jarvis/TopBar';
import { useJarvisSSE } from '../components/jarvis/useJarvisSSE';
import { useVoicePipeline } from '../components/jarvis/useVoicePipeline';
import { useWakeWord } from '../components/jarvis/useWakeWord';
import {
  DownloadConfirmModal,
  type DownloadPreview,
  PilotConfirmModal,
  PlanPreviewModal,
  SelfCheckModal,
} from '../components/jarvis/Modals';
import { SettingsModal } from '../components/jarvis/SettingsModal';
import { SkillsWorkspace } from '../components/jarvis/SkillsWorkspace';
import { ModelManagerView } from '../components/jarvis/ModelManagerView';
import { useJarvisStore } from '../components/jarvis/stores/useJarvisStore';
import { useJarvisPrefsStore } from '../components/jarvis/stores/useJarvisPrefsStore';
import type {
  AgentItem,
  ChatMessage,
  HoloVisual,
  JarvisVisualState,
  LocalModelItem,
  PendingAction,
  PlanPreview,
  WorkspaceId,
} from '../components/jarvis/types';
import { Viewport3D } from '../components/jarvis/Viewport3D';
import { VoiceSubtitleBar } from '../components/jarvis/VoiceSubtitleBar';
import { WebcamGesturePiP } from '../components/jarvis/WebcamGesturePiP';
import { clampZoom } from '../components/jarvis/handControls';
import { shouldAutoEnablePerformanceMode } from '../components/jarvis/resourcePolicy';

const WORKSPACES: { id: WorkspaceId; label: string; icon: LucideIcon }[] = [
  { id: 'holo', label: '全息指揮艙', icon: Radar },
  { id: 'agents', label: 'Agent 與系統監控', icon: Activity },
  { id: 'skills', label: 'Agent / 技能呼叫', icon: Sparkles },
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
  const {
    workspace, setWorkspace,
    deckSubView, setDeckSubView,
    modelsData, setModelsData,
    busyModelId, setBusyModelId,
    modelError, setModelError,
    metrics, setMetrics,
    agents, setAgents,
    actionsLog, setActionsLog,
    ttsStatus, setTtsStatus,
    webBridgeStatus, setWebBridgeStatus,
    cloudProviders, setCloudProviders,
    folderRules, setFolderRules,
    privacyMode, setPrivacyMode,
    visualHistory, pushVisual,
    activeVisual, setActiveVisual,
    conversations, setConversations,
    activeConversationId, setActiveConversationId,
    messages, setMessages,
    attachedImages, setAttachedImages,
    sending, setSending,
    heardText, setHeardText,
    plannedText, setPlannedText,
    doneText, setDoneText,
    subtitle, setSubtitle,
    lastRealError, setLastRealError,
    errorFlash, setErrorFlash,
    answeringPulse, setAnsweringPulse,
  } = useJarvisStore();

  const {
    performanceMode, setPerformanceMode,
    selectedMicId, selectedMicLabel, setSelectedMic,
    ttsAutoPlay, setTtsAutoPlay,
    ttsMuted, setTtsMuted,
    ttsMode, setTtsMode,
    ttsEdgeVoice, setTtsEdgeVoice,
    ttsGeminiVoice, setTtsGeminiVoice,
    ttsSapiVoice, setTtsSapiVoice,
    webSearchEnabled, setWebSearchEnabled,
    knowledgeRagEnabled, setKnowledgeRagEnabled,
    continuousMode, setContinuousMode,
    bargeIn, setBargeIn,
    vadSensitivity, setVadSensitivity,
    wakeWordEnabled, setWakeWordEnabled,
    wakeWordText,
    kwsStrictMode, setKwsStrictMode,
    userDisplayName,
    chromeBridgeDir,
    hydrateFromState,
  } = useJarvisPrefsStore();

  const [prefersReducedMotion, setPrefersReducedMotion] = useState(false);
  const [copyFeedback, setCopyFeedback] = useState<{
    messageId: string;
    status: 'copied' | 'error';
  } | null>(null);
  const [inputText, setInputText] = useState('');
  const chatAbortControllerRef = useRef<AbortController | null>(null);
  const imageInputRef = useRef<HTMLInputElement | null>(null);
  const copyTimerRef = useRef<number | null>(null);
  const answeringTimerRef = useRef<number | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const copyMessage = useCallback(async (message: ChatMessage) => {
    try {
      await navigator.clipboard.writeText(message.text);
      const feedback = { messageId: message.id, status: 'copied' as const };
      setCopyFeedback(feedback);
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
      copyTimerRef.current = window.setTimeout(() => {
        copyTimerRef.current = null;
        setCopyFeedback((current) => current === feedback ? null : current);
      }, 1800);
    } catch (error) {
      console.error('Failed to copy Jarvis message', error);
      setCopyFeedback({ messageId: message.id, status: 'error' });
    }
  }, []);

  const [explodeTarget, setExplodeTarget] = useState(0);
  const [zoom, setZoom] = useState(1);
  const adjustZoom = useCallback((factor: number) => {
    setZoom((current) => clampZoom(current * factor));
  }, []);
  const [rotateDelta, setRotateDelta] = useState({ dx: 0, dy: 0, seq: 0 });
  const [spinImpulse, setSpinImpulse] = useState({ vx: 0, vy: 0, seq: 0 });
  const [cameraOn, setCameraOn] = useState(false);
  const [micOn, setMicOn] = useState(true);

  const [downloadPreview, setDownloadPreview] = useState<DownloadPreview | null>(null);
  const [pendingAction, setPendingAction] = useState<PendingAction | null>(null);
  const [checkReport, setCheckReport] = useState<{ ok: boolean; items: { name: string; ok: boolean; detail: string; severity?: string }[] } | null>(null);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settingsInitialTab, setSettingsInitialTab] = useState<'audio' | 'cloud' | 'search' | 'folders' | 'knowledge' | 'privacy' | 'memory' | 'routines'>('audio');
  const [planPreview, setPlanPreview] = useState<PlanPreview | null>(null);
  const [fallbackOffer, setFallbackOffer] = useState<{
    prompt: string;
    candidates: { id: string; name: string; source: string }[];
  } | null>(null);
  const sendPromptRef = useRef<(text: string) => Promise<void>>(async () => {});
  const audioCtrlRef = useRef<AudioReactiveController | null>(null);
  const uiReloadingRef = useRef(false);
  if (!audioCtrlRef.current) {
    audioCtrlRef.current = new AudioReactiveController();
  }

  const refreshConversations = useCallback(async () => {
    const r = await jarvisFetch('/api/jarvis/conversations');
    if (!r.ok) return;
    const d = await r.json();
    setConversations(d.items || []);
  }, [setConversations]);

  const loadConversation = useCallback(async (convId: string) => {
    const r = await jarvisFetch(`/api/jarvis/conversations/${encodeURIComponent(convId)}`);
    if (!r.ok) return;
    const d = await r.json();
    const conv = d.conversation;
    if (!conv) return;
    setActiveConversationId(conv.id);
    setMessages(
      (conv.messages || []).map((m: Record<string, any>) => ({
        id: String(m.id),
        role: m.role === 'user' ? 'user' : 'assistant',
        text: String(m.text || ''),
        spoken_text: m.spoken_text ? String(m.spoken_text) : undefined,
        visual: m.visual || null,
        model: m.model ? String(m.model) : undefined,
        elapsed_ms: typeof m.elapsed_ms === 'number' ? m.elapsed_ms : undefined,
        plan_id: m.plan_id ? String(m.plan_id) : undefined,
        route_reason: m.route_reason ? String(m.route_reason) : undefined,
        thoughts: m.thoughts ? String(m.thoughts) : undefined,
        steps: Array.isArray(m.steps) ? m.steps : undefined,
      })),
    );
  }, [setActiveConversationId, setMessages]);

  const handleNewConversation = useCallback(async () => {
    const r = await jarvisFetch('/api/jarvis/conversations', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title: '新對話' }),
    });
    if (!r.ok) return;
    const d = await r.json();
    if (d.item?.id) {
      setActiveConversationId(d.item.id);
      setMessages([]);
      await refreshConversations();
    }
  }, [refreshConversations, setActiveConversationId, setMessages]);

  const handleExportConversation = useCallback(async () => {
    if (!activeConversationId) return;
    const r = await jarvisFetch(`/api/jarvis/conversations/${encodeURIComponent(activeConversationId)}/export`);
    if (!r.ok) return;
    const d = await r.json();
    const blob = new Blob([String(d.markdown || '')], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = String(d.filename || `myjarvis-${activeConversationId}.md`);
    a.click();
    URL.revokeObjectURL(url);
  }, [activeConversationId]);

  const handleDeleteConversation = useCallback(async () => {
    if (!activeConversationId) return;
    await jarvisFetch(`/api/jarvis/conversations/${encodeURIComponent(activeConversationId)}`, {
      method: 'DELETE',
    });
    setActiveConversationId(null);
    setMessages([]);
    await refreshConversations();
  }, [activeConversationId, refreshConversations, setActiveConversationId, setMessages]);

  const refreshState = useCallback(async () => {
    const r = await jarvisFetch('/api/jarvis/state');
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
    if (typeof p.workspace === 'string') {
      setWorkspace(
        p.workspace === 'ecosystem'
          ? 'ecosystem'
          : (WORKSPACES.find((ws) => ws.id === p.workspace)?.id ?? 'holo'),
      );
    }
    if (typeof data.privacy_mode === 'string') setPrivacyMode(data.privacy_mode as 'strict' | 'guarded' | 'standard');
    hydrateFromState(data);
  }, [
    hydrateFromState,
    setActionsLog,
    setCloudProviders,
    setFolderRules,
    setModelError,
    setModelsData,
    setPrivacyMode,
    setTtsStatus,
    setWebBridgeStatus,
    setWorkspace,
  ]);

  useEffect(() => {
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    setPrefersReducedMotion(mq.matches);
    const onChange = (e: MediaQueryListEvent) => setPrefersReducedMotion(e.matches);
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);



  useEffect(() => {
    return () => {
      chatAbortControllerRef.current?.abort();
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
      if (answeringTimerRef.current !== null) window.clearTimeout(answeringTimerRef.current);
      audioCtrlRef.current?.dispose();
    };
  }, []);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: sending ? 'auto' : 'smooth', block: 'end' });
  }, [messages, sending]);

  const triggerError = useCallback((msg: string) => {
    setLastRealError(msg);
    setErrorFlash(true);
    window.setTimeout(() => setErrorFlash(false), 1000);
  }, []);

  useEffect(() => {
    void refreshState();
    void refreshConversations();
  }, [refreshConversations, refreshState]);

  const {
    recording,
    micStream,
    ttsPhase,
    enqueueSentence,
    playCantoneseTTS,
    stopAllTts,
    handleStartTalk,
    handleStopTalk,
    discardRecording,
  } = useVoicePipeline({
    micOn,
    selectedMicId,
    ttsAutoPlay,
    ttsMuted,
    continuousMode,
    bargeIn,
    vadSensitivity,
    hasPendingModal: Boolean(pendingAction || planPreview),
    audioController: audioCtrlRef.current,
    onSetTtsStatus: setTtsStatus,
    onSetHeardText: setHeardText,
    onSetPlannedText: setPlannedText,
    onSetDoneText: setDoneText,
    onSetSubtitle: setSubtitle,
    onTranscribed: async (text) => {
      await sendPromptRef.current(text);
    },
  });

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

  useJarvisSSE({
    onMetrics: setMetrics,
    onAgents: setAgents,
    onModels: (d) => {
      setModelsData(d);
      setModelError(d.last_error || '');
    },
    onActions: setActionsLog,
    onTts: setTtsStatus,
    onWebBridge: setWebBridgeStatus,
    onDownload: (prog) => {
      setModelsData((prev) => {
        if (!prev) return prev;
        return {
          ...prev,
          models: prev.models.map((m) =>
            m.id === prog.id ? { ...m, status: prog.status as LocalModelItem['status'], download_progress: prog as unknown as LocalModelItem['download_progress'] } : m,
          ),
        };
      });
    },
    onPrivacy: setPrivacyMode,
    onToggleTalkHotkey: () => {
      if (recording) {
        void handleStopTalk();
      } else {
        void handleStartTalk({ autoStop: true });
      }
    },
    onEmergencyStop: (cancelled) => {
      stopAllTts();
      discardRecording();
      setContinuousMode(false);
      setPendingAction(null);
      setPlanPreview(null);
      triggerError('已緊急停止所有動作');
      setMessages((prev) => [
        ...prev,
        { id: `${Date.now()}-em`, role: 'assistant', text: `🛑 已緊急停止所有動作（已取消 ${cancelled} 項待確認操作）。` },
      ]);
    },
    onRoutineResult: (d) => {
      const rName = (d.routine as { name?: string } | undefined)?.name || '例行任務';
      if (d.error) {
        setMessages((prev) => [
          ...prev,
          { id: `${Date.now()}-rt`, role: 'assistant', text: `〔例行任務：${rName}〕失敗：${String(d.error)}` },
        ]);
        return;
      }
      const reply = String(d.reply || '');
      const vis = d.visual as HoloVisual | undefined;
      const enrichedVisual: HoloVisual | null = vis
        ? { ...vis, id: `${Date.now()}-rv`, timestamp: new Date().toLocaleTimeString(), source_model: String(d.model || '') }
        : null;
      if (enrichedVisual) {
        pushVisual(enrichedVisual);
      }
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-rt`,
          role: 'assistant',
          text: `〔例行任務：${rName}〕\n${reply}`,
          spoken_text: String(d.spoken_text || reply),
          visual: enrichedVisual,
          model: String(d.model || ''),
          elapsed_ms: Number(d.elapsed_ms || 0),
        },
      ]);
    },
    onFolderWatch: (d) => {
      const files = (d.new_files || []).join(', ');
      setDoneText(`📂 ${d.path} 有 ${d.count} 個新檔案`);
      setMessages((prev) => [
        ...prev,
        { id: `${Date.now()}-fw`, role: 'assistant', text: `📂 ${d.path} 有 ${d.count} 個新檔案：${files}` },
      ]);
    },
    onUiUpdated: () => {
      if (uiReloadingRef.current) return;
      uiReloadingRef.current = true;
      void (async () => {
        try {
          if ('serviceWorker' in navigator) {
            const regs = await navigator.serviceWorker.getRegistrations();
            await Promise.all(regs.map((r) => r.unregister()));
          }
          if ('caches' in window) {
            const keys = await caches.keys();
            await Promise.all(keys.map((k) => caches.delete(k)));
          }
        } catch {
          // ignore cache cleanup errors
        } finally {
          window.location.reload();
        }
      })();
    },
  });

  const handleSelectModel = useCallback(async (model: LocalModelItem) => {
    if (model.status === 'not_downloaded') {
      const r = await jarvisFetch(`/api/jarvis/models/${encodeURIComponent(model.id)}/download-preview`);
      if (r.ok) {
        setDownloadPreview(await r.json());
      }
      return;
    }
    setBusyModelId(model.id);
    setModelError('');
    setPlannedText(`卸載舊模型並載入 ${model.name}`);
    try {
      const r = await jarvisFetch('/api/jarvis/models/load', {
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
    await jarvisFetch('/api/jarvis/models/unload', { method: 'POST' });
    setDoneText('已卸載目前模型，釋放 VRAM');
    await refreshState();
  }, [refreshState]);

  const handleConfirmDownload = useCallback(async () => {
    if (!downloadPreview) return;
    const id = downloadPreview.id;
    setDownloadPreview(null);
    await jarvisFetch('/api/jarvis/models/download', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ model_id: id }),
    });
    setDoneText(`開始下載 ${downloadPreview.name} 至 SSD`);
    await refreshState();
  }, [downloadPreview, refreshState]);

  const handleCancelDownload = useCallback(async (modelId: string) => {
    await jarvisFetch('/api/jarvis/models/download/cancel', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ model_id: modelId }),
    });
    setDoneText('已取消下載並清理暫存檔');
    await refreshState();
  }, [refreshState]);

  const sendPrompt = useCallback(async (text: string) => {
    const q = text.trim();
    if (!q || chatAbortControllerRef.current) return;
    const abortController = new AbortController();
    chatAbortControllerRef.current = abortController;
    const imagesToSend = [...attachedImages];
    setAttachedImages([]);
    setSending(true);
    setFallbackOffer(null);
    setHeardText(q);
    setSubtitle(q);
    setPlannedText('分析指令與模型推論中...');
    const streamMsgId = `${Date.now()}-a`;
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-u`, role: 'user', text: q, images: imagesToSend.length ? imagesToSend : undefined },
      { id: streamMsgId, role: 'assistant', text: '' },
    ]);

    try {
      const history = messages
        .filter((m) => m.text.trim().length > 0)
        .slice(-16)
        .map((m) => ({ role: m.role, content: m.text }));
      const r = await jarvisFetch('/api/jarvis/chat/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          text: q,
          history,
          speak: true,
          conversation_id: activeConversationId,
          images: imagesToSend,
        }),
        signal: abortController.signal,
      });
      if (!r.ok || !r.body) {
        const errData = await r.json().catch(() => ({}));
        throw new Error(errData.detail || '串流推論失敗');
      }

      const reader = r.body.getReader();
      const dec = new TextDecoder();
      let buf = '';
      let currentEv = 'message';
      let gotSentenceTts = false;

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        const parts = buf.split('\n');
        buf = parts.pop() || '';
        for (const rawLine of parts) {
          const ln = rawLine.trimEnd();
          if (!ln) {
            currentEv = 'message';
            continue;
          }
          if (ln.startsWith('event:')) {
            currentEv = ln.slice(6).trim();
          } else if (ln.startsWith('data:')) {
            const dataStr = ln.slice(5).trim();
            if (!dataStr) continue;
            let payload: Record<string, any>;
            try {
              payload = JSON.parse(dataStr);
            } catch {
              continue;
            }
            if (currentEv === 'step' && payload.id) {
              setMessages((prev) =>
                prev.map((m) => {
                  if (m.id !== streamMsgId) return m;
                  const steps = [...(m.steps ?? [])];
                  const idx = steps.findIndex((s) => s.id === payload.id);
                  const nextStep = {
                    id: String(payload.id),
                    label: String(payload.label || ''),
                    status: (payload.status || 'running') as 'pending' | 'running' | 'done' | 'error',
                    detail: payload.detail ? String(payload.detail) : undefined,
                  };
                  if (idx >= 0) steps[idx] = nextStep;
                  else steps.push(nextStep);
                  return { ...m, steps };
                }),
              );
            } else if (currentEv === 'thought' && payload.delta) {
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === streamMsgId ? { ...m, thoughts: (m.thoughts ?? '') + String(payload.delta) } : m,
                ),
              );
            } else if (currentEv === 'tool_start') {
              const sks = Array.isArray(payload.skills) ? payload.skills.join(', ') : '';
              setPlannedText(sks ? `執行本機技能：${sks}...` : '執行本機技能中...');
            } else if (currentEv === 'tool_done') {
              const sks = Array.isArray(payload.skills) ? payload.skills.join(', ') : '';
              setPlannedText(sks ? `已完成技能：${sks}，整理回覆中...` : '已完成技能，整理回覆中...');
            } else if (currentEv === 'delta' && payload.delta) {
              setMessages((prev) =>
                prev.map((m) => (m.id === streamMsgId ? { ...m, text: m.text + String(payload.delta) } : m)),
              );
            } else if (currentEv === 'sentence' && payload.sentence) {
              gotSentenceTts = true;
              enqueueSentence(String(payload.sentence));
            } else if (currentEv === 'error') {
              setFallbackOffer({
                prompt: q,
                candidates: Array.isArray(payload.fallback_candidates) ? payload.fallback_candidates : [],
              });
              throw new Error(payload.detail || '推論失敗');
            } else if (currentEv === 'complete') {
              if (payload.tts) setTtsStatus(payload.tts);
              if (payload.kind === 'confirm_required' && payload.pending_action) {
                setMessages((prev) => prev.filter((m) => m.id !== streamMsgId));
                setPendingAction(payload.pending_action);
                setPlannedText(`等待確認：${payload.pending_action.title}`);
                setDoneText('未確認前不執行');
                return;
              }
              if (payload.kind === 'plan_preview' && payload.plan) {
                setMessages((prev) => prev.filter((m) => m.id !== streamMsgId));
                setPlanPreview(payload.plan);
                setPlannedText(`等待批核：${payload.plan.title}`);
                setDoneText('未批核前不執行');
                return;
              }
              if (payload.kind === 'whitelist' && payload.ui_event) {
                const ev = payload.ui_event;
                if (ev.type === 'control_3d') {
                  if (ev.action === 'explode') setExplodeTarget(1);
                  if (ev.action === 'assemble') setExplodeTarget(0);
                  if (ev.action === 'rotate') setRotateDelta((p) => ({ dx: 0.9, dy: 0.15, seq: p.seq + 1 }));
                } else if (ev.type === 'switch_workspace') {
                  const target = WORKSPACES.find((ws) => ws.id === ev.workspace);
                  if (target) setWorkspace(target.id);
                } else if (ev.type === 'switch_model') {
                  const found = modelsData?.models.find((m) => m.id === ev.model_id);
                  if (found) void handleSelectModel(found);
                }
              }
              const reply = String(payload.reply || '');
              const enrichedVisual: HoloVisual | null = payload.visual
                ? {
                    ...payload.visual,
                    id: `${Date.now()}-v`,
                    timestamp: new Date().toLocaleTimeString(),
                    source_model: payload.model,
                  }
                : null;
              if (enrichedVisual) {
                pushVisual(enrichedVisual);
              }
              if (typeof payload.conversation_id === 'string' && payload.conversation_id) {
                setActiveConversationId(payload.conversation_id);
                void refreshConversations();
              }
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === streamMsgId
                    ? {
                        ...m,
                        text: reply,
                        spoken_text: payload.spoken_text || reply,
                        visual: enrichedVisual,
                        model: payload.model,
                        elapsed_ms: payload.elapsed_ms,
                        route_reason: payload.route_reason,
                        steps: Array.isArray(payload.steps) ? payload.steps : m.steps,
                        thoughts: typeof payload.thoughts === 'string' && payload.thoughts ? payload.thoughts : m.thoughts,
                      }
                    : m,
                ),
              );
              setDoneText(`已回覆（${payload.elapsed_ms ?? 0} ms）`);
              setAnsweringPulse(true);
              if (answeringTimerRef.current !== null) window.clearTimeout(answeringTimerRef.current);
              answeringTimerRef.current = window.setTimeout(() => {
                answeringTimerRef.current = null;
                setAnsweringPulse(false);
              }, 2200);
              const toSpeak = payload.spoken_text || reply;
              if (!gotSentenceTts && toSpeak && !ttsMuted && ttsAutoPlay) {
                void playCantoneseTTS(toSpeak);
              }
            }
          }
        }
      }
    } catch (err) {
      if (abortController.signal.aborted) {
        setMessages((prev) =>
          prev.map((m) =>
            m.id === streamMsgId
              ? { ...m, text: m.text ? `${m.text}\n\n（已停止生成）` : '已停止生成' }
              : m,
          ),
        );
        setPlannedText('已停止');
        setDoneText('已停止 AI 回覆');
        return;
      }
      const msg = err instanceof Error ? err.message : String(err);
      triggerError(msg);
      setMessages((prev) =>
        prev.map((m) => (m.id === streamMsgId ? { ...m, text: `錯誤：${msg}` } : m)),
      );
      setDoneText(`發生錯誤：${msg}`);
    } finally {
      if (chatAbortControllerRef.current === abortController) {
        chatAbortControllerRef.current = null;
        setSending(false);
      }
    }
  }, [
    activeConversationId,
    attachedImages,
    enqueueSentence,
    handleSelectModel,
    messages,
    modelsData?.models,
    playCantoneseTTS,
    pushVisual,
    refreshConversations,
    setActiveConversationId,
    setAttachedImages,
    setDoneText,
    setHeardText,
    setMessages,
    setPlannedText,
    setSending,
    setSubtitle,
    setTtsStatus,
    triggerError,
    ttsAutoPlay,
    ttsMuted,
  ]);

  const stopPrompt = useCallback(() => {
    const controller = chatAbortControllerRef.current;
    if (!controller) return;
    controller.abort();
    stopAllTts();
  }, [stopAllTts]);

  const handleConfirmPilot = useCallback(async (approved: boolean) => {
    if (!pendingAction) return;
    const id = pendingAction.action_id;
    setPendingAction(null);
    setPlannedText(approved ? '執行 MyJarvis Pilot 中...' : '已取消操作');
    const r = await jarvisFetch(`/api/jarvis/actions/${id}/confirm`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ approved }),
    });
    const data = await r.json();
    setDoneText(data.reply || (approved ? 'Pilot 完成' : '已取消'));
    const vis = data.visual as HoloVisual | undefined;
    const enrichedVisual: HoloVisual | null = vis
      ? { ...vis, id: `${Date.now()}-pv`, timestamp: new Date().toLocaleTimeString() }
      : null;
    if (enrichedVisual) {
      pushVisual(enrichedVisual);
    }
    setMessages((prev) => [
      ...prev,
      { id: `${Date.now()}-p`, role: 'assistant', text: data.reply || '', visual: enrichedVisual },
    ]);
  }, [pendingAction]);

  useEffect(() => {
    sendPromptRef.current = sendPrompt;
  }, [sendPrompt]);

  const wakeWordListening = wakeWordEnabled && !recording;
  useWakeWord({
    listening: wakeWordListening,
    selectedMicId,
    vadSensitivity,
    ttsMuted,
    onHeard: ({ text, matched }) => {
      if (!text) return;
      setSubtitle(matched ? text : `監聽：${text}`);
    },
    onWoken: ({ wakeWord, command }) => {
      setMicOn(true);
      setHeardText(`已喚醒（${wakeWord}）`);
      if (command) {
        setSubtitle(command);
        void sendPromptRef.current(command);
      } else {
        setSubtitle('');
        void handleStartTalk({ autoStop: true, wakeActivated: true });
      }
    },
  });

  const toggleWakeWord = useCallback(() => {
    const next = !wakeWordEnabled;
    setWakeWordEnabled(next);
    localStorage.setItem('jarvis_wake_word', String(next));
    void jarvisFetch('/api/jarvis/preferences', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ wake_word_enabled: next }),
    });
  }, [wakeWordEnabled]);

  const handleGestureRotate = useCallback((dx: number, dy: number) => {
    setRotateDelta((p) => ({ dx, dy, seq: p.seq + 1 }));
  }, []);

  const handleGestureWaveWorkspace = useCallback(() => {
    const prev = useJarvisStore.getState().workspace;
    const idx = WORKSPACES.findIndex((w) => w.id === prev);
    setWorkspace(WORKSPACES[(idx + 1) % WORKSPACES.length].id);
  }, [setWorkspace]);

  const handleCycleAgentStatus = useCallback(async (ag: AgentItem) => {
    const order: AgentItem['status'][] = ['idle', 'working', 'waiting', 'done'];
    const next = order[(order.indexOf(ag.status) + 1) % order.length];
    await jarvisFetch('/api/jarvis/agents', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: ag.id, status: next }),
    });
  }, []);

  const runSelfCheck = useCallback(async () => {
    const r = await jarvisFetch('/api/jarvis/check');
    if (r.ok) setCheckReport(await r.json());
  }, []);

  const handleGestureExplode = useCallback(() => setExplodeTarget(1), []);
  const handleGestureAssemble = useCallback(() => setExplodeTarget(0), []);

  const toggleVoiceDisabled = useCallback(() => {
    const nextMuted = !ttsMuted;
    if (nextMuted) stopAllTts();
    setTtsMuted(nextMuted);
    setTtsAutoPlay(!nextMuted);
    localStorage.setItem('jarvis_tts_muted', String(nextMuted));
    localStorage.setItem('jarvis_tts_autoplay', String(!nextMuted));
    void jarvisFetch('/api/jarvis/preferences', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ tts_muted: nextMuted, tts_auto_play: !nextMuted }),
    });
  }, [ttsMuted, stopAllTts]);

  const toggleFullscreen = useCallback(() => {
    if (!document.fullscreenElement) {
      void document.documentElement.requestFullscreen().then(() => setIsFullscreen(true)).catch(() => {});
    } else {
      void document.exitFullscreen().then(() => setIsFullscreen(false)).catch(() => {});
    }
  }, []);

  const activeModelId = useMemo(() => modelsData?.active_model?.id ?? '', [modelsData]);
  const effectivePerfMode = performanceMode || prefersReducedMotion || shouldAutoEnablePerformanceMode(metrics);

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
      <TopBar
        visualState={visualState}
        stateMeta={stMeta}
        privacyMode={privacyMode}
        webSearchEnabled={webSearchEnabled}
        ecosystemActive={workspace === 'ecosystem'}
        onOpenEcosystem={() => setWorkspace(workspace === 'ecosystem' ? 'holo' : 'ecosystem')}
        onToggleWebSearch={() => {
          const next = !webSearchEnabled;
          setWebSearchEnabled(next);
          void jarvisFetch('/api/jarvis/preferences', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ web_search_enabled: next }),
          });
        }}
        modelsData={modelsData}
        activeModelId={activeModelId}
        busyModelId={busyModelId}
        onSelectModel={(found) => void handleSelectModel(found)}
        effectivePerfMode={effectivePerfMode}
        onTogglePerfMode={() => {
          const next = !performanceMode;
          setPerformanceMode(next);
          localStorage.setItem('jarvis_perf_mode', String(next));
          void jarvisFetch('/api/jarvis/preferences', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ performance_mode: next }),
          });
        }}
        onRunSelfCheck={() => void runSelfCheck()}
        onOpenSettings={(tab) => {
          setSettingsInitialTab(tab);
          setSettingsOpen(true);
        }}
        isFullscreen={isFullscreen}
        onToggleFullscreen={toggleFullscreen}
      />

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
                onClick={() => void jarvisFetch('/api/jarvis/web-bridge/open-chrome-extensions', { method: 'POST' })}
                className="rounded border border-cyan-500/40 bg-cyan-500/15 px-2 py-0.5 text-[11px] font-semibold text-cyan-200 hover:bg-cyan-500/25"
              >
                1. 開啟 Chrome 擴充功能頁
              </button>
              <button
                type="button"
                onClick={() => void jarvisFetch('/api/jarvis/web-bridge/open-extensions-folder', { method: 'POST' })}
                className="rounded border border-slate-700 bg-slate-800 px-2 py-0.5 text-[11px] font-semibold text-slate-200 hover:bg-slate-700"
              >
                2. 開啟擴充功能資料夾
              </button>
              <button
                type="button"
                onClick={() =>
                  void jarvisFetch('/api/jarvis/web-bridge/open-provider', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ provider: modelsData.active_model?.id.replace('web-bridge:', '') || 'gemini' }),
                  })
                }
                className="rounded border border-emerald-500/40 bg-emerald-500/15 px-2 py-0.5 text-[11px] font-semibold text-emerald-200 hover:bg-emerald-500/25"
              >
                開啟 {(modelsData.active_model?.id.replace('web-bridge:', '') || 'gemini').toUpperCase()} 視窗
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
              performanceMode={effectivePerfMode}
            />
          </div>

          <WebcamGesturePiP
            projectionVisible={workspace === 'holo' && !(activeVisual && deckSubView === 'data')}
            cameraOn={cameraOn}
            micOn={micOn}
            onToggleCamera={() => setCameraOn((v) => !v)}
            onToggleMic={() => setMicOn((v) => !v)}
            onGestureRotate={handleGestureRotate}
            onGestureZoom={adjustZoom}
            onGestureExplodeLevel={setExplodeTarget}
            onGestureSpin={(vx, vy) => setSpinImpulse((p) => ({ vx, vy, seq: p.seq + 1 }))}
            onGestureExplode={handleGestureExplode}
            onGestureAssemble={handleGestureAssemble}
            onGestureWaveWorkspace={handleGestureWaveWorkspace}
          />
        </aside>

        {/* 中央：全息指揮艙 / Agent 監控 / 模型管理 / 指令紀錄 */}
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
                onBackToCore={() => setDeckSubView('core')}
              />
            ) : (
              <Viewport3D
                zoom={zoom}
                onZoom={adjustZoom}
                cameraOn={cameraOn}
                explodeTarget={explodeTarget}
                rotateDelta={rotateDelta}
                spinImpulse={spinImpulse}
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
          {workspace === 'agents' && (
            <AgentTelemetryView
              metrics={metrics}
              agents={agents}
              onCycleAgentStatus={handleCycleAgentStatus}
              performanceMode={effectivePerfMode}
              onEnablePerformanceMode={() => {
                setPerformanceMode(true);
                localStorage.setItem('jarvis_perf_mode', 'true');
              }}
            />
          )}
          {workspace === 'skills' && (
            <SkillsWorkspace
              privacyMode={privacyMode}
              onSendResultToChat={(summary) => void sendPrompt(summary)}
              onProjectVisual={(v) => {
                pushVisual(v);
                setDeckSubView('data');
                setWorkspace('holo');
              }}
            />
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
            <ActivityCenter
              actions={actionsLog}
              messages={messages}
              onRetry={(text) => void sendPrompt(text)}
              onClear={() => setActionsLog([])}
            />
          )}
          {workspace === 'ecosystem' && (
            <EcosystemWorkspace
              activeModelName={modelsData?.active_model?.name || ''}
              privacyMode={privacyMode}
              onSummarizeDiff={(prompt) => void sendPrompt(prompt)}
            />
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

          <div className="flex items-center gap-1.5 rounded border border-slate-800/90 bg-slate-950/75 px-2 py-1 text-[11px]">
            <select
              aria-label="切換對話"
              value={activeConversationId ?? ''}
              onChange={(e) => {
                const cid = e.target.value;
                if (cid) {
                  void loadConversation(cid);
                } else {
                  setActiveConversationId(null);
                  setMessages([]);
                }
              }}
              className="min-w-0 flex-1 bg-transparent text-slate-200 outline-none"
            >
              <option value="" className="bg-slate-950">目前對話（未命名）</option>
              {conversations.map((c) => (
                <option key={c.id} value={c.id} className="bg-slate-950">
                  {c.title} ({c.message_count})
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={() => void handleNewConversation()}
              title="新增對話"
              className="rounded border border-cyan-500/40 bg-cyan-500/15 p-1 text-cyan-200 hover:bg-cyan-500/25"
            >
              <Plus className="h-3 w-3" />
            </button>
            <button
              type="button"
              disabled={!activeConversationId}
              onClick={() => void handleExportConversation()}
              title="匯出 Markdown"
              className="rounded border border-slate-700 bg-slate-800 p-1 text-slate-200 hover:bg-slate-700 disabled:opacity-40"
            >
              <Download className="h-3 w-3" />
            </button>
            <button
              type="button"
              disabled={!activeConversationId}
              onClick={() => void handleDeleteConversation()}
              title="刪除對話"
              className="rounded border border-rose-500/40 bg-rose-500/15 p-1 text-rose-200 hover:bg-rose-500/25 disabled:opacity-40"
            >
              <Trash2 className="h-3 w-3" />
            </button>
          </div>

          <div className="min-h-0 flex-1 space-y-2 overflow-y-auto rounded border border-slate-800/80 bg-slate-950/55 p-2.5">
            {messages.length === 0 && (
              <div className="mt-8 text-center text-xs text-slate-500">
                {userDisplayName && userDisplayName !== '用家' ? `你好 ${userDisplayName}！` : '你好！'}請喺下方講廣東話或者輸入問題。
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
                <div className="mb-1.5 flex flex-col gap-1">
                  {m.role === 'assistant' && m.steps && m.steps.length > 0 && (
                    <div className="rounded border border-cyan-500/20 bg-slate-950/60 px-2 py-1 text-[10px] text-slate-300">
                      {m.steps.map((st) => (
                        <div key={st.id} className="flex items-center gap-1.5 py-0.5">
                          <span
                            className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                              st.status === 'done'
                                ? 'bg-emerald-400'
                                : st.status === 'error'
                                  ? 'bg-rose-400'
                                  : 'bg-amber-400 animate-pulse'
                            }`}
                          />
                          <span className="truncate">{st.label}</span>
                          {st.detail && <span className="ml-auto shrink-0 text-slate-500">{st.detail}</span>}
                        </div>
                      ))}
                    </div>
                  )}
                  {m.role === 'assistant' && m.thoughts && m.thoughts.trim().length > 0 && (
                    <details className="rounded border border-violet-500/25 bg-violet-950/20 px-2 py-1 text-[10px] text-violet-200/90">
                      <summary className="cursor-pointer select-none font-medium text-violet-300">
                        思考過程
                      </summary>
                      <div className="mt-1 max-h-40 overflow-y-auto whitespace-pre-wrap break-words text-violet-100/80">
                        {m.thoughts}
                      </div>
                    </details>
                  )}
                </div>
                <div className="whitespace-pre-wrap break-words select-text">{m.text}</div>
                <div className="mt-1.5 flex items-center justify-between gap-2 text-[10px] text-slate-400">
                  {m.role === 'assistant' ? (
                    <span className="jarvis-font-mono">
                      {m.model ? `${m.model} · ${m.elapsed_ms ?? 0} ms` : ''}
                      {m.route_reason ? ` · ${m.route_reason}` : ''}
                    </span>
                  ) : <span />}
                  <div className="flex items-center gap-1">
                    {m.role === 'assistant' && (
                      <>
                      {m.plan_id && (
                        <button
                          type="button"
                          onClick={async () => {
                            const r = await jarvisFetch(`/api/jarvis/plans/${encodeURIComponent(m.plan_id!)}/undo`, { method: 'POST' });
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
                            setDeckSubView('data');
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
                      <button
                        type="button"
                        title="讚好（記錄為優質範例）"
                        onClick={() => {
                          const idx = messages.findIndex((x) => x.id === m.id);
                          const prevUser = messages.slice(0, idx).reverse().find((x) => x.role === 'user');
                          void jarvisFetch('/api/jarvis/feedback', {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({ rating: 'up', prompt: prevUser?.text || '', reply: m.text, model: m.model || '' }),
                          });
                        }}
                        className="rounded border border-slate-700 bg-slate-900/80 px-1.5 py-0.5 text-[10px] text-slate-300 hover:border-emerald-500/40 hover:text-emerald-300"
                      >
                        👍
                      </button>
                      <button
                        type="button"
                        title="需改進（記錄至本機訓練佇列）"
                        onClick={() => {
                          const idx = messages.findIndex((x) => x.id === m.id);
                          const prevUser = messages.slice(0, idx).reverse().find((x) => x.role === 'user');
                          void jarvisFetch('/api/jarvis/feedback', {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({ rating: 'down', prompt: prevUser?.text || '', reply: m.text, model: m.model || '' }),
                          });
                        }}
                        className="rounded border border-slate-700 bg-slate-900/80 px-1.5 py-0.5 text-[10px] text-slate-300 hover:border-rose-500/40 hover:text-rose-300"
                      >
                        👎
                      </button>
                      </>
                    )}
                    <button
                      type="button"
                      onClick={() => void copyMessage(m)}
                      aria-label={
                        copyFeedback?.messageId === m.id
                          ? copyFeedback.status === 'copied' ? '已複製訊息' : '複製失敗'
                          : '複製訊息'
                      }
                      title={
                        copyFeedback?.messageId === m.id
                          ? copyFeedback.status === 'copied' ? '已複製' : '複製失敗，請確認剪貼簿權限'
                          : '複製訊息'
                      }
                      className={`flex items-center gap-1 rounded border px-1.5 py-0.5 transition-colors ${
                        copyFeedback?.messageId === m.id && copyFeedback.status === 'error'
                          ? 'border-rose-500/40 text-rose-300'
                          : 'border-slate-700 text-slate-400 hover:border-cyan-400/40 hover:text-cyan-200'
                      }`}
                    >
                      {copyFeedback?.messageId === m.id && copyFeedback.status === 'copied'
                        ? <Check className="h-3 w-3" />
                        : <Copy className="h-3 w-3" />}
                      {copyFeedback?.messageId === m.id
                        ? copyFeedback.status === 'copied' ? '已複製' : '複製失敗'
                        : '複製'}
                    </button>
                  </div>
                </div>
              </div>
            ))}
            <div ref={messagesEndRef} />
          </div>

          {fallbackOffer && fallbackOffer.candidates.length > 0 && (
            <div className="mb-2 rounded-lg border border-amber-500/45 bg-amber-950/35 p-2.5 text-xs">
              <div className="mb-1.5 font-semibold text-amber-200">
                模型回應失敗（不會自動切換），要唔要改用其他模型重試？
              </div>
              <div className="flex flex-wrap gap-1.5">
                {fallbackOffer.candidates.map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    onClick={async () => {
                      const promptToRetry = fallbackOffer.prompt;
                      setFallbackOffer(null);
                      const r = await jarvisFetch('/api/jarvis/models/load', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ model_id: c.id }),
                      });
                      if (r.ok) {
                        await refreshState();
                        void sendPrompt(promptToRetry);
                      }
                    }}
                    className="rounded border border-cyan-500/45 bg-cyan-500/15 px-2 py-1 text-[11px] font-medium text-cyan-200 hover:bg-cyan-500/25"
                  >
                    改用 {c.name}
                  </button>
                ))}
                <button
                  type="button"
                  onClick={() => setFallbackOffer(null)}
                  className="rounded border border-slate-700 px-2 py-1 text-[11px] text-slate-400 hover:text-slate-200"
                >
                  取消
                </button>
              </div>
            </div>
          )}

          {attachedImages.length > 0 && (
            <div className="flex flex-wrap gap-1.5 rounded border border-slate-800 bg-slate-950/75 p-1.5">
              {attachedImages.map((src, idx) => (
                <div key={idx} className="relative h-12 w-12 overflow-hidden rounded border border-cyan-500/40">
                  <img src={src} alt={`附件 ${idx + 1}`} className="h-full w-full object-cover" />
                  <button
                    type="button"
                    onClick={() => setAttachedImages((prev) => prev.filter((_, i) => i !== idx))}
                    className="absolute right-0.5 top-0.5 rounded-full bg-black/75 p-0.5 text-white hover:bg-rose-600"
                    title="移除圖片"
                  >
                    <X className="h-2.5 w-2.5" />
                  </button>
                </div>
              ))}
            </div>
          )}

          <form
            onSubmit={(e) => {
              e.preventDefault();
              const txt = inputText;
              setInputText('');
              void sendPrompt(txt);
            }}
            className="flex items-center gap-1.5"
          >
            <input
              ref={imageInputRef}
              type="file"
              accept="image/*"
              multiple
              className="hidden"
              onChange={(e) => {
                const files = Array.from(e.target.files || []).slice(0, 4);
                e.target.value = '';
                files.forEach((file) => {
                  const reader = new FileReader();
                  reader.onload = () => {
                    if (typeof reader.result === 'string') {
                      setAttachedImages((prev) => [...prev, reader.result as string].slice(0, 4));
                    }
                  };
                  reader.readAsDataURL(file);
                });
              }}
            />
            <button
              type="button"
              disabled={sending}
              onClick={() => imageInputRef.current?.click()}
              title="附加圖片（多模態視覺）"
              className="rounded-lg border border-slate-700 bg-slate-900 p-2 text-slate-300 hover:border-cyan-500/40 hover:text-cyan-200 disabled:opacity-40"
            >
              <ImagePlus className="h-4 w-4" />
            </button>
            <button
              type="button"
              disabled={sending}
              onClick={async () => {
                const r = await jarvisFetch('/api/jarvis/vision/capture-screen', { method: 'POST' });
                if (r.ok) {
                  const d = await r.json();
                  if (typeof d.image === 'string') {
                    setAttachedImages((prev) => [...prev, d.image].slice(0, 4));
                  }
                } else {
                  const d = await r.json().catch(() => ({}));
                  triggerError(d.detail || '螢幕截圖失敗');
                }
              }}
              title="擷取螢幕畫面"
              className="rounded-lg border border-slate-700 bg-slate-900 p-2 text-slate-300 hover:border-cyan-500/40 hover:text-cyan-200 disabled:opacity-40"
            >
              <Monitor className="h-4 w-4" />
            </button>
            <input
              type="text"
              value={inputText}
              onChange={(e) => setInputText(e.target.value)}
              disabled={sending}
              placeholder="輸入廣東話指令或問題..."
              className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-100 outline-none focus:border-cyan-500"
            />
            {sending ? (
              <button
                type="button"
                onClick={stopPrompt}
                aria-label="停止 AI 回覆"
                title="停止 AI 回覆"
                className="rounded-lg border border-rose-400/60 bg-rose-600 p-2 text-white hover:bg-rose-500"
              >
                <Square className="h-4 w-4 fill-current" />
              </button>
            ) : (
              <button
                type="submit"
                disabled={!inputText.trim()}
                className="rounded-lg bg-cyan-500 p-2 text-slate-950 hover:bg-cyan-400 disabled:opacity-40"
              >
                <Send className="h-4 w-4" />
              </button>
            )}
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
          setSelectedMic(id, label);
          localStorage.setItem('jarvis_mic_id', id);
          localStorage.setItem('jarvis_mic_label', label);
          void jarvisFetch('/api/jarvis/preferences', {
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
          void jarvisFetch('/api/jarvis/preferences', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ tts_auto_play: next }),
          });
        }}
        onToggleMuted={() => {
          const next = !ttsMuted;
          setTtsMuted(next);
          localStorage.setItem('jarvis_tts_muted', String(next));
          void jarvisFetch('/api/jarvis/preferences', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ tts_muted: next }),
          });
        }}
        ttsStatus={ttsStatus}
        ttsMode={ttsMode}
        onSelectTtsMode={(mode) => {
          setTtsMode(mode);
          void jarvisFetch('/api/jarvis/preferences', {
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
          void jarvisFetch('/api/jarvis/preferences', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ tts_edge_voice: voice }),
          }).then(() => refreshState());
        }}
        onSelectGeminiVoice={(voice) => {
          setTtsGeminiVoice(voice);
          void jarvisFetch('/api/jarvis/preferences', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ tts_gemini_voice: voice }),
          }).then(() => refreshState());
        }}
        onSelectSapiVoice={(voice) => {
          setTtsSapiVoice(voice);
          void jarvisFetch('/api/jarvis/preferences', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ tts_sapi_voice: voice }),
          }).then(() => refreshState());
        }}
        onTestCantoneseTTS={() =>
          void playCantoneseTTS(
            userDisplayName && userDisplayName !== '用家'
              ? `你好 ${userDisplayName}，廣東話語音回饋已經正常運作。`
              : '你好，廣東話語音回饋已經正常運作。',
            true,
          )
        }
        webSearchEnabled={webSearchEnabled}
        onToggleWebSearch={() => {
          const next = !webSearchEnabled;
          setWebSearchEnabled(next);
          void jarvisFetch('/api/jarvis/preferences', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ web_search_enabled: next }),
          });
        }}
        folderRules={folderRules}
        onSaveFolderRules={(rules) => {
          setFolderRules(rules);
          void jarvisFetch('/api/jarvis/folder-permissions', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ rules }),
          });
        }}
        cloudProviders={cloudProviders}
        activeModelId={activeModelId}
        onSetDefaultCloudProvider={async (id) => {
          const r = await jarvisFetch('/api/jarvis/models/load', {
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
          const r = await jarvisFetch('/api/jarvis/cloud-providers', {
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
          void jarvisFetch('/api/jarvis/preferences', {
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
          void jarvisFetch('/api/jarvis/preferences', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ barge_in: next }),
          });
        }}
        vadSensitivity={vadSensitivity}
        onChangeVadSensitivity={(v) => {
          setVadSensitivity(v);
          localStorage.setItem('jarvis_vad_sens', String(v));
          void jarvisFetch('/api/jarvis/preferences', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ vad_sensitivity: v }),
          });
        }}
        models={modelsData?.models ?? []}
        onPrivacyChanged={(m) => setPrivacyMode(m)}
        wakeWordEnabled={wakeWordEnabled}
        onToggleWakeWord={toggleWakeWord}
        kwsStrictMode={kwsStrictMode}
        onToggleKwsStrictMode={() => {
          const next = !kwsStrictMode;
          setKwsStrictMode(next);
          void jarvisFetch('/api/jarvis/preferences', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ kws_strict_mode: next }),
          });
        }}
        knowledgeRagEnabled={knowledgeRagEnabled}
        onToggleKnowledgeRag={() => {
          const next = !knowledgeRagEnabled;
          setKnowledgeRagEnabled(next);
          void jarvisFetch('/api/jarvis/preferences', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ knowledge_rag_enabled: next }),
          });
        }}
        chromeBridgeDir={chromeBridgeDir}
      />

      <PlanPreviewModal
        plan={planPreview}
        onApprove={async (stepIds) => {
          if (!planPreview) return;
          const pid = planPreview.plan_id;
          setPlanPreview(null);
          setPlannedText('執行多步驟操作中...');
          const r = await jarvisFetch(`/api/jarvis/plans/${encodeURIComponent(pid)}/approve`, {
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
          await jarvisFetch(`/api/jarvis/plans/${encodeURIComponent(pid)}/cancel`, { method: 'POST' });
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
