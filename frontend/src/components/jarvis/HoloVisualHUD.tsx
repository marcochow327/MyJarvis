import { useState } from 'react';
import { Activity, BarChart3, Box, CloudSun, Droplets, LineChart, Radar, Sparkles, Thermometer } from 'lucide-react';
import type { HoloVisual } from './types';

interface HoloVisualHUDProps {
  activeVisual: HoloVisual | null;
  history: HoloVisual[];
  onSelectVisual: (v: HoloVisual) => void;
  onBackToCore: () => void;
}

function ArcGauge({
  value,
  max,
  label,
  display,
  color = '#00f0ff',
}: {
  value: number;
  max: number;
  label: string;
  display: string;
  color?: string;
}) {
  const pct = Math.max(0, Math.min(1, max > 0 ? value / max : 0));
  const r = 34;
  const c = 2 * Math.PI * r;
  const dash = c * pct;
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-cyan-500/25 bg-slate-950/75 p-3">
      <svg width="88" height="88" viewBox="0 0 88 88" className="drop-shadow-[0_0_8px_rgba(0,240,255,0.35)]">
        <circle cx="44" cy="44" r={r} fill="none" stroke="rgba(30,41,59,0.9)" strokeWidth="7" />
        <circle
          cx="44"
          cy="44"
          r={r}
          fill="none"
          stroke={color}
          strokeWidth="7"
          strokeLinecap="round"
          strokeDasharray={`${dash} ${c}`}
          transform="rotate(-90 44 44)"
        />
        <text x="44" y="48" textAnchor="middle" fill="#e2e8f0" fontSize="14" fontWeight="700" fontFamily="monospace">
          {display}
        </text>
      </svg>
      <span className="mt-1 text-[10px] tracking-wider text-cyan-300/80 uppercase">{label}</span>
    </div>
  );
}

