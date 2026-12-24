export function thresholdFromSensitivity(s: number): number {
  const clamped = Math.max(0, Math.min(1, s));
  return 0.06 - clamped * 0.045;
}

export function encodeFloat32ToWav(chunks: Float32Array[], sampleRate: number): Blob {
  const totalLen = chunks.reduce((acc, c) => acc + c.length, 0);
  const merged = new Float32Array(totalLen);
  let offset = 0;
  for (const c of chunks) {
    merged.set(c, offset);
    offset += c.length;
  }

  const pcm16 = new Int16Array(merged.length);
  for (let i = 0; i < merged.length; i++) {
    const s = Math.max(-1, Math.min(1, merged[i]));
    pcm16[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
  }

  const buffer = new ArrayBuffer(44 + pcm16.byteLength);
  const view = new DataView(buffer);
  const writeStr = (off: number, str: string) => {
    for (let i = 0; i < str.length; i++) view.setUint8(off + i, str.charCodeAt(i));
  };
  writeStr(0, 'RIFF');
  view.setUint32(4, 36 + pcm16.byteLength, true);
  writeStr(8, 'WAVE');
  writeStr(12, 'fmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeStr(36, 'data');
  view.setUint32(40, pcm16.byteLength, true);
  new Int16Array(buffer, 44).set(pcm16);

  return new Blob([buffer], { type: 'audio/wav' });
}

export function playWakeChime(): void {
  try {
    const ctx = new AudioContext();
    const now = ctx.currentTime;
    const tones: [number, number, number][] = [
      [660, 0, 0.07],
      [990, 0.08, 0.1],
    ];
    for (const [freq, startOff, dur] of tones) {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(freq, now + startOff);
      gain.gain.setValueAtTime(0.14, now + startOff);
      gain.gain.exponentialRampToValueAtTime(0.001, now + startOff + dur);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now + startOff);
      osc.stop(now + startOff + dur + 0.01);
    }
    window.setTimeout(() => void ctx.close(), 260);
  } catch {
    // ignore autoplay restrictions
  }
}

export interface AutoStopOptions {
  threshold: number;
  silenceMs: number;
  noSpeechTimeoutMs: number;
  maxMs: number;
  onAutoStop: (reason: 'silence' | 'no_speech' | 'max') => void;
}

async function attachPcmCapture(
  ctx: AudioContext,
  source: MediaStreamAudioSourceNode,
  onChunk: (pcm: Float32Array, rms: number) => void,
): Promise<() => void> {
  if (typeof AudioWorkletNode !== 'undefined' && ctx.audioWorklet) {
    try {
      await ctx.audioWorklet.addModule('/jarvis-pcm-worklet.js');
      const node = new AudioWorkletNode(ctx, 'jarvis-pcm-processor');
      const mute = ctx.createGain();
      mute.gain.value = 0;
      node.port.onmessage = (e: MessageEvent<{ pcm: Float32Array; rms: number }>) => {
        if (e.data?.pcm) {
          onChunk(e.data.pcm, Number(e.data.rms || 0));
        }
      };
      source.connect(node);
      node.connect(mute);
      mute.connect(ctx.destination);
      return () => {
        try {
          node.port.onmessage = null;
          node.disconnect();
          mute.disconnect();
        } catch {
          // ignore
        }
      };
    } catch {
      // Fall back to ScriptProcessorNode if AudioWorklet is unavailable
    }
  }

  const processor = ctx.createScriptProcessor(4096, 1, 1);
  processor.onaudioprocess = (e) => {
    const input = e.inputBuffer.getChannelData(0);
    const copy = new Float32Array(input);
    let sum = 0;
    for (let i = 0; i < copy.length; i++) sum += copy[i] * copy[i];
    const rms = Math.sqrt(sum / Math.max(1, copy.length));
    onChunk(copy, rms);
  };
  source.connect(processor);
  processor.connect(ctx.destination);
  return () => {
    try {
      processor.disconnect();
    } catch {
      // ignore
    }
  };
}

export class WavRecorder {
  private ctx: AudioContext | null = null;
  private source: MediaStreamAudioSourceNode | null = null;
  private detachCapture: (() => void) | null = null;
  private chunks: Float32Array[] = [];
  private stream: MediaStream | null = null;
  private sampleRate = 16000;
  private lastSnapshotChunkCount = 0;
  private hadVoiceSinceSnapshot = false;

  async start(deviceId?: string, opts?: { autoStop?: AutoStopOptions }): Promise<MediaStream> {
    this.chunks = [];
    this.lastSnapshotChunkCount = 0;
    this.hadVoiceSinceSnapshot = false;
    const baseAudio: MediaTrackConstraints = {
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
    };
    const audioConstraint: MediaTrackConstraints = deviceId
      ? { ...baseAudio, deviceId: { exact: deviceId } }
      : baseAudio;
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({ audio: audioConstraint, video: false });
    } catch {
      if (deviceId) {
        this.stream = await navigator.mediaDevices.getUserMedia({ audio: baseAudio, video: false });
      } else {
        throw new Error('無法存取麥克風');
      }
    }
    this.ctx = new AudioContext();
    this.sampleRate = this.ctx.sampleRate;
    this.source = this.ctx.createMediaStreamSource(this.stream);

    const autoStop = opts?.autoStop;
    const startMs = performance.now();
    let speechDetected = false;
    let lastVoiceMs = startMs;
    let fired = false;

    this.detachCapture = await attachPcmCapture(this.ctx, this.source, (copy, rms) => {
      this.chunks.push(copy);
      if (rms >= 0.008) this.hadVoiceSinceSnapshot = true;
      if (!autoStop || fired) return;

      const now = performance.now();
      if (rms >= autoStop.threshold) {
        speechDetected = true;
        lastVoiceMs = now;
      }
      if (now - startMs >= autoStop.maxMs) {
        fired = true;
        autoStop.onAutoStop('max');
      } else if (speechDetected && now - lastVoiceMs >= autoStop.silenceMs) {
        fired = true;
        autoStop.onAutoStop('silence');
      } else if (!speechDetected && now - startMs >= autoStop.noSpeechTimeoutMs) {
        fired = true;
        autoStop.onAutoStop('no_speech');
      }
    });
    return this.stream;
  }

  snapshotWav(maxWindowSec = 12): Blob | null {
    if (this.chunks.length <= this.lastSnapshotChunkCount || !this.hadVoiceSinceSnapshot) {
      return null;
    }
    const totalSamples = this.chunks.reduce((acc, c) => acc + c.length, 0);
    if (totalSamples < Math.round(this.sampleRate * 0.35)) {
      return null;
    }
    this.lastSnapshotChunkCount = this.chunks.length;
    this.hadVoiceSinceSnapshot = false;
    const maxSamples = Math.round(this.sampleRate * maxWindowSec);
    if (totalSamples <= maxSamples) {
      return encodeFloat32ToWav(this.chunks, this.sampleRate);
    }
    const tail: Float32Array[] = [];
    let collected = 0;
    for (let i = this.chunks.length - 1; i >= 0 && collected < maxSamples; i--) {
      tail.unshift(this.chunks[i]);
      collected += this.chunks[i].length;
    }
    return encodeFloat32ToWav(tail, this.sampleRate);
  }

  stop(): Blob {
    this.detachCapture?.();
    this.detachCapture = null;
    this.source?.disconnect();
    this.stream?.getTracks().forEach((t) => t.stop());
    void this.ctx?.close();
    return encodeFloat32ToWav(this.chunks, this.sampleRate);
  }
}

