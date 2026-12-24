import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { SidebarTelemetryHUD } from './SidebarTelemetryHUD';
import type { TelemetryMetrics } from './types';

describe('SidebarTelemetryHUD', () => {
  it('displays four percentage meters and no load trace', () => {
    const metrics: TelemetryMetrics = {
      cpu: 11, ram: 38, ramText: '21 / 64 GB', gpu: 31, gpu_name: 'GPU',
      vram_used_mib: 3072, vram_total_mib: 12288,
      diskActive: 0, diskActiveText: '', networkSend: 0, networkReceive: 0,
      networkText: '', gpuText: '',
    };
    const html = renderToStaticMarkup(<SidebarTelemetryHUD metrics={metrics} />);
    expect(html.match(/role="meter"/g)).toHaveLength(4);
    for (const pct of ['11%', '38%', '31%', '25%']) expect(html).toContain(pct);
    expect(html).not.toContain('LOAD TRACE');
    expect(html).not.toContain('AGENT MATRIX');
  });

  it('does not present unavailable GPU data as zero percent', () => {
    const html = renderToStaticMarkup(<SidebarTelemetryHUD metrics={null} />);
    expect(html).toContain('N/A');
    expect(html).not.toContain('0%');
  });
});
