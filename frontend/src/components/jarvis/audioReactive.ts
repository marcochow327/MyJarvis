export interface AudioEnergySnapshot {
  level: number;
  low: number;
  high: number;
  active: boolean;
  source: 'none' | 'mic' | 'tts' | 'text_sim';
  timeDomain: Uint8Array | null;
}

export function smoothAudioValue(
  current: number,
  target: number,
  attack = 0.38,
  release = 0.06,
): number {
  const k = target > current ? attack : release;
  return current + (target - current) * k;
}

export class AudioReactiveController {
  public readonly state: AudioEnergySnapshot = {
    level: 0,
    low: 0,
    high: 0,
    active: false,
    source: 'none',
    timeDomain: null,
  };

  private micCtx: AudioContext | null = null;
  private micAnalyser: AnalyserNode | null = null;
  private micFreqBuf: Uint8Array<ArrayBuffer> | null = null;
  private micWaveBuf: Uint8Array<ArrayBuffer> | null = null;

  private ttsCtx: AudioContext | null = null;
  private ttsAnalyser: AnalyserNode | null = null;
  private ttsFreqBuf: Uint8Array<ArrayBuffer> | null = null;
  private ttsWaveBuf: Uint8Array<ArrayBuffer> | null = null;
  private ttsPlaying = false;

  private textSimActive = false;

  attachMic(stream: MediaStream): void {
    this.detachMic();
    try {
      const ctx = new AudioContext();
      const src = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      analyser.smoothingTimeConstant = 0.65;
      src.connect(analyser);
      this.micCtx = ctx;
      this.micAnalyser = analyser;
      this.micFreqBuf = new Uint8Array(new ArrayBuffer(analyser.frequencyBinCount));
      this.micWaveBuf = new Uint8Array(new ArrayBuffer(analyser.frequencyBinCount));
    } catch {
      this.detachMic();
    }
  }

  detachMic(): void {
    if (this.micCtx) {
      void this.micCtx.close().catch(() => {});
    }
    this.micCtx = null;
    this.micAnalyser = null;
    this.micFreqBuf = null;
    this.micWaveBuf = null;
  }

  attachTtsAudio(audio: HTMLAudioElement): void {
    this.detachTtsAudio();
    try {
      const ctx = new AudioContext();
      if (ctx.state === 'suspended') {
        void ctx.resume().catch(() => {});
      }
      const src = ctx.createMediaElementSource(audio);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      analyser.smoothingTimeConstant = 0.7;
      src.connect(analyser);
      analyser.connect(ctx.destination);
      this.ttsCtx = ctx;
      this.ttsAnalyser = analyser;
      this.ttsFreqBuf = new Uint8Array(new ArrayBuffer(analyser.frequencyBinCount));
      this.ttsWaveBuf = new Uint8Array(new ArrayBuffer(analyser.frequencyBinCount));
      this.ttsPlaying = true;
    } catch {
      this.detachTtsAudio();
    }
  }

  detachTtsAudio(): void {
    this.ttsPlaying = false;
    if (this.ttsCtx) {
      void this.ttsCtx.close().catch(() => {});
    }
    this.ttsCtx = null;
    this.ttsAnalyser = null;
    this.ttsFreqBuf = null;
    this.ttsWaveBuf = null;
  }

  setTextSimActive(active: boolean): void {
    this.textSimActive = active;
  }

  sample(nowMs: number, micAllowed: boolean): AudioEnergySnapshot {
    let rawLow = 0;
    let rawHigh = 0;
    let rawLevel = 0;
    let source: AudioEnergySnapshot['source'] = 'none';
    let timeDomain: Uint8Array | null = null;

    if (micAllowed && this.micAnalyser && this.micFreqBuf && this.micWaveBuf) {
      this.micAnalyser.getByteFrequencyData(this.micFreqBuf);
      this.micAnalyser.getByteTimeDomainData(this.micWaveBuf);
      let lowSum = 0;
      for (let i = 1; i <= 12; i++) lowSum += this.micFreqBuf[i];
      let highSum = 0;
      for (let i = 18; i < Math.min(64, this.micFreqBuf.length); i++) highSum += this.micFreqBuf[i];
      rawLow = Math.min(1, (lowSum / 12 / 255) * 1.9);
      rawHigh = Math.min(1, (highSum / 46 / 255) * 2.2);
      rawLevel = rawLow * 0.65 + rawHigh * 0.35;
      if (rawLevel < 0.025) {
        rawLow = 0;
        rawHigh = 0;
        rawLevel = 0;
      }
      source = 'mic';
      timeDomain = this.micWaveBuf;
    } else if (this.ttsAnalyser && this.ttsPlaying && this.ttsFreqBuf && this.ttsWaveBuf) {
      this.ttsAnalyser.getByteFrequencyData(this.ttsFreqBuf);
      this.ttsAnalyser.getByteTimeDomainData(this.ttsWaveBuf);
      let lowSum = 0;
      for (let i = 1; i <= 12; i++) lowSum += this.ttsFreqBuf[i];
      let highSum = 0;
      for (let i = 18; i < Math.min(64, this.ttsFreqBuf.length); i++) highSum += this.ttsFreqBuf[i];
      rawLow = Math.min(1, (lowSum / 12 / 255) * 1.85);
      rawHigh = Math.min(1, (highSum / 46 / 255) * 2.1);
      rawLevel = rawLow * 0.65 + rawHigh * 0.35;
      source = 'tts';
      timeDomain = this.ttsWaveBuf;
    } else if (this.textSimActive) {
      const t = nowMs * 0.006;
      const syllable = 0.5 + 0.5 * Math.sin(t * 2.3) * Math.sin(t * 0.9 + 0.7);
      rawLow = 0.22 + syllable * 0.32;
      rawHigh = 0.14 + syllable * 0.25;
      rawLevel = rawLow * 0.7 + rawHigh * 0.3;
      source = 'text_sim';
      timeDomain = null;
    }

    this.state.low = smoothAudioValue(this.state.low, rawLow);
    this.state.high = smoothAudioValue(this.state.high, rawHigh);
    this.state.level = smoothAudioValue(this.state.level, rawLevel);
    this.state.active = this.state.level > 0.01;
    this.state.source = source;
    this.state.timeDomain = timeDomain;
    return this.state;
  }

  dispose(): void {
    this.detachMic();
    this.detachTtsAudio();
    this.textSimActive = false;
  }
}
