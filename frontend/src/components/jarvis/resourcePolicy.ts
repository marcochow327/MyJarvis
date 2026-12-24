import type { TelemetryMetrics } from './types';

export type ResourcePressure = 'vram-critical' | 'ram-critical' | 'elevated' | null;

export function assessResourcePressure(metrics: TelemetryMetrics | null): ResourcePressure {
  if (!metrics) return null;
  const totalVram = metrics.vram_total_mib ?? 0;
  const vramRatio = totalVram > 0 ? (metrics.vram_used_mib ?? 0) / totalVram : 0;
  if (vramRatio >= 0.92) return 'vram-critical';
  if ((metrics.ram ?? 0) >= 92) return 'ram-critical';
  if (vramRatio >= 0.85 || (metrics.ram ?? 0) >= 85) return 'elevated';
  return null;
}

export function shouldAutoEnablePerformanceMode(metrics: TelemetryMetrics | null): boolean {
  const pressure = assessResourcePressure(metrics);
  return pressure === 'vram-critical' || pressure === 'ram-critical';
}