function WeatherHoloView({ v }: { v: Extract<HoloVisual, { kind: 'weather' }> }) {
  const hourly = v.hourly || [];
  const temps = hourly.map((h) => h.temp);
  const minT = temps.length ? Math.min(...temps, v.low) - 1 : v.low - 1;
  const maxT = temps.length ? Math.max(...temps, v.high) + 1 : v.high + 1;
  const span = Math.max(1, maxT - minT);

  const w = 680;
  const h = 190;
  const padX = 34;
  const padTop = 28;
  const padBot = 48;
  const plotH = h - padTop - padBot;

  const pts = hourly.map((item, idx) => {
    const x = hourly.length <= 1 ? w / 2 : padX + (idx / (hourly.length - 1)) * (w - padX * 2);
    const y = padTop + ((maxT - item.temp) / span) * plotH;
    return { x, y, ...item };
  });

  const linePath = pts.map((p, i) => `${i === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' ');
  const areaPath =
    pts.length > 0
      ? `${linePath} L ${pts[pts.length - 1].x.toFixed(1)} ${(h - padBot).toFixed(1)} L ${pts[0].x.toFixed(1)} ${(h - padBot).toFixed(1)} Z`
      : '';

  return (
    <div className="flex flex-col gap-3">
      <div className="grid grid-cols-12 gap-3">
        <div className="col-span-6 flex items-center justify-between rounded-xl border border-cyan-500/35 bg-gradient-to-br from-cyan-950/50 via-slate-950/90 to-slate-900/90 p-4 shadow-[0_0_24px_rgba(6,182,212,0.12)]">
          <div>
            <div className="flex items-center gap-2 text-xs font-semibold text-cyan-300">
              <CloudSun className="h-4 w-4" />
              <span>{v.day} · {v.location}</span>
            </div>
            <div className="mt-1 flex items-baseline gap-2">
              <span className="font-mono text-5xl font-bold tracking-tight text-cyan-100 drop-shadow-[0_0_14px_rgba(0,240,255,0.45)]">
                {v.current_temp}°C
              </span>
              {v.feels_like != null && (
                <span className="text-xs text-cyan-300/80">體感 {v.feels_like}°C</span>
              )}
            </div>
            <div className="mt-1.5 inline-flex items-center gap-1.5 rounded-full border border-emerald-400/30 bg-emerald-500/10 px-2.5 py-0.5 text-xs text-emerald-300">
              <Sparkles className="h-3 w-3" />
              <span>{v.condition}</span>
            </div>
          </div>
          <Thermometer className="h-12 w-12 text-cyan-400/40" />
        </div>

        <div className="col-span-3">
          <ArcGauge value={v.high} max={45} label="今日高 / 低溫" display={`${v.low}°-${v.high}°`} color="#22d3ee" />
        </div>
        <div className="col-span-3">
          <ArcGauge value={v.precip_pct} max={100} label="降水機率" display={`${v.precip_pct}%`} color="#34d399" />
        </div>
      </div>

      {pts.length > 0 && (
        <div className="rounded-xl border border-cyan-500/25 bg-slate-950/80 p-3">
          <div className="mb-1 flex items-center justify-between text-[11px] text-cyan-300/80">
            <span className="flex items-center gap-1.5 font-semibold">
              <Activity className="h-3.5 w-3.5" />
              逐時氣溫與降雨遙測曲線
            </span>
            <span className="flex items-center gap-1 text-emerald-300/80">
              <Droplets className="h-3 w-3" />
              藍色底柱＝降水 %
            </span>
          </div>
          <svg viewBox={`0 0 ${w} ${h}`} className="w-full overflow-visible">
            <defs>
              <linearGradient id="holoTempFill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#00f0ff" stopOpacity="0.35" />
                <stop offset="100%" stopColor="#00f0ff" stopOpacity="0.02" />
              </linearGradient>
            </defs>
            {[0.25, 0.5, 0.75].map((f) => (
              <line
                key={f}
                x1={padX}
                x2={w - padX}
                y1={padTop + plotH * f}
                y2={padTop + plotH * f}
                stroke="rgba(56,189,248,0.12)"
                strokeDasharray="4 4"
              />
            ))}
            {areaPath && <path d={areaPath} fill="url(#holoTempFill)" />}
            {linePath && (
              <path
                d={linePath}
                fill="none"
                stroke="#00f0ff"
                strokeWidth="2.5"
                className="drop-shadow-[0_0_8px_rgba(0,240,255,0.7)]"
              />
            )}
            {pts.map((p, idx) => {
              const rainH = Math.max(2, (p.precip_pct / 100) * 24);
              return (
                <g key={`${p.time}-${idx}`}>
                  <rect
                    x={p.x - 6}
                    y={h - padBot - rainH}
                    width="12"
                    height={rainH}
                    rx="2"
                    fill="rgba(52,211,153,0.45)"
                  />
                  <circle cx={p.x} cy={p.y} r="4.5" fill="#030712" stroke="#00f0ff" strokeWidth="2.2" />
                  <text x={p.x} y={p.y - 10} textAnchor="middle" fill="#e0f2fe" fontSize="11" fontWeight="700" fontFamily="monospace">
                    {p.temp}°
                  </text>
                  <text x={p.x} y={h - 24} textAnchor="middle" fill="#6ee7b7" fontSize="9.5" fontFamily="monospace">
                    {p.precip_pct}%
                  </text>
                  <text x={p.x} y={h - 8} textAnchor="middle" fill="#94a3b8" fontSize="10">
                    {p.time}
                  </text>
                </g>
              );
            })}
          </svg>
        </div>
      )}
    </div>
  );
}

const SERIES_COLORS = ['#00f0ff', '#34d399', '#fbbf24', '#f472b6'];

function ChartHoloView({ v }: { v: Extract<HoloVisual, { kind: 'chart' }> }) {
  const [mode, setMode] = useState<'bar' | 'line'>(v.chart_type || 'bar');
  const labels = v.labels || [];
  const series = v.series || [];
  const allVals = series.flatMap((s) => s.values);
  const maxVal = Math.max(1, ...allVals);

  const w = 680;
  const h = 210;
  const padX = 40;
  const padTop = 24;
  const padBot = 36;
  const plotW = w - padX * 2;
  const plotH = h - padTop - padBot;

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between">
        <div className="flex flex-wrap items-center gap-3 text-[11px]">
          {series.map((s, idx) => (
            <span key={s.name} className="flex items-center gap-1.5 text-slate-200">
              <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: SERIES_COLORS[idx % SERIES_COLORS.length] }} />
              {s.name}{s.unit ? ` (${s.unit})` : ''}
            </span>
          ))}
        </div>
        <div className="flex gap-1 rounded-lg border border-slate-800 bg-slate-900 p-0.5 text-[11px]">
          <button
            type="button"
            onClick={() => setMode('bar')}
            className={`flex items-center gap-1 rounded px-2 py-0.5 ${mode === 'bar' ? 'bg-cyan-500/25 text-cyan-200' : 'text-slate-400'}`}
          >
            <BarChart3 className="h-3 w-3" />
            柱狀
          </button>
          <button
            type="button"
            onClick={() => setMode('line')}
            className={`flex items-center gap-1 rounded px-2 py-0.5 ${mode === 'line' ? 'bg-cyan-500/25 text-cyan-200' : 'text-slate-400'}`}
          >
            <LineChart className="h-3 w-3" />
            折線
          </button>
        </div>
      </div>

      <div className="rounded-xl border border-cyan-500/25 bg-slate-950/80 p-3">
        <svg viewBox={`0 0 ${w} ${h}`} className="w-full overflow-visible">
          {[0.25, 0.5, 0.75, 1].map((f) => (
            <line
              key={f}
              x1={padX}
              x2={w - padX}
              y1={padTop + plotH * (1 - f)}
              y2={padTop + plotH * (1 - f)}
              stroke="rgba(56,189,248,0.12)"
              strokeDasharray="4 4"
            />
          ))}
          {mode === 'bar'
            ? labels.map((lbl, li) => {
                const groupW = plotW / Math.max(1, labels.length);
                const barW = Math.min(28, (groupW * 0.7) / Math.max(1, series.length));
                const gx = padX + li * groupW + (groupW - barW * series.length) / 2;
                return (
                  <g key={`${lbl}-${li}`}>
                    {series.map((s, si) => {
                      const val = s.values[li] ?? 0;
                      const bh = Math.max(2, (val / maxVal) * plotH);
                      const bx = gx + si * barW;
                      const by = padTop + plotH - bh;
                      const col = SERIES_COLORS[si % SERIES_COLORS.length];
                      return (
                        <g key={`${s.name}-${li}`}>
                          <rect x={bx} y={by} width={barW - 2} height={bh} rx="3" fill={col} fillOpacity="0.78" />
                          <text x={bx + (barW - 2) / 2} y={by - 5} textAnchor="middle" fill="#e2e8f0" fontSize="9.5" fontFamily="monospace">
                            {val}
                          </text>
                        </g>
                      );
                    })}
                    <text x={padX + li * groupW + groupW / 2} y={h - 10} textAnchor="middle" fill="#94a3b8" fontSize="10">
                      {lbl.slice(0, 10)}
                    </text>
                  </g>
                );
              })
            : series.map((s, si) => {
                const col = SERIES_COLORS[si % SERIES_COLORS.length];
                const pts = labels.map((_, li) => {
                  const x = labels.length <= 1 ? w / 2 : padX + (li / (labels.length - 1)) * plotW;
                  const y = padTop + plotH - ((s.values[li] ?? 0) / maxVal) * plotH;
                  return { x, y, val: s.values[li] ?? 0, lbl: labels[li] };
                });
                const d = pts.map((p, i) => `${i === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' ');
                return (
                  <g key={s.name}>
                    <path d={d} fill="none" stroke={col} strokeWidth="2.5" />
                    {pts.map((p, idx) => (
                      <g key={idx}>
                        <circle cx={p.x} cy={p.y} r="4" fill="#030712" stroke={col} strokeWidth="2" />
                        <text x={p.x} y={p.y - 8} textAnchor="middle" fill="#e2e8f0" fontSize="9.5" fontFamily="monospace">
                          {p.val}
                        </text>
                        {si === 0 && (
                          <text x={p.x} y={h - 10} textAnchor="middle" fill="#94a3b8" fontSize="10">
                            {p.lbl.slice(0, 10)}
                          </text>
                        )}
                      </g>
                    ))}
                  </g>
                );
              })}
        </svg>
      </div>

      {v.headers && v.rows && (
        <TableHoloView v={{ kind: 'table', title: v.title, headers: v.headers, rows: v.rows }} />
      )}
    </div>
  );
}