export class VoiceActivityMonitor {
  private ctx: AudioContext | null = null;
  private source: MediaStreamAudioSourceNode | null = null;
  private detachCapture: (() => void) | null = null;
  private stream: MediaStream | null = null;
  private stopped = false;

  async start(
    deviceId: string | undefined,
    threshold: number,
    sustainMs: number,
    onSpeech: () => void,
  ): Promise<void> {
    this.stopped = false;
    const baseAudio: MediaTrackConstraints = {
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
    };
    const audioConstraint: MediaTrackConstraints = deviceId
      ? { ...baseAudio, deviceId: { exact: deviceId } }
      : baseAudio;
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({ audio: audioConstraint, video: false });
    } catch {
      if (deviceId) {
        this.stream = await navigator.mediaDevices.getUserMedia({ audio: baseAudio, video: false });
      } else {
        return;
      }
    }
    if (this.stopped) {
      this.stop();
      return;
    }
    this.ctx = new AudioContext();
    this.source = this.ctx.createMediaStreamSource(this.stream);
    let voiceSince: number | null = null;
    let triggered = false;
    this.detachCapture = await attachPcmCapture(this.ctx, this.source, (_copy, rms) => {
      if (this.stopped || triggered) return;
      const now = performance.now();
      if (rms >= threshold) {
        if (voiceSince === null) voiceSince = now;
        if (now - voiceSince >= sustainMs) {
          triggered = true;
          onSpeech();
        }
      } else {
        voiceSince = null;
      }
    });
  }

  stop(): void {
    this.stopped = true;
    try {
      this.detachCapture?.();
      this.detachCapture = null;
      this.source?.disconnect();
      this.stream?.getTracks().forEach((t) => t.stop());
      void this.ctx?.close();
    } catch {
      // ignore
    }
    this.source = null;
    this.stream = null;
    this.ctx = null;
  }
}

