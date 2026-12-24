import { useEffect, useRef } from 'react';
import type {
  ActionLogItem,
  AgentItem,
  ModelsResponse,
  PrivacyMode,
  TelemetryMetrics,
  TTSStatus,
} from './types';

interface SSEHandlers {
  onMetrics: (m: TelemetryMetrics) => void;
  onAgents: (a: AgentItem[]) => void;
  onModels: (m: ModelsResponse) => void;
  onActions: (a: ActionLogItem[]) => void;
  onTts: (t: TTSStatus) => void;
  onWebBridge: (w: { extension_connected: boolean; providers_online: string[]; tabs?: { provider: string; title: string }[] }) => void;
  onDownload: (prog: { id: string; status: string; percent?: number }) => void;
  onPrivacy: (mode: PrivacyMode) => void;
  onToggleTalkHotkey: () => void;
  onEmergencyStop: (cancelled: number) => void;
  onRoutineResult: (d: Record<string, unknown>) => void;
  onFolderWatch: (d: { path: string; new_files?: string[]; count: number }) => void;
  onUiUpdated?: (version: number) => void;
}

export function useJarvisSSE(handlers: SSEHandlers) {
  const ref = useRef(handlers);
  const lastMetricsAtRef = useRef(0);
  useEffect(() => {
    ref.current = handlers;
  }, [handlers]);

  useEffect(() => {
    const es = new EventSource('/api/jarvis/events');
    es.addEventListener('metrics', (e) => {
      try {
        const now = Date.now();
        if (now - lastMetricsAtRef.current < 1000) return;
        lastMetricsAtRef.current = now;
        ref.current.onMetrics(JSON.parse((e as MessageEvent).data));
      } catch { /* ignore */ }
    });
    es.addEventListener('agents', (e) => {
      try {
        const d = JSON.parse((e as MessageEvent).data);
        ref.current.onAgents(d.agents || []);
      } catch { /* ignore */ }
    });
    es.addEventListener('models', (e) => {
      try { ref.current.onModels(JSON.parse((e as MessageEvent).data)); } catch { /* ignore */ }
    });
    es.addEventListener('actions', (e) => {
      try { ref.current.onActions(JSON.parse((e as MessageEvent).data)); } catch { /* ignore */ }
    });
    es.addEventListener('tts', (e) => {
      try { ref.current.onTts(JSON.parse((e as MessageEvent).data)); } catch { /* ignore */ }
    });
    es.addEventListener('web_bridge', (e) => {
      try { ref.current.onWebBridge(JSON.parse((e as MessageEvent).data)); } catch { /* ignore */ }
    });
    es.addEventListener('download', (e) => {
      try { ref.current.onDownload(JSON.parse((e as MessageEvent).data)); } catch { /* ignore */ }
    });
    es.addEventListener('privacy', (e) => {
      try {
        const d = JSON.parse((e as MessageEvent).data);
        if (d.mode) ref.current.onPrivacy(d.mode as PrivacyMode);
      } catch { /* ignore */ }
    });
    es.addEventListener('hotkey', (e) => {
      try {
        const d = JSON.parse((e as MessageEvent).data);
        if (d.action === 'toggle_talk') ref.current.onToggleTalkHotkey();
      } catch { /* ignore */ }
    });
    es.addEventListener('emergency_stop', (e) => {
      try {
        const d = JSON.parse((e as MessageEvent).data);
        ref.current.onEmergencyStop(Number(d.cancelled ?? 0));
      } catch { /* ignore */ }
    });
    es.addEventListener('routine_result', (e) => {
      try { ref.current.onRoutineResult(JSON.parse((e as MessageEvent).data)); } catch { /* ignore */ }
    });
    es.addEventListener('folder_watch', (e) => {
      try { ref.current.onFolderWatch(JSON.parse((e as MessageEvent).data)); } catch { /* ignore */ }
    });
    es.addEventListener('ui_updated', (e) => {
      try {
        const d = JSON.parse((e as MessageEvent).data);
        ref.current.onUiUpdated?.(Number(d.version ?? Date.now()));
      } catch { /* ignore */ }
    });
    return () => es.close();
  }, []);
}
