import { describe, expect, it } from 'vitest';
import { smoothAudioValue } from './audioReactive';
import { encodeFloat32ToWav, thresholdFromSensitivity } from './wavRecorder';

describe('jarvisUtils', () => {
  it('maps sensitivity to bounded VAD threshold', () => {
    expect(thresholdFromSensitivity(0)).toBeCloseTo(0.06, 4);
    expect(thresholdFromSensitivity(1)).toBeCloseTo(0.015, 4);
    expect(thresholdFromSensitivity(0.5)).toBeCloseTo(0.0375, 4);
  });

  it('encodes Float32Array chunks to valid RIFF/WAVE header', () => {
    const chunk = new Float32Array(160);
    const blob = encodeFloat32ToWav([chunk], 16000);
    expect(blob.type).toBe('audio/wav');
    expect(blob.size).toBe(44 + 160 * 2);
  });

  it('smooths audio energy with fast attack and slower release', () => {
    const up = smoothAudioValue(0, 1);
    const down = smoothAudioValue(1, 0);
    expect(up).toBeGreaterThan(0.3);
    expect(down).toBeGreaterThan(0.7);
  });
});
