import { useEffect, useRef, useState } from 'react';
import { Mic, Square, Volume2, VolumeX } from 'lucide-react';
import type { AudioReactiveController } from './audioReactive';
import type { JarvisVisualState, TTSStatus } from './types';

interface VoiceSubtitleBarProps {
  recording: boolean;
  micEnabled: boolean;
  selectedMicLabel: string;
  subtitle: string;
  ttsStatus: TTSStatus;
  ttsPhase: 'idle' | 'synthesizing' | 'playing';
  ttsMuted: boolean;
  visualState?: JarvisVisualState;
  performanceMode?: boolean;
  audioController?: AudioReactiveController | null;
  onToggleMuted: () => void;
  onStartTalk: () => void;
  onStopTalk: () => void;
  stream: MediaStream | null;
  wakeWordEnabled?: boolean;
  wakeWordListening?: boolean;
  wakeWord?: string;
  onToggleWakeWord?: () => void;
}

export function VoiceSubtitleBar({
  recording,
  micEnabled,
  selectedMicLabel,
  subtitle,
  ttsStatus,
  ttsPhase,
  ttsMuted,
  visualState = 'idle',
  performanceMode = false,
  audioController = null,
  onToggleMuted,
  onStartTalk,
  onStopTalk,
  stream,
  wakeWordEnabled = false,
  wakeWordListening = false,
  wakeWord = 'Jarvis',
  onToggleWakeWord,
}: VoiceSubtitleBarProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [revealed, setRevealed] = useState(subtitle);

  useEffect(() => {
    if (!subtitle || performanceMode) {
      setRevealed(subtitle);
      return;
    }
    let idx = 0;
    setRevealed('');
    const timer = window.setInterval(() => {
      idx += 2;
      if (idx >= subtitle.length) {
        setRevealed(subtitle);
        window.clearInterval(timer);
      } else {
        setRevealed(subtitle.slice(0, idx));
      }
    }, 24);
    return () => window.clearInterval(timer);
  }, [subtitle, performanceMode]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    if (recording && stream) {
      const audioCtx = new AudioContext();
      const src = audioCtx.createMediaStreamSource(stream);
      const analyser = audioCtx.createAnalyser();
      analyser.fftSize = 128;
      src.connect(analyser);
      const data = new Uint8Array(analyser.frequencyBinCount);

      let raf = 0;
      const draw = () => {
        raf = requestAnimationFrame(draw);
        analyser.getByteTimeDomainData(data);
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        ctx.strokeStyle = '#34d399';
        ctx.lineWidth = 2.2;
        ctx.beginPath();
        const slice = canvas.width / data.length;
        for (let i = 0; i < data.length; i++) {
          const y = (data[i] / 128.0) * (canvas.height / 2);
          if (i === 0) ctx.moveTo(0, y);
          else ctx.lineTo(i * slice, y);
        }
        ctx.stroke();
      };
      draw();
      return () => {
        cancelAnimationFrame(raf);
        void audioCtx.close();
      };
    }

    if (!performanceMode && (visualState === 'answering' || visualState === 'thinking')) {
      let raf = 0;
      const drawSynth = () => {
        raf = requestAnimationFrame(drawSynth);
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        const snap = audioController?.state;
        if (snap && snap.source === 'tts' && snap.timeDomain) {
          ctx.strokeStyle = '#cffafe';
          ctx.lineWidth = 2.0;
          ctx.beginPath();
          const slice = canvas.width / snap.timeDomain.length;
          for (let i = 0; i < snap.timeDomain.length; i++) {
            const y = (snap.timeDomain[i] / 128.0) * (canvas.height / 2);
            if (i === 0) ctx.moveTo(0, y);
            else ctx.lineTo(i * slice, y);
          }
          ctx.stroke();
          return;
        }
        const t = performance.now() * 0.008;
        ctx.strokeStyle = visualState === 'thinking' ? '#f59e0b' : '#cffafe';
        ctx.lineWidth = 1.8;
        ctx.beginPath();
        for (let x = 0; x <= canvas.width; x += 6) {
          const amp = visualState === 'thinking' ? 5 : 4 + (snap?.level ?? 0.3) * 14;
          const y = canvas.height / 2 + Math.sin(x * 0.08 + t) * amp * Math.sin(t * 0.4 + x * 0.02);
          if (x === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.stroke();
      };
      drawSynth();
      return () => cancelAnimationFrame(raf);
    }

    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.strokeStyle = 'rgba(34, 211, 238, 0.35)';
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(0, canvas.height / 2);
    ctx.lineTo(canvas.width, canvas.height / 2);
    ctx.stroke();
  }, [recording, stream, visualState, performanceMode, audioController]);

  const ttsLabel = ttsMuted
    ? '廣東話語音：已靜音'
    : ttsPhase === 'synthesizing'
      ? '廣東話語音：合成中...'
      : ttsPhase === 'playing'
        ? '廣東話語音：播放中...'
        : ttsStatus.ready
          ? ttsStatus.engine === 'edge_hk'
            ? '廣東話語音：Edge 粵語就緒'
            : ttsStatus.engine === 'gemini_tts'
              ? '廣東話語音：Gemini 3.8 TTS 就緒'
              : ttsStatus.engine === 'sapi_hk'
                ? '廣東話語音：本機即時粵語 (zh-HK) 就緒'
                : `廣東話語音：CosyVoice2 (${ttsStatus.device || 'GPU'}) 就緒`
          : '文字模式（TTS 載入中／未就緒）';

  return (
    <div className="jarvis-chamfer jarvis-corner-ticks flex items-center gap-4 px-4 py-2">
      <div className="relative flex shrink-0 items-center justify-center">
        {recording && !performanceMode && (
          <span className="jarvis-halo-expand pointer-events-none absolute inset-0 rounded-full border-2 border-emerald-400" />
        )}
        <button
          type="button"
          disabled={!micEnabled}
          onClick={recording ? onStopTalk : onStartTalk}
          title={recording ? '停止並送出' : '按住／點擊講廣東話'}
          className={`relative z-10 flex h-12 w-12 items-center justify-center rounded-full border-2 transition ${
            !micEnabled
              ? 'cursor-not-allowed border-slate-700 bg-slate-800 text-slate-500'
              : recording
                ? 'border-emerald-300 bg-emerald-600 text-white shadow-[0_0_20px_rgba(52,211,153,0.65)]'
                : 'border-cyan-400/60 bg-cyan-500/15 text-cyan-200 hover:bg-cyan-500/25'
          }`}
        >
          {recording ? <Square className="h-5 w-5" /> : <Mic className="h-5 w-5" />}
        </button>
      </div>

      <canvas ref={canvasRef} width={190} height={42} className="h-10 w-44 shrink-0 rounded border border-cyan-500/15 bg-slate-950/80" />

      <div className="min-w-0 flex-1">
        <div className="jarvis-font-mono truncate text-[11px] uppercase tracking-wider text-cyan-400/75">
          廣東話即時字幕（SenseVoiceSmall）· 咪高峰：{selectedMicLabel || '系統預設'}
        </div>
        <div className="truncate text-lg font-semibold text-cyan-50">
          {revealed ||
            (wakeWordEnabled
              ? `一直聆聽中。講「${wakeWord || 'Jarvis'}」或「開MIC」即可喚醒…`
              : '請撳左邊圓形掣講廣東話，或者喺右邊輸入文字指令…')}
        </div>
      </div>

      {onToggleWakeWord && (
        <button
          type="button"
          onClick={onToggleWakeWord}
          className={`flex shrink-0 items-center gap-1.5 rounded border px-2.5 py-1.5 text-xs transition ${
            wakeWordEnabled
              ? 'border-cyan-500/45 bg-cyan-950/40 text-cyan-200 hover:bg-cyan-900/40'
              : 'border-slate-700 bg-slate-900/90 text-slate-400 hover:border-slate-600'
          }`}
          title={`點擊開關本機喚醒詞「${wakeWord || 'Jarvis'}」（0 VRAM）`}
        >
          <span
            className={`h-2 w-2 rounded-full ${
              wakeWordListening
                ? 'animate-pulse bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.8)]'
                : wakeWordEnabled
                  ? 'bg-cyan-400'
                  : 'bg-slate-600'
            }`}
          />
          <span>喚醒詞：{wakeWord || 'Jarvis'}</span>
        </button>
      )}

      <button
        type="button"
        onClick={onToggleMuted}
        className="flex shrink-0 items-center gap-1.5 rounded border border-slate-700 bg-slate-900/90 px-3 py-1.5 text-xs hover:border-cyan-500/40"
        title="切換廣東話語音靜音"
      >
        {ttsMuted ? (
          <VolumeX className="h-3.5 w-3.5 text-rose-400" />
        ) : (
          <Volume2 className={`h-3.5 w-3.5 ${ttsStatus.ready ? 'text-emerald-400' : 'text-amber-400'}`} />
        )}
        <span className={ttsMuted ? 'text-rose-300' : ttsStatus.ready ? 'text-emerald-300' : 'text-amber-300'}>
          {ttsLabel}
        </span>
      </button>
    </div>
  );
}
