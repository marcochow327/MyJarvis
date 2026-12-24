import { create } from 'zustand';

export type TtsMode = 'auto' | 'edge_hk' | 'gemini_tts' | 'cosyvoice' | 'sapi_hk';

interface JarvisPrefsState {
  performanceMode: boolean;
  selectedMicId: string;
  selectedMicLabel: string;
  ttsAutoPlay: boolean;
  ttsMuted: boolean;
  ttsMode: TtsMode;
  ttsEdgeVoice: string;
  ttsGeminiVoice: string;
  ttsSapiVoice: string;
  webSearchEnabled: boolean;
  knowledgeRagEnabled: boolean;
  continuousMode: boolean;
  bargeIn: boolean;
  vadSensitivity: number;
  wakeWordEnabled: boolean;
  wakeWordText: string;
  kwsStrictMode: boolean;
  userDisplayName: string;
  chromeBridgeDir: string;

  setPerformanceMode: (v: boolean) => void;
  setSelectedMic: (id: string, label: string) => void;
  setTtsAutoPlay: (v: boolean) => void;
  setTtsMuted: (v: boolean) => void;
  setTtsMode: (v: TtsMode) => void;
  setTtsEdgeVoice: (v: string) => void;
  setTtsGeminiVoice: (v: string) => void;
  setTtsSapiVoice: (v: string) => void;
  setWebSearchEnabled: (v: boolean) => void;
  setKnowledgeRagEnabled: (v: boolean) => void;
  setContinuousMode: (v: boolean) => void;
  setBargeIn: (v: boolean) => void;
  setVadSensitivity: (v: number) => void;
  setWakeWordEnabled: (v: boolean) => void;
  setKwsStrictMode: (v: boolean) => void;
  hydrateFromState: (data: Record<string, any>) => void;
}

function readStorage(key: string, fallback = ''): string {
  try {
    return localStorage.getItem(key) ?? fallback;
  } catch {
    return fallback;
  }
}

export const useJarvisPrefsStore = create<JarvisPrefsState>((set) => ({
  performanceMode: readStorage('jarvis_perf_mode') === 'true',
  selectedMicId: readStorage('jarvis_mic_id'),
  selectedMicLabel: readStorage('jarvis_mic_label', '系統預設'),
  ttsAutoPlay: readStorage('jarvis_tts_autoplay', 'true') !== 'false',
  ttsMuted: readStorage('jarvis_tts_muted') === 'true',
  ttsMode: 'sapi_hk',
  ttsEdgeVoice: 'zh-HK-WanLungNeural',
  ttsGeminiVoice: 'Charon',
  ttsSapiVoice: 'Danny',
  webSearchEnabled: true,
  knowledgeRagEnabled: true,
  continuousMode: readStorage('jarvis_continuous') === 'true',
  bargeIn: readStorage('jarvis_barge_in', 'true') !== 'false',
  vadSensitivity: Number(readStorage('jarvis_vad_sens', '0.5')) || 0.5,
  wakeWordEnabled: readStorage('jarvis_wake_word', 'true') !== 'false',
  wakeWordText: 'Jarvis',
  kwsStrictMode: false,
  userDisplayName: '',
  chromeBridgeDir: '',

  setPerformanceMode: (performanceMode) => set({ performanceMode }),
  setSelectedMic: (selectedMicId, selectedMicLabel) => set({ selectedMicId, selectedMicLabel }),
  setTtsAutoPlay: (ttsAutoPlay) => set({ ttsAutoPlay }),
  setTtsMuted: (ttsMuted) => set({ ttsMuted }),
  setTtsMode: (ttsMode) => set({ ttsMode }),
  setTtsEdgeVoice: (ttsEdgeVoice) => set({ ttsEdgeVoice }),
  setTtsGeminiVoice: (ttsGeminiVoice) => set({ ttsGeminiVoice }),
  setTtsSapiVoice: (ttsSapiVoice) => set({ ttsSapiVoice }),
  setWebSearchEnabled: (webSearchEnabled) => set({ webSearchEnabled }),
  setKnowledgeRagEnabled: (knowledgeRagEnabled) => set({ knowledgeRagEnabled }),
  setContinuousMode: (continuousMode) => set({ continuousMode }),
  setBargeIn: (bargeIn) => set({ bargeIn }),
  setVadSensitivity: (vadSensitivity) => set({ vadSensitivity }),
  setWakeWordEnabled: (wakeWordEnabled) => set({ wakeWordEnabled }),
  setKwsStrictMode: (kwsStrictMode) => set({ kwsStrictMode }),
  hydrateFromState: (data) => {
    const p = (data.persisted || {}) as Record<string, any>;
    set((s) => ({
      selectedMicId: typeof p.selected_mic_id === 'string' ? p.selected_mic_id : s.selectedMicId,
      selectedMicLabel: typeof p.selected_mic_label === 'string' ? p.selected_mic_label : s.selectedMicLabel,
      ttsAutoPlay: typeof p.tts_auto_play === 'boolean' ? p.tts_auto_play : s.ttsAutoPlay,
      ttsMuted: typeof p.tts_muted === 'boolean' ? p.tts_muted : s.ttsMuted,
      ttsMode: typeof p.tts_mode === 'string' ? (p.tts_mode as TtsMode) : s.ttsMode,
      ttsEdgeVoice: typeof p.tts_edge_voice === 'string' ? p.tts_edge_voice : s.ttsEdgeVoice,
      ttsGeminiVoice: typeof p.tts_gemini_voice === 'string' ? p.tts_gemini_voice : s.ttsGeminiVoice,
      ttsSapiVoice: typeof p.tts_sapi_voice === 'string' ? p.tts_sapi_voice : s.ttsSapiVoice,
      webSearchEnabled: typeof p.web_search_enabled === 'boolean' ? p.web_search_enabled : s.webSearchEnabled,
      knowledgeRagEnabled:
        typeof p.knowledge_rag_enabled === 'boolean' ? p.knowledge_rag_enabled : s.knowledgeRagEnabled,
      performanceMode: typeof p.performance_mode === 'boolean' ? p.performance_mode : s.performanceMode,
      continuousMode: typeof p.continuous_mode === 'boolean' ? p.continuous_mode : s.continuousMode,
      bargeIn: typeof p.barge_in === 'boolean' ? p.barge_in : s.bargeIn,
      vadSensitivity: typeof p.vad_sensitivity === 'number' ? p.vad_sensitivity : s.vadSensitivity,
      wakeWordEnabled:
        typeof data.wake_word?.enabled === 'boolean' ? data.wake_word.enabled : s.wakeWordEnabled,
      wakeWordText:
        typeof data.wake_word?.word === 'string' && data.wake_word.word ? data.wake_word.word : s.wakeWordText,
      kwsStrictMode: typeof p.kws_strict_mode === 'boolean' ? p.kws_strict_mode : s.kwsStrictMode,
      userDisplayName:
        typeof data.user?.display_name === 'string' ? data.user.display_name : s.userDisplayName,
      chromeBridgeDir:
        typeof data.chrome_bridge_dir === 'string' ? data.chrome_bridge_dir : s.chromeBridgeDir,
    }));
  },
}));
