import { useEffect, useRef } from 'react';
import { jarvisFetch } from './apiClient';
import { playWakeChime, thresholdFromSensitivity, WakeWordListener } from './wavRecorder';

interface UseWakeWordOpts {
  listening: boolean;
  selectedMicId: string;
  vadSensitivity: number;
  ttsMuted: boolean;
  onHeard?: (info: { text: string; matched: boolean; engine?: string }) => void;
  onWoken: (info: { wakeWord: string; command: string }) => void;
}

export function useWakeWord({
  listening,
  selectedMicId,
  vadSensitivity,
  ttsMuted,
  onHeard,
  onWoken,
}: UseWakeWordOpts) {
  const ttsMutedRef = useRef(ttsMuted);
  const onHeardRef = useRef(onHeard);
  const onWokenRef = useRef(onWoken);
  useEffect(() => { ttsMutedRef.current = ttsMuted; }, [ttsMuted]);
  useEffect(() => { onHeardRef.current = onHeard; }, [onHeard]);
  useEffect(() => { onWokenRef.current = onWoken; }, [onWoken]);

  useEffect(() => {
    if (!listening) return;
    const listener = new WakeWordListener();
    void listener.start({
      deviceId: selectedMicId || undefined,
      threshold: Math.max(0.012, thresholdFromSensitivity(vadSensitivity) * 0.9),
      onBurst: async (wav) => {
        const fd = new FormData();
        fd.append('file', wav, 'wake.wav');
        try {
          const r = await jarvisFetch('/api/jarvis/wake/check', { method: 'POST', body: fd });
          if (!r.ok) return;
          const data = await r.json();
          const heard = typeof data.text === 'string' ? data.text.trim() : '';
          if (heard) {
            onHeardRef.current?.({
              text: heard,
              matched: Boolean(data.matched),
              engine: data.engine,
            });
          }
          if (!data.matched) return;
          listener.setCooldown(1500);
          if (!ttsMutedRef.current) playWakeChime();
          onWokenRef.current({
            wakeWord: data.wake_word || 'Jarvis',
            command: data.command || '',
          });
        } catch {
          // ignore transient network errors
        }
      },
    });
    return () => listener.stop();
  }, [listening, selectedMicId, vadSensitivity]);
}
