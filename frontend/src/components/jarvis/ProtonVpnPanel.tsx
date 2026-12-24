import { useEffect, useState } from 'react';
import { jarvisFetch } from './apiClient';

export function ProtonVpnPanel() {
  const [installed, setInstalled] = useState<boolean | null>(null);
  const [message, setMessage] = useState('');
  const [opening, setOpening] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    const check = async () => {
      try {
        const response = await jarvisFetch('/api/jarvis/vpn/proton/status', {
          signal: controller.signal,
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const status: { installed: boolean } = await response.json();
        setInstalled(status.installed);
      } catch (error) {
        if (!controller.signal.aborted) {
          setMessage(`無法偵測 Proton VPN：${error instanceof Error ? error.message : String(error)}`);
        }
      }
    };
    void check();
    return () => controller.abort();
  }, []);

  const open = async () => {
    setOpening(true);
    setMessage('');
    try {
      const response = await jarvisFetch('/api/jarvis/vpn/proton/open', { method: 'POST' });
      const result: { detail?: string } = await response.json();
      if (!response.ok) throw new Error(result.detail || `HTTP ${response.status}`);
      setMessage(result.detail || '已啟動 Proton VPN。');
      setInstalled(true);
    } catch (error) {
      setMessage(`無法開啟 Proton VPN：${error instanceof Error ? error.message : String(error)}`);
    } finally {
      setOpening(false);
    }
  };

  return (
    <div className="space-y-2.5 rounded-xl border border-cyan-500/30 bg-cyan-950/15 p-3.5">
      <div className="flex items-center justify-between">
        <div className="font-bold text-cyan-300">VPN：Proton VPN</div>
        <span className="rounded-full bg-slate-800 px-2 py-0.5 text-[10px] text-slate-300">
          {installed === null ? '偵測中／狀態未知' : installed ? '已安裝' : '未偵測到'}
        </span>
      </div>
      <p className="text-[11px] leading-relaxed text-slate-300">
        開啟 Proton VPN 後，請在用戶端登入並自行連線，確認伺服器位置。免費方案不能直接選擇國家；
        開啟程式不代表 VPN 已連線，亦不保證 Gemini API 可用。
      </p>
      <button
        type="button"
        disabled={opening}
        onClick={() => void open()}
        className="rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-3 py-1.5 text-[11px] font-semibold text-cyan-200 hover:bg-cyan-500/25 disabled:opacity-50"
      >
        {opening ? '正在開啟…' : '開啟 Proton VPN'}
      </button>
      {message && <div role="status" className="text-[11px] text-slate-300">{message}</div>}
    </div>
  );
}
