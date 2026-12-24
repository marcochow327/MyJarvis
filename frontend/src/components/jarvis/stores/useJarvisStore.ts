import { create } from 'zustand';
import type { CloudProviderItem, FolderRule } from '../SettingsModal';
import type {
  ActionLogItem,
  AgentItem,
  ChatMessage,
  ConversationSummary,
  HoloVisual,
  ModelsResponse,
  PrivacyMode,
  TelemetryMetrics,
  TTSStatus,
  WorkspaceId,
} from '../types';

export interface WebBridgeStatusState {
  extension_connected: boolean;
  providers_online: string[];
  tabs?: { provider: string; title: string }[];
}

interface JarvisState {
  workspace: WorkspaceId;
  deckSubView: 'core' | 'data';
  modelsData: ModelsResponse | null;
  busyModelId: string | null;
  modelError: string;
  metrics: TelemetryMetrics | null;
  agents: AgentItem[];
  actionsLog: ActionLogItem[];
  ttsStatus: TTSStatus;
  webBridgeStatus: WebBridgeStatusState;
  cloudProviders: CloudProviderItem[];
  folderRules: FolderRule[];
  privacyMode: PrivacyMode;
  visualHistory: HoloVisual[];
  activeVisual: HoloVisual | null;
  conversations: ConversationSummary[];
  activeConversationId: string | null;
  messages: ChatMessage[];
  attachedImages: string[];
  sending: boolean;
  heardText: string;
  plannedText: string;
  doneText: string;
  subtitle: string;
  lastRealError: string;
  errorFlash: boolean;
  answeringPulse: boolean;

  setWorkspace: (w: WorkspaceId) => void;
  setDeckSubView: (v: 'core' | 'data') => void;
  setModelsData: (m: ModelsResponse | null | ((prev: ModelsResponse | null) => ModelsResponse | null)) => void;
  setBusyModelId: (id: string | null) => void;
  setModelError: (err: string) => void;
  setMetrics: (m: TelemetryMetrics | null) => void;
  setAgents: (a: AgentItem[]) => void;
  setActionsLog: (a: ActionLogItem[]) => void;
  setTtsStatus: (t: TTSStatus) => void;
  setWebBridgeStatus: (w: WebBridgeStatusState) => void;
  setCloudProviders: (c: CloudProviderItem[]) => void;
  setFolderRules: (r: FolderRule[]) => void;
  setPrivacyMode: (p: PrivacyMode) => void;
  pushVisual: (v: HoloVisual) => void;
  setActiveVisual: (v: HoloVisual | null) => void;
  setConversations: (c: ConversationSummary[]) => void;
  setActiveConversationId: (id: string | null) => void;
  setMessages: (m: ChatMessage[] | ((prev: ChatMessage[]) => ChatMessage[])) => void;
  setAttachedImages: (imgs: string[] | ((prev: string[]) => string[])) => void;
  setSending: (s: boolean) => void;
  setHeardText: (t: string) => void;
  setPlannedText: (t: string) => void;
  setDoneText: (t: string) => void;
  setSubtitle: (t: string) => void;
  setLastRealError: (e: string) => void;
  setErrorFlash: (f: boolean) => void;
  setAnsweringPulse: (p: boolean) => void;
}

export const useJarvisStore = create<JarvisState>((set) => ({
  workspace: 'holo',
  deckSubView: 'core',
  modelsData: null,
  busyModelId: null,
  modelError: '',
  metrics: null,
  agents: [],
  actionsLog: [],
  ttsStatus: { ready: false, mode: 'text_only', engine: 'cosyvoice' },
  webBridgeStatus: { extension_connected: false, providers_online: [] },
  cloudProviders: [],
  folderRules: [],
  privacyMode: 'guarded',
  visualHistory: [],
  activeVisual: null,
  conversations: [],
  activeConversationId: null,
  messages: [],
  attachedImages: [],
  sending: false,
  heardText: '等待語音或文字輸入...',
  plannedText: '待機中',
  doneText: '尚未執行任務',
  subtitle: '',
  lastRealError: '',
  errorFlash: false,
  answeringPulse: false,

  setWorkspace: (workspace) => set({ workspace }),
  setDeckSubView: (deckSubView) => set({ deckSubView }),
  setModelsData: (updater) =>
    set((s) => ({
      modelsData: typeof updater === 'function' ? updater(s.modelsData) : updater,
    })),
  setBusyModelId: (busyModelId) => set({ busyModelId }),
  setModelError: (modelError) => set({ modelError }),
  setMetrics: (metrics) => set({ metrics }),
  setAgents: (agents) => set({ agents }),
  setActionsLog: (actionsLog) => set({ actionsLog }),
  setTtsStatus: (ttsStatus) => set({ ttsStatus }),
  setWebBridgeStatus: (webBridgeStatus) => set({ webBridgeStatus }),
  setCloudProviders: (cloudProviders) => set({ cloudProviders }),
  setFolderRules: (folderRules) => set({ folderRules }),
  setPrivacyMode: (privacyMode) => set({ privacyMode }),
  pushVisual: (v) =>
    set((s) => ({
      visualHistory: [v, ...s.visualHistory].slice(0, 8),
      activeVisual: v,
      deckSubView: 'data',
      workspace: 'holo',
    })),
  setActiveVisual: (activeVisual) => set({ activeVisual }),
  setConversations: (conversations) => set({ conversations }),
  setActiveConversationId: (activeConversationId) => set({ activeConversationId }),
  setMessages: (updater) =>
    set((s) => ({
      messages: typeof updater === 'function' ? updater(s.messages) : updater,
    })),
  setAttachedImages: (updater) =>
    set((s) => ({
      attachedImages: typeof updater === 'function' ? updater(s.attachedImages) : updater,
    })),
  setSending: (sending) => set({ sending }),
  setHeardText: (heardText) => set({ heardText }),
  setPlannedText: (plannedText) => set({ plannedText }),
  setDoneText: (doneText) => set({ doneText }),
  setSubtitle: (subtitle) => set({ subtitle }),
  setLastRealError: (lastRealError) => set({ lastRealError }),
  setErrorFlash: (errorFlash) => set({ errorFlash }),
  setAnsweringPulse: (answeringPulse) => set({ answeringPulse }),
}));
