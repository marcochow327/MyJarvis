import { describe, expect, it } from 'vitest';
import { assessResourcePressure, shouldAutoEnablePerformanceMode } from './resourcePolicy';
import type { TelemetryMetrics } from './types';

const metrics = (vram: number, ram: number): TelemetryMetrics => ({
  cpu: 0, ram, ramText: '', diskActive: 0, diskActiveText: '',
  networkSend: 0, networkReceive: 0, networkText: '',
  gpu: 0, gpuText: '', vram_used_mib: vram, vram_total_mib: 1000,
});

describe('resource pressure policy', () => {
  it('warns early but automatically enables performance mode only at critical thresholds', () => {
    expect(assessResourcePressure(metrics(850, 20))).toBe('elevated');
    expect(shouldAutoEnablePerformanceMode(metrics(850, 20))).toBe(false);
    expect(assessResourcePressure(metrics(920, 20))).toBe('vram-critical');
    expect(shouldAutoEnablePerformanceMode(metrics(920, 20))).toBe(true);
    expect(assessResourcePressure(metrics(0, 92))).toBe('ram-critical');
    expect(shouldAutoEnablePerformanceMode(metrics(0, 92))).toBe(true);
  });

  it('does not report pressure when telemetry is unavailable or below thresholds', () => {
    expect(assessResourcePressure(null)).toBeNull();
    expect(assessResourcePressure(metrics(849, 84))).toBeNull();
  });
});
