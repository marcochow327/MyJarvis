"""指令路由：白名單直接執行並紀錄；白名單以外或高風險動作一律交由 OpenUltron Pilot 並先彈確認。"""

from __future__ import annotations

import os
import re
import subprocess
import time
import uuid
from typing import Any

from ultron.jarvis_desktop.config import load_config, resolve_path

_HIGH_RISK_RE = re.compile(
    r"(刪除|del\b|rm\b|remove|覆寫|overwrite|傳送|發送|send|安裝|install|uninstall|移除|format|格式化|關機|重開機|shutdown)",
    re.I,
)
_PILOT_HINT_RE = re.compile(
    r"(pilot|幫我操作|幫我撳|幫我按|幫我開網頁|打開網頁|瀏覽器|截圖|滑鼠|點擊|輸入)",
    re.I,
)


class CommandRouter:
    def __init__(self, cfg: dict[str, Any] | None = None) -> None:
        self._cfg = cfg or load_config()
        self._pending: dict[str, dict[str, Any]] = {}
        self._log: list[dict[str, Any]] = []

    def list_log(self, limit: int = 50) -> list[dict[str, Any]]:
        return list(self._log[-limit:])

    def _record(self, entry: dict[str, Any]) -> None:
        self._log.append({"ts": time.strftime("%H:%M:%S"), **entry})
        if len(self._log) > 200:
            self._log = self._log[-200:]

    def route(self, text: str, models: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """解析使用者指令。回傳 kind: whitelist | confirm_required | chat。"""
        q = (text or "").strip()
        low = q.lower()

        # 1. 高風險關鍵字一律優先攔截確認（即使是打開／切換詞彙）
        if _HIGH_RISK_RE.search(q):
            return self._create_pending(
                kind="high_risk",
                title="高風險動作確認",
                will_do=f"將透過 OpenUltron Pilot／本機代理執行：「{q}」",
                target=q,
                risk_reason="包含刪除、覆寫、傳送、安裝或系統變更風險，未確認前絕不執行。",
            )

        # 2. 白名單：3D 視圖控制
        if any(k in q for k in ("爆炸", "分解", "拆開", "explode")):
            ev = {"type": "control_3d", "action": "explode", "value": 1.0}
            self._record({"kind": "whitelist", "title": "3D 爆炸分解", "status": "done", "detail": q})
            return {"kind": "whitelist", "reply": "好，已經幫你將 3D 模型爆炸分解。", "ui_event": ev}

        if any(k in q for k in ("合體", "復原", "還原", "assemble", "reset")):
            ev = {"type": "control_3d", "action": "assemble", "value": 0.0}
            self._record({"kind": "whitelist", "title": "3D 模型合體", "status": "done", "detail": q})
            return {"kind": "whitelist", "reply": "好，3D 模型已經合體還原。", "ui_event": ev}

        if any(k in q for k in ("旋轉", "轉一轉", "rotate")):
            ev = {"type": "control_3d", "action": "rotate", "delta": [0.0, 0.8]}
            self._record({"kind": "whitelist", "title": "3D 旋轉檢視", "status": "done", "detail": q})
            return {"kind": "whitelist", "reply": "已經旋轉 3D 檢視角度。", "ui_event": ev}

        # 3. 白名單：切換工作區
        ws_map = {
            "3d": ("3d", "3D 檢視區"),
            "模型": ("models", "本機模型管理"),
            "戰情": ("agents", "Agent 與系統監控"),
            "監控": ("agents", "Agent 與系統監控"),
            "紀錄": ("logs", "指令與 Pilot 紀錄"),
            "日誌": ("logs", "指令與 Pilot 紀錄"),
        }
        if any(k in q for k in ("切換", "去", "睇", "打開")):
            for key, (ws_id, ws_label) in ws_map.items():
                if key in low and ("工作區" in q or "頁面" in q or "面板" in q or "切換" in q):
                    ev = {"type": "switch_workspace", "workspace": ws_id}
                    self._record({"kind": "whitelist", "title": f"切換至{ws_label}", "status": "done", "detail": q})
                    return {"kind": "whitelist", "reply": f"已切換至{ws_label}。", "ui_event": ev}

        # 4. 白名單：切換模型
        if models and ("切換模型" in q or "轉用" in q or "換模型" in q):
            for m in models:
                if m["status"] in ("downloaded", "running") and m["name"].lower() in low:
                    ev = {"type": "switch_model", "model_id": m["id"]}
                    self._record({"kind": "whitelist", "title": f"切換模型 {m['name']}", "status": "done", "detail": q})
                    return {"kind": "whitelist", "reply": f"收到，準備切換至本機模型 {m['name']}。", "ui_event": ev}

        # 5. 白名單：開啟指定資料夾或安全程式
        wl = self._cfg.get("commands", {}).get("whitelist", {})
        if any(k in q for k in ("開啟", "打開", "open")):
            for folder in wl.get("folders", []):
                p = resolve_path(folder)
                if p.name.lower() in low or str(p).lower() in low:
                    if p.exists():
                        os.startfile(str(p))  # noqa: S606
                        self._record({"kind": "whitelist", "title": f"開啟資料夾 {p.name}", "status": "done", "detail": str(p)})
                        return {"kind": "whitelist", "reply": f"已開啟白名單資料夾：{p.name}。", "ui_event": None}
            app_aliases = {
                "記事本": "notepad",
                "notepad": "notepad",
                "小算盤": "calc",
                "計算機": "calc",
                "calc": "calc",
                "檔案總管": "explorer",
                "explorer": "explorer",
            }
            allowed_apps = {str(a).lower() for a in wl.get("apps", [])}
            for alias, exe in app_aliases.items():
                if alias in low and exe in allowed_apps:
                    subprocess.Popen([exe])  # noqa: S603
                    self._record({"kind": "whitelist", "title": f"開啟程式 {exe}", "status": "done", "detail": q})
                    return {"kind": "whitelist", "reply": f"已開啟白名單程式：{exe}。", "ui_event": None}

        # 6. 非白名單電腦操作 → 交由 OpenUltron Pilot，必須先確認
        if _PILOT_HINT_RE.search(q):
            return self._create_pending(
                kind="pilot",
                title="OpenUltron Pilot 操作確認",
                will_do=f"將啟動 OpenUltron Pilot 控制桌面執行：「{q}」",
                target=q,
                risk_reason="此動作屬於白名單以外的桌面操作，執行前必須由你確認。",
            )

        # 7. 一般廣東話對話
        return {"kind": "chat"}

    def _create_pending(self, *, kind: str, title: str, will_do: str, target: str, risk_reason: str) -> dict[str, Any]:
        action_id = uuid.uuid4().hex[:10]
        item = {
            "action_id": action_id,
            "kind": kind,
            "title": title,
            "will_do": will_do,
            "target": target,
            "risk_reason": risk_reason,
            "status": "pending",
        }
        self._pending[action_id] = item
        self._record({"kind": kind, "title": title, "status": "pending", "detail": will_do})
        return {"kind": "confirm_required", "pending_action": item}

    def confirm_action(self, action_id: str, approved: bool) -> dict[str, Any]:
        item = self._pending.get(action_id)
        if not item:
            raise ValueError(f"找不到待確認動作：{action_id}")
        if not approved:
            item["status"] = "cancelled"
            self._record({"kind": item["kind"], "title": item["title"], "status": "cancelled", "detail": "使用者取消，未執行"})
            return {"status": "cancelled", "reply": "明白，已經取消操作，唔會執行任何改動。"}

        item["status"] = "running"
        try:
            from ultron.server import pilot_mode

            pilot_mode.set_on(True)
            outputs = list(pilot_mode.run("jarvis-desktop", item["target"]))
            pilot_mode.set_on(False)
            summary = "\n".join(str(x) for x in outputs if x).strip() or "Pilot 已完成操作。"
            item["status"] = "done"
            self._record({"kind": item["kind"], "title": item["title"], "status": "done", "detail": summary[:200]})
            return {"status": "done", "reply": summary}
        except Exception as exc:
            item["status"] = "error"
            self._record({"kind": item["kind"], "title": item["title"], "status": "error", "detail": str(exc)})
            return {"status": "error", "reply": f"Pilot 執行失敗：{exc}"}
