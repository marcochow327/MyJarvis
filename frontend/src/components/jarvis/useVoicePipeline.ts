import { useCallback, useEffect, useRef, useState } from 'react';
import type { AudioReactiveController } from './audioReactive';
import { jarvisFetch } from './apiClient';
import type { TTSStatus } from './types';
import { thresholdFromSensitivity, VoiceActivityMonitor, WavRecorder } from './wavRecorder';
import { isVoiceCancelPhrase, isVoiceFillerTranscript } from '../../lib/handsFree';

interface UseVoicePipelineOpts {
  micOn: boolean;
  selectedMicId: string;
  ttsAutoPlay: boolean;
  ttsMuted: boolean;
  continuousMode: boolean;
  bargeIn: boolean;
  vadSensitivity: number;
  hasPendingModal: boolean;
  audioController: AudioReactiveController | null;
  onSetTtsStatus: (st: TTSStatus) => void;
  onSetHeardText: (t: string) => void;
  onSetPlannedText: (t: string) => void;
  onSetDoneText: (t: string) => void;
  onSetSubtitle: (t: string) => void;
  onTranscribed: (text: string) => Promise<void>;
}

export function useVoicePipeline(opts: UseVoicePipelineOpts) {
  const [recording, setRecording] = useState(false);
  const [micStream, setMicStream] = useState<MediaStream | null>(null);
  const [ttsPhase, setTtsPhase] = useState<'idle' | 'synthesizing' | 'playing'>('idle');

  const recorderRef = useRef<WavRecorder | null>(null);
  const activeAudioRef = useRef<HTMLAudioElement | null>(null);
  const sentenceQueueRef = useRef<string[]>([]);
  const queueRunningRef = useRef(false);
  const cancelledRef = useRef(false);
  const recordSessionRef = useRef(0);
  const partialTimerRef = useRef<number | null>(null);
  const partialInFlightRef = useRef(false);
  const cancelPhraseTimerRef = useRef<number | null>(null);
  const cancelPhraseCandidateRef = useRef('');

  const clearPendingCancelPhrase = useCallback(() => {
    if (cancelPhraseTimerRef.current !== null) {
      window.clearTimeout(cancelPhraseTimerRef.current);
      cancelPhraseTimerRef.current = null;
    }
    cancelPhraseCandidateRef.current = '';
  }, []);

  const stopPartialPolling = useCallback(() => {
    if (partialTimerRef.current !== null) {
      window.clearInterval(partialTimerRef.current);
      partialTimerRef.current = null;
    }
    partialInFlightRef.current = false;
    clearPendingCancelPhrase();
  }, [clearPendingCancelPhrase]);

  const continuousRef = useRef(opts.continuousMode);
  const micOnRef = useRef(opts.micOn);
  const hasModalRef = useRef(opts.hasPendingModal);
  const vadSensRef = useRef(opts.vadSensitivity);
  useEffect(() => { continuousRef.current = opts.continuousMode; }, [opts.continuousMode]);
  useEffect(() => { micOnRef.current = opts.micOn; }, [opts.micOn]);
  useEffect(() => { hasModalRef.current = opts.hasPendingModal; }, [opts.hasPendingModal]);
  useEffect(() => { vadSensRef.current = opts.vadSensitivity; }, [opts.vadSensitivity]);

  const handleStartTalkRef = useRef<(o?: { autoStop?: boolean; wakeActivated?: boolean }) => Promise<void>>(async () => {});
  const handleStopTalkRef = useRef<() => Promise<void>>(async () => {});

  const stopAllTts = useCallback(() => {
    cancelledRef.current = true;
    sentenceQueueRef.current = [];
    if (activeAudioRef.current) {
      activeAudioRef.current.pause();
      activeAudioRef.current = null;
    }
    opts.audioController?.detachTtsAudio();
    setTtsPhase('idle');
  }, [opts.audioController]);

  const discardRecording = useCallback(() => {
    recordSessionRef.current += 1;
    stopPartialPolling();
    if (recorderRef.current) {
      try { recorderRef.current.stop(); } catch { /* ignore */ }
      recorderRef.current = null;
    }
    setRecording(false);
    setMicStream(null);
  }, [stopPartialPolling]);

  const cancelVoiceInput = useCallback(() => {
    discardRecording();
    opts.onSetSubtitle('已取消收音');
    opts.onSetHeardText('已取消收音');
    opts.onSetPlannedText('待機中');
    opts.onSetDoneText('已取消語音輸入，內容未送出');
  }, [discardRecording, opts.onSetDoneText, opts.onSetHeardText, opts.onSetPlannedText, opts.onSetSubtitle]);

  const playOneBlob = useCallback(async (blob: Blob): Promise<void> => {
    const url = URL.createObjectURL(blob);
    const audio = new Audio(url);
    activeAudioRef.current = audio;
    opts.audioController?.attachTtsAudio(audio);
    setTtsPhase('playing');
    await new Promise<void>((resolve) => {
      const cleanup = () => {
        opts.audioController?.detachTtsAudio();
        URL.revokeObjectURL(url);
        if (activeAudioRef.current === audio) activeAudioRef.current = null;
        resolve();
      };
      audio.onended = cleanup;
      audio.onerror = cleanup;
      void audio.play().catch(cleanup);
    });
  }, [opts.audioController]);

  const fetchTtsBlob = useCallback(async (text: string): Promise<Blob | null> => {
    const r = await jarvisFetch('/api/jarvis/tts/speak', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text }),
    });
    if (!r.ok) {
      const err = await r.json().catch(() => ({}));
      opts.onSetTtsStatus({ ready: false, mode: 'text_only', engine: err.engine || 'text_only', error: err.error || '文字模式' });
      return null;
    }
    return r.blob();
  }, [opts]);

  const drainQueue = useCallback(async () => {
    if (queueRunningRef.current) return;
    queueRunningRef.current = true;
    cancelledRef.current = false;
    try {
      let nextPromise: Promise<Blob | null> | null = null;
      while (sentenceQueueRef.current.length > 0 && !cancelledRef.current) {
        const currentText = sentenceQueueRef.current.shift()!;
        setTtsPhase('synthesizing');
        const blob = await (nextPromise || fetchTtsBlob(currentText));
        nextPromise = null;
        if (cancelledRef.current) break;
        if (sentenceQueueRef.current.length > 0) {
          nextPromise = fetchTtsBlob(sentenceQueueRef.current[0]);
        }
        if (blob) {
          await playOneBlob(blob);
        }
      }
    } finally {
      queueRunningRef.current = false;
      setTtsPhase('idle');
      if (!cancelledRef.current && continuousRef.current && micOnRef.current && !hasModalRef.current) {
        window.setTimeout(() => void handleStartTalkRef.current({ autoStop: true }), 400);
      }
    }
  }, [fetchTtsBlob, playOneBlob]);

  const enqueueSentence = useCallback((text: string) => {
    const t = text.trim();
    if (!t || opts.ttsMuted || !opts.ttsAutoPlay) return;
    cancelledRef.current = false;
    sentenceQueueRef.current.push(t);
    void drainQueue();
  }, [drainQueue, opts.ttsAutoPlay, opts.ttsMuted]);

  const playCantoneseTTS = useCallback(async (text: string, force = false) => {
    if (!force && (opts.ttsMuted || !opts.ttsAutoPlay)) return;
    stopAllTts();
    cancelledRef.current = false;
    sentenceQueueRef.current = [text];
    await drainQueue();
  }, [drainQueue, opts.ttsAutoPlay, opts.ttsMuted, stopAllTts]);

  const handleStartTalk = useCallback(async (startOpts?: { autoStop?: boolean; wakeActivated?: boolean }) => {
    if ((!opts.micOn && !startOpts?.wakeActivated) || recording) return;
    stopAllTts();
    stopPartialPolling();
    opts.onSetSubtitle('');
    try {
      const rec = new WavRecorder();
      recorderRef.current = rec;
      const useAutoStop = startOpts?.autoStop || continuousRef.current;
      const stream = await rec.start(
        opts.selectedMicId || undefined,
        useAutoStop
          ? {
              autoStop: {
                threshold: thresholdFromSensitivity(vadSensRef.current),
                silenceMs: 1400,
                noSpeechTimeoutMs: 8000,
                maxMs: 20000,
                onAutoStop: (reason) => {
                  if (reason === 'no_speech') {
                    try { recorderRef.current?.stop(); } catch { /* ignore */ }
                    recorderRef.current = null;
                    setRecording(false);
                    setMicStream(null);
                    opts.onSetDoneText('連續對話已暫停（冇聽到聲音）');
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
      opts.onSetHeardText('正在聆聽廣東話...');
      const sessionId = ++recordSessionRef.current;
      partialTimerRef.current = window.setInterval(async () => {
        if (partialInFlightRef.current || !recorderRef.current || sessionId !== recordSessionRef.current) return;
        const snap = recorderRef.current.snapshotWav();
        if (!snap) return;
        partialInFlightRef.current = true;
        try {
          const fd = new FormData();
          fd.append('file', snap, 'partial.wav');
          const r = await jarvisFetch('/api/jarvis/stt/transcribe?partial=1', { method: 'POST', body: fd });
          if (r.ok && sessionId === recordSessionRef.current) {
            const d = await r.json();
            if (sessionId !== recordSessionRef.current) return;
            const txt = (d.text || '').trim();
            if (txt && !isVoiceFillerTranscript(txt)) {
              if (isVoiceCancelPhrase(txt)) {
                if (!useAutoStop && cancelPhraseCandidateRef.current !== txt) {
                  clearPendingCancelPhrase();
                  cancelPhraseCandidateRef.current = txt;
                  cancelPhraseTimerRef.current = window.setTimeout(() => {
                    cancelPhraseTimerRef.current = null;
                    if (
                      sessionId === recordSessionRef.current &&
                      cancelPhraseCandidateRef.current === txt
                    ) {
                      cancelVoiceInput();
                    }
                  }, 1500);
                }
              } else {
                clearPendingCancelPhrase();
              }
              opts.onSetSubtitle(txt);
              opts.onSetHeardText(txt);
            }
          }
        } catch {
          // ignore transient partial STT errors
        } finally {
          partialInFlightRef.current = false;
        }
      }, 700);
    } catch (err) {
      opts.onSetDoneText(`麥克風錯誤：${err instanceof Error ? err.message : String(err)}`);
    }
  }, [cancelVoiceInput, clearPendingCancelPhrase, opts, recording, stopAllTts, stopPartialPolling]);

  const handleStopTalk = useCallback(async () => {
    if (!recording || !recorderRef.current) return;
    recordSessionRef.current += 1;
    stopPartialPolling();
    setRecording(false);
    const wavBlob = recorderRef.current.stop();
    recorderRef.current = null;
    setMicStream(null);
    opts.onSetPlannedText('SenseVoiceSmall 本機廣東話聽寫中...');

    const fd = new FormData();
    fd.append('file', wavBlob, 'speech.wav');
    try {
      const r = await jarvisFetch('/api/jarvis/stt/transcribe', { method: 'POST', body: fd });
      const data = await r.json();
      if (!r.ok) throw new Error(data.detail || '聽寫失敗');
      const text = (data.text || '').trim();
      if (isVoiceCancelPhrase(text)) {
        opts.onSetSubtitle('已取消收音');
        opts.onSetHeardText(text);
        opts.onSetPlannedText('待機中');
        opts.onSetDoneText('已取消語音輸入，內容未送出');
        return;
      }
      if (isVoiceFillerTranscript(text)) {
        opts.onSetSubtitle('已忽略單獨「嗯」');
        opts.onSetHeardText('已忽略單獨「嗯」');
        opts.onSetPlannedText('待機中');
        opts.onSetDoneText('疑似短促雜音，未送出');
        return;
      }
      opts.onSetSubtitle(text || '（未能辨識出語音）');
      if (text) {
        await opts.onTranscribed(text);
      } else {
        opts.onSetDoneText('未聽清楚，請再講一次');
      }
    } catch (err) {
      opts.onSetDoneText(`聽寫失敗：${err instanceof Error ? err.message : String(err)}`);
    }
  }, [opts, recording]);

  useEffect(() => { handleStartTalkRef.current = handleStartTalk; }, [handleStartTalk]);
  useEffect(() => { handleStopTalkRef.current = handleStopTalk; }, [handleStopTalk]);

  useEffect(() => {
    if (ttsPhase !== 'playing' || !opts.bargeIn || !opts.micOn || recording) return;
    const mon = new VoiceActivityMonitor();
    void mon.start(
      opts.selectedMicId || undefined,
      thresholdFromSensitivity(opts.vadSensitivity) + 0.01,
      300,
      () => {
        mon.stop();
        void handleStartTalkRef.current({ autoStop: true });
      },
    );
    return () => mon.stop();
  }, [ttsPhase, opts.bargeIn, opts.micOn, recording, opts.selectedMicId, opts.vadSensitivity]);

  useEffect(() => () => {
    recordSessionRef.current += 1;
    stopPartialPolling();
  }, [stopPartialPolling]);

  return {
    recording,
    micStream,
    ttsPhase,
    enqueueSentence,
    playCantoneseTTS,
    stopAllTts,
    handleStartTalk,
    handleStopTalk,
    discardRecording,
    recorderRef,
  };
}