export class WakeWordListener {
  private ctx: AudioContext | null = null;
  private source: MediaStreamAudioSourceNode | null = null;
  private detachCapture: (() => void) | null = null;
  private stream: MediaStream | null = null;
  private stopped = false;
  private cooldownUntilMs = 0;

  setCooldown(ms: number): void {
    this.cooldownUntilMs = performance.now() + ms;
  }

  async start(opts: {
    deviceId?: string;
    threshold: number;
    onBurst: (wav: Blob) => Promise<void> | void;
  }): Promise<void> {
    this.stopped = false;
    const baseAudio: MediaTrackConstraints = {
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
    };
    const audioConstraint: MediaTrackConstraints = opts.deviceId
      ? { ...baseAudio, deviceId: { exact: opts.deviceId } }
      : baseAudio;
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({ audio: audioConstraint, video: false });
    } catch {
      if (opts.deviceId) {
        this.stream = await navigator.mediaDevices.getUserMedia({ audio: baseAudio, video: false });
      } else {
        return;
      }
    }
    if (this.stopped) {
      this.stop();
      return;
    }

    this.ctx = new AudioContext();
    const sampleRate = this.ctx.sampleRate;
    const maxPreRollSamples = Math.round(sampleRate * 0.45);
    this.source = this.ctx.createMediaStreamSource(this.stream);

    let preRoll: Float32Array[] = [];
    let preRollSamples = 0;
    let inSpeech = false;
    let speechChunks: Float32Array[] = [];
    let speechStartMs = 0;
    let lastVoiceMs = 0;
    let voicedMs = 0;
    let inFlight = false;

    this.detachCapture = await attachPcmCapture(this.ctx, this.source, (copy, rms) => {
      if (this.stopped) return;
      const chunkMs = (copy.length / sampleRate) * 1000;
      const now = performance.now();

      if (!inSpeech) {
        preRoll.push(copy);
        preRollSamples += copy.length;
        while (preRollSamples > maxPreRollSamples && preRoll.length > 1) {
          const old = preRoll.shift()!;
          preRollSamples -= old.length;
        }
        if (now >= this.cooldownUntilMs && !inFlight && rms >= opts.threshold) {
          inSpeech = true;
          speechStartMs = now;
          lastVoiceMs = now;
          voicedMs = chunkMs;
          speechChunks = [...preRoll];
          preRoll = [];
          preRollSamples = 0;
        }
        return;
      }

      speechChunks.push(copy);
      if (rms >= opts.threshold) {
        lastVoiceMs = now;
        voicedMs += chunkMs;
      }
      if (now - lastVoiceMs >= 650 || now - speechStartMs >= 4500) {
        inSpeech = false;
        const chunks = speechChunks;
        speechChunks = [];
        if (voicedMs >= 200 && !inFlight && !this.stopped) {
          inFlight = true;
          const wav = encodeFloat32ToWav(chunks, sampleRate);
          Promise.resolve(opts.onBurst(wav)).finally(() => {
            inFlight = false;
          });
        }
      }
    });
  }

  stop(): void {
    this.stopped = true;
    try {
      this.detachCapture?.();
      this.detachCapture = null;
      this.source?.disconnect();
      this.stream?.getTracks().forEach((t) => t.stop());
      void this.ctx?.close();
    } catch {
      // ignore
    }
    this.source = null;
    this.stream = null;
    this.ctx = null;
  }
}
