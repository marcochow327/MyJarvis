import { useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, Download, ShieldAlert, XCircle } from 'lucide-react';
import type { PendingAction, PlanPreview } from './types';

export interface DownloadPreview {
  id: string;
  name: string;
  size_bytes: number;
  size_gb: number;
  target_path: string;
  drive: string;
  drive_free_gb: number;
  is_ssd_safe: boolean;
}

export function DownloadConfirmModal({
  preview,
  onConfirm,
  onCancel,
}: {
  preview: DownloadPreview | null;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  if (!preview) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4">
      <div className="w-full max-w-md rounded-2xl border border-amber-500/40 bg-slate-950 p-5 shadow-2xl">
        <div className="flex items-center gap-2 text-amber-300">
          <Download className="h-5 w-5" />
          <h3 className="text-base font-bold">確認下載本機模型至 SSD</h3>
        </div>
        <div className="mt-3 space-y-2 rounded-xl border border-slate-800 bg-slate-900/70 p-3 text-xs text-slate-200">
          <div><span className="text-slate-400">模型名稱：</span>{preview.name}</div>
          <div><span className="text-slate-400">下載大小：</span>{preview.size_gb} GB</div>
          <div className="break-all"><span className="text-slate-400">目標路徑：</span>{preview.target_path}</div>
          <div><span className="text-slate-400">目標磁碟可用空間：</span>{preview.drive} 剩餘 {preview.drive_free_gb} GB（SSD 安全路徑）</div>
        </div>
        <div className="mt-4 flex justify-end gap-2">
          <button
            type="button"
            onClick={onCancel}
            className="rounded-lg border border-slate-700 bg-slate-800 px-4 py-2 text-xs font-semibold text-slate-200 hover:bg-slate-700"
          >
            取消
          </button>
          <button
            type="button"
            onClick={onConfirm}
            className="rounded-lg bg-amber-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-amber-400"
          >
            確認開始下載
          </button>
        </div>
      </div>
    </div>
  );
}

export function PilotConfirmModal({
  action,
  onConfirm,
  onCancel,
}: {
  action: PendingAction | null;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  if (!action) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4">
      <div className="w-full max-w-md rounded-2xl border border-rose-500/50 bg-slate-950 p-5 shadow-2xl">
        <div className="flex items-center gap-2 text-rose-400">
          <ShieldAlert className="h-5 w-5" />
          <h3 className="text-base font-bold">{action.title}</h3>
        </div>
        <div className="mt-3 space-y-2 rounded-xl border border-slate-800 bg-slate-900/80 p-3 text-xs text-slate-200">
          <div className="font-semibold text-amber-300">將會執行：</div>
          <div>{action.will_do}</div>
          <div className="mt-2 flex items-start gap-1.5 text-rose-300">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span>{action.risk_reason}</span>
          </div>
        </div>
        <div className="mt-4 flex justify-end gap-2">
          <button
            type="button"
            onClick={onCancel}
            className="rounded-lg border border-slate-700 bg-slate-800 px-4 py-2 text-xs font-semibold text-slate-200 hover:bg-slate-700"
          >
            取消（不執行）
          </button>
          <button
            type="button"
            onClick={onConfirm}
            className="rounded-lg bg-rose-600 px-4 py-2 text-xs font-semibold text-white hover:bg-rose-500"
          >
            確認執行
          </button>
        </div>
      </div>
    </div>
  );
}

export function SelfCheckModal({
  report,
  onClose,
}: {
  report: { ok: boolean; items: { name: string; ok: boolean; detail: string; severity?: string }[] } | null;
  onClose: () => void;
}) {
  if (!report) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4">
      <div className="w-full max-w-lg rounded-2xl border border-cyan-500/40 bg-slate-950 p-5 shadow-2xl">
        <div className="flex items-center justify-between">
          <h3 className="text-base font-bold text-cyan-200">系統逐項自檢結果（--check）</h3>
          <div className="flex items-center gap-3">
            <span className={`text-xs ${report.ok ? 'text-emerald-300' : 'text-amber-300'}`}>{report.ok ? '必要項目正常' : '有項目需要處理'}</span>
            <button type="button" onClick={onClose} className="text-xs text-slate-400 hover:text-white">關閉</button>
          </div>
        </div>
        <div className="mt-3 max-h-96 space-y-2 overflow-y-auto pr-1">
          {report.items.map((it) => (
            <div key={it.name} className="flex items-start gap-2 rounded-lg border border-slate-800 bg-slate-900/70 p-2.5 text-xs">
              {it.ok ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" /> : it.severity === 'warning' ? <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" /> : <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />}
              <div>
                <div className="font-semibold text-slate-100">{it.name}</div>
                <div className="text-slate-400">{it.detail}</div>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export function PlanPreviewModal({
  plan,
  onApprove,
  onCancel,
}: {
  plan: PlanPreview | null;
  onApprove: (stepIds: string[]) => void;
  onCancel: () => void;
}) {
  const [checked, setChecked] = useState<Record<string, boolean>>({});

  useEffect(() => {
    if (!plan) return;
    const init: Record<string, boolean> = {};
    for (const s of plan.steps) init[s.step_id] = true;
    setChecked(init);
  }, [plan]);

  if (!plan) return null;
  const selectedIds = plan.steps.filter((s) => checked[s.step_id]).map((s) => s.step_id);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4">
      <div className="hud-panel-chamfer w-full max-w-xl border border-cyan-500/45 bg-slate-950/95 p-5 shadow-2xl">
        <div className="flex items-center justify-between gap-3">
          <h3 className="text-base font-bold text-cyan-200">{plan.title}</h3>
          <span className="text-xs text-slate-400">共 {plan.steps.length} 項</span>
        </div>
        <div className="mt-1 truncate text-xs text-slate-400">目標：{plan.folder}</div>
        <div className="mt-3 max-h-[50vh] space-y-1.5 overflow-y-auto pr-1">
          {plan.steps.map((s) => {
            const name = s.src.split(/[\\/]/).pop() || s.src;
            return (
              <label
                key={s.step_id}
                className="flex cursor-pointer items-center gap-2 rounded-lg border border-slate-800 bg-slate-900/70 px-3 py-2 text-xs hover:border-cyan-500/40"
              >
                <input
                  type="checkbox"
                  checked={!!checked[s.step_id]}
                  onChange={(e) => setChecked((prev) => ({ ...prev, [s.step_id]: e.target.checked }))}
                  className="accent-cyan-400"
                />
                <span className="truncate text-slate-200">{name}</span>
                <span className="text-cyan-400">→</span>
                <span className="truncate font-medium text-cyan-200">{s.label}</span>
              </label>
            );
          })}
        </div>
        <p className="mt-3 text-[11px] text-slate-400">
          每一步都會寫入操作日誌，完成後可一鍵還原。
        </p>
        <div className="mt-4 flex justify-end gap-2">
          <button
            type="button"
            onClick={onCancel}
            className="rounded-lg border border-slate-700 px-4 py-2 text-xs text-slate-300 hover:bg-slate-800"
          >
            取消
          </button>
          <button
            type="button"
            disabled={selectedIds.length === 0}
            onClick={() => onApprove(selectedIds)}
            className="rounded-lg bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-40"
          >
            批核並執行（{selectedIds.length} 項）
          </button>
        </div>
      </div>
    </div>
  );
}
