export function thresholdFromSensitivity(s: number): number {
  const clamped = Math.max(0, Math.min(1, s));
  return 0.06 - clamped * 0.045;
}

export interface AutoStopOptions {
  threshold: number;
  silenceMs: number;
  noSpeechTimeoutMs: number;
  maxMs: number;
  onAutoStop: (reason: 'silence' | 'no_speech' | 'max') => void;
}

export class WavRecorder {
  private ctx: AudioContext | null = null;
  private source: MediaStreamAudioSourceNode | null = null;
  private processor: ScriptProcessorNode | null = null;
  private chunks: Float32Array[] = [];
  private stream: MediaStream | null = null;
  private sampleRate = 16000;

  async start(deviceId?: string, opts?: { autoStop?: AutoStopOptions }): Promise<MediaStream> {
    this.chunks = [];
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
    this.processor = this.ctx.createScriptProcessor(4096, 1, 1);

    const autoStop = opts?.autoStop;
    const startMs = performance.now();
    let speechDetected = false;
    let lastVoiceMs = startMs;
    let fired = false;

    this.processor.onaudioprocess = (e) => {
      const input = e.inputBuffer.getChannelData(0);
      this.chunks.push(new Float32Array(input));
      if (!autoStop || fired) return;

      let sum = 0;
      for (let i = 0; i < input.length; i++) sum += input[i] * input[i];
      const rms = Math.sqrt(sum / Math.max(1, input.length));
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
    };
    this.source.connect(this.processor);
    this.processor.connect(this.ctx.destination);
    return this.stream;
  }

  stop(): Blob {
    this.processor?.disconnect();
    this.source?.disconnect();
    this.stream?.getTracks().forEach((t) => t.stop());
    void this.ctx?.close();

    const totalLen = this.chunks.reduce((acc, c) => acc + c.length, 0);
    const merged = new Float32Array(totalLen);
    let offset = 0;
    for (const c of this.chunks) {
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
    view.setUint32(24, this.sampleRate, true);
    view.setUint32(28, this.sampleRate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeStr(36, 'data');
    view.setUint32(40, pcm16.byteLength, true);
    new Int16Array(buffer, 44).set(pcm16);

    return new Blob([buffer], { type: 'audio/wav' });
  }
}

export class VoiceActivityMonitor {
  private ctx: AudioContext | null = null;
  private source: MediaStreamAudioSourceNode | null = null;
  private processor: ScriptProcessorNode | null = null;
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
    this.processor = this.ctx.createScriptProcessor(4096, 1, 1);
    let voiceSince: number | null = null;
    let triggered = false;
    this.processor.onaudioprocess = (e) => {
      if (this.stopped || triggered) return;
      const input = e.inputBuffer.getChannelData(0);
      let sum = 0;
      for (let i = 0; i < input.length; i++) sum += input[i] * input[i];
      const rms = Math.sqrt(sum / Math.max(1, input.length));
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
    };
    this.source.connect(this.processor);
    this.processor.connect(this.ctx.destination);
  }

  stop(): void {
    this.stopped = true;
    try {
      this.processor?.disconnect();
      this.source?.disconnect();
      this.stream?.getTracks().forEach((t) => t.stop());
      void this.ctx?.close();
    } catch {
      // ignore
    }
    this.processor = null;
    this.source = null;
    this.stream = null;
    this.ctx = null;
  }
}