function TableHoloView({ v }: { v: Extract<HoloVisual, { kind: 'table' }> }) {
  return (
    <div className="overflow-x-auto rounded-xl border border-cyan-500/25 bg-slate-950/80">
      <table className="w-full text-left text-xs">
        <thead className="border-b border-cyan-500/30 bg-cyan-950/40 text-cyan-200">
          <tr>
            {v.headers.map((h, i) => (
              <th key={i} className="px-3 py-2 font-semibold">{h}</th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-800/80 text-slate-200">
          {v.rows.map((r, ri) => (
            <tr key={ri} className="hover:bg-cyan-500/5">
              {r.map((cell, ci) => (
                <td key={ci} className="px-3 py-1.5 font-mono text-[11px]">{cell}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function HoloVisualHUD({ activeVisual, history, onSelectVisual, onBackToCore }: HoloVisualHUDProps) {
  return (
    <div className="jarvis-chamfer jarvis-corner-ticks relative flex h-full flex-col gap-3 overflow-hidden p-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-cyan-500/20 pb-2.5">
        <div className="flex items-center gap-2">
          <span className="h-2 w-2 animate-pulse rounded-full bg-cyan-400 shadow-[0_0_8px_#22d3ee]" />
          <span className="jarvis-font-mono text-xs font-bold tracking-widest text-cyan-300">
            HOLO-DATA PROJECTION // {activeVisual ? activeVisual.title : 'STANDBY'}
          </span>
        </div>
        <button
          type="button"
          onClick={onBackToCore}
          className="flex items-center gap-1.5 rounded border border-cyan-500/40 bg-cyan-500/15 px-2.5 py-1 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/25"
        >
          <Box className="h-3.5 w-3.5" />
          返回核心投影
        </button>
      </div>

      {history.length > 1 && (
        <div className="flex flex-wrap gap-1.5">
          {history.map((item, idx) => (
            <button
              key={item.id || idx}
              type="button"
              onClick={() => onSelectVisual(item)}
              className={`rounded-full px-2.5 py-0.5 text-[11px] transition ${
                activeVisual === item
                  ? 'border border-cyan-400/60 bg-cyan-500/20 text-cyan-200'
                  : 'border border-slate-800 bg-slate-900/70 text-slate-400 hover:text-slate-200'
              }`}
            >
              {item.title}
            </button>
          ))}
        </div>
      )}

      <div className="min-h-0 flex-1 overflow-y-auto pr-1">
        {!activeVisual ? (
          <div className="flex h-full flex-col items-center justify-center gap-3 text-center">
            <div className="flex h-24 w-24 items-center justify-center rounded-full border border-cyan-500/30 bg-cyan-500/5 shadow-[0_0_30px_rgba(0,240,255,0.12)]">
              <Radar className="h-10 w-10 animate-spin text-cyan-400/70" style={{ animationDuration: '8s' }} />
            </div>
            <div className="text-sm font-semibold text-cyan-200">全息數據投影待機中</div>
            <p className="max-w-md text-xs text-slate-400">
              向 Jarvis 查詢天氣預報、數據比較、Markdown 表格或統計走勢，系統會自動萃取結構化圖表並投影到這個中央科技面板，右側只保留精簡文字。
            </p>
          </div>
        ) : activeVisual.kind === 'weather' ? (
          <WeatherHoloView v={activeVisual} />
        ) : activeVisual.kind === 'chart' ? (
          <ChartHoloView v={activeVisual} />
        ) : activeVisual.kind === 'table' ? (
          <TableHoloView v={activeVisual} />
        ) : activeVisual.kind === 'metrics' ? (
          <div className="grid grid-cols-2 gap-3 xl:grid-cols-3">
            {activeVisual.items.map((it, idx) => {
              const maxM = Math.max(1, ...activeVisual.items.map((x) => Math.abs(x.numeric_value)));
              const pct = Math.min(100, Math.round((Math.abs(it.numeric_value) / maxM) * 100));
              return (
                <div key={idx} className="rounded-xl border border-cyan-500/25 bg-slate-950/80 p-3.5">
                  <div className="text-[11px] text-slate-400">{it.label}</div>
                  <div className="mt-1 font-mono text-xl font-bold text-cyan-200">{it.value_text}</div>
                  <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-slate-800">
                    <div className="h-full bg-cyan-400" style={{ width: `${pct}%` }} />
                  </div>
                </div>
              );
            })}
          </div>
        ) : (
          <div className="flex h-full items-center justify-center rounded-xl border border-cyan-500/25 bg-slate-950/80 p-3">
            <img src={activeVisual.src} alt={activeVisual.title} className="max-h-full max-w-full rounded object-contain" />
          </div>
        )}
      </div>
    </div>
  );
}
