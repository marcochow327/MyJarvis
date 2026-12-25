"""指令路由：白名單直接執行並紀錄；白名單以外或高風險動作一律交由 OpenUltron Pilot 並先彈確認。"""

from __future__ import annotations

import logging
import os
import re
import subprocess
import time
import uuid
import threading
from pathlib import Path
from typing import Any

from myjarvis.jarvis_desktop.action_log_store import (
    DEFAULT_ACTION_LOG_PATH,
    append_action_log,
    clear_action_log,
    load_action_log,
    sanitize_action_log_entry,
)
from myjarvis.jarvis_desktop.config import load_config, resolve_path
from myjarvis.jarvis_desktop.quick_actions import match_quick_action

_HIGH_RISK_RE = re.compile(
    r"(刪除|del\b|rm\b|remove|覆寫|overwrite|傳送|發送|send|安裝|install|uninstall|移除|format|格式化|關機|重開機|shutdown)",
    re.I,
)
_PILOT_HINT_RE = re.compile(
    r"(pilot|幫我操作|幫我撳|幫我按|幫我開網頁|打開網頁|瀏覽器|截圖|滑鼠|點擊|輸入)",
    re.I,
)
_FOREIGN_TZ_RE = re.compile(
    r"(美國|紐約|加州|洛杉磯|倫敦|英國|日本|東京|韓國|首爾|澳洲|悉尼|加拿大|歐洲|法國|巴黎|德國|新加坡|曼谷|台灣|台北|北京|上海)"
)
_LOCAL_TIME_RE = re.compile(
    r"^(?:請問)?(?:而家|依家|家陣|現在|目前)?(?:香港)?(?:幾點|幾點鐘|咩時間|什麼時間|幾多點|今日幾號|今天幾號|今日星期幾|今天星期幾|今日咩日子|what time|current time).*$",
    re.I,
)
_LOGGER = logging.getLogger(__name__)


def _match_local_time_query(q: str) -> str | None:
    if len(q) > 24 or _FOREIGN_TZ_RE.search(q) or not _LOCAL_TIME_RE.match(q):
        return None
    from datetime import datetime

    now = datetime.now().astimezone()
    h = now.hour
    period = "凌晨" if h < 5 else "朝早" if h < 12 else "中午" if h == 12 else "下午" if h < 18 else "晚上"
    h12 = h % 12 or 12
    wday = "一二三四五六日"[now.weekday()]
    return f"而家係{period} {h12} 點 {now.minute:02d} 分（{now.year} 年 {now.month} 月 {now.day} 日星期{wday}）。"


class CommandRouter:
    def __init__(
        self,
        cfg: dict[str, Any] | None = None,
        *,
        memory: Any = None,
        outcomes: Any = None,
        skills: Any = None,
        local_docs: Any = None,
        action_log_path: str | Path = DEFAULT_ACTION_LOG_PATH,
    ) -> None:
        self._cfg = cfg or load_config()
        self._memory = memory
        self._outcomes = outcomes
        self._skills = skills
        self._local_docs = local_docs
        self._pending: dict[str, dict[str, Any]] = {}
        self._action_log_path = Path(action_log_path)
        self._log: list[dict[str, Any]] = load_action_log(self._action_log_path)
        self._log_storage_error = ""
        self._log_lock = threading.Lock()

    def list_log(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._log_lock:
            return list(self._log[-limit:])

    @property
    def log_storage_error(self) -> str:
        with self._log_lock:
            return self._log_storage_error

    def _record(self, entry: dict[str, Any]) -> None:
        item = sanitize_action_log_entry({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), **entry})
        storage_error = ""
        try:
            append_action_log(item, self._action_log_path)
        except OSError as exc:
            storage_error = str(exc)
            _LOGGER.exception("Failed to persist Jarvis action history")
        with self._log_lock:
            self._log_storage_error = storage_error
            self._log.append(item)
            if len(self._log) > 200:
                self._log = self._log[-200:]

    def clear_log(self) -> int:
        with self._log_lock:
            removed = clear_action_log(self._action_log_path)
            self._log.clear()
            self._log_storage_error = ""
        return removed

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

        # 1b. 免 LLM 即時系統快捷指令（<50ms）
        qa = match_quick_action(q)
        if qa is not None:
            label, fn = qa
            fn()
            self._record({"kind": "whitelist", "title": label, "status": "done", "detail": q})
            return {"kind": "whitelist", "reply": f"已{label}。", "ui_event": None}

        # 1b2. 本機系統時間與日期即時查詢
        time_reply = _match_local_time_query(q)
        if time_reply is not None:
            self._record({"kind": "whitelist", "title": "查詢本機系統時間", "status": "done", "detail": time_reply})
            return {"kind": "whitelist", "reply": time_reply, "ui_event": None}

        # 1c. 跨對話長期記憶指令
        if self._memory is not None:
            m_rem = re.match(r"^(?:請)?(?:幫我)?(?:記住|記低|remember)\s*[：:，,\s]*(.+)$", q, re.I)
            if m_rem:
                content = m_rem.group(1).strip().strip("。！!")
                if content:
                    self._memory.add(content, category="fact", source="voice_or_chat")
                    self._record({"kind": "whitelist", "title": "新增長期記憶", "status": "done", "detail": content})
                    return {"kind": "whitelist", "reply": f"好，我記住咗：「{content}」", "ui_event": None}
            m_fgt = re.match(r"^(?:請)?(?:幫我)?(?:忘記|forget)\s*[：:，,\s]*(.+)$", q, re.I)
            if m_fgt:
                target_q = m_fgt.group(1).strip().strip("。！!")
                cnt = self._memory.forget_matching(target_q)
                self._record({"kind": "whitelist", "title": "刪除長期記憶", "status": "done", "detail": f"{target_q} ({cnt})"})
                if cnt > 0:
                    return {"kind": "whitelist", "reply": f"已經忘記 {cnt} 條同「{target_q}」相關嘅記憶。", "ui_event": None}
                return {"kind": "whitelist", "reply": "我記憶入面搵唔到相關內容。", "ui_event": None}
            if any(k in q for k in ("你記得我乜", "你記得啲咩", "我嘅記憶")):
                items = self._memory.list(limit=15)
                if not items:
                    return {"kind": "whitelist", "reply": "暫時未有記憶。", "ui_event": None}
                lines = [f"{i + 1}. {it['text']}" for i, it in enumerate(items)]
                return {"kind": "whitelist", "reply": "我而家記得：\n" + "\n".join(lines), "ui_event": None}

        # 1d. 多步驟資料夾整理預覽（Plan → Approve → Undo）
        if self._outcomes is not None and "整理" in q and any(k in low for k in ("資料夾", "folder", "下載", "downloads")):
            folder_path: str | None = None
            m_win = re.search(r"([A-Za-z]:\\[^\s「」\"]+|[A-Za-z]:/[^\s「」\"]+)", q)
            if m_win:
                folder_path = m_win.group(1)
            elif "下載" in q or "downloads" in low:
                folder_path = str(Path.home() / "Downloads")
            else:
                wl_folders = self._cfg.get("commands", {}).get("whitelist", {}).get("folders", [])
                for f in wl_folders:
                    p = resolve_path(f)
                    if p.name.lower() in low:
                        folder_path = str(p)
                        break
            if not folder_path:
                return {"kind": "whitelist", "reply": "請講清楚要整理邊個資料夾路徑（例如「整理下載資料夾」）。", "ui_event": None}
            try:
                plan = self._outcomes.build_organize_plan(folder_path)
                self._record({"kind": "plan", "title": plan["title"], "status": "preview", "detail": f"{len(plan['steps'])} 步"})
                return {"kind": "plan_preview", "plan": plan}
            except (PermissionError, ValueError) as exc:
                return {"kind": "whitelist", "reply": str(exc), "ui_event": None}

        # 1e. Windows UI Automation 列出控制項 / 確認點擊
        if "列出" in q and any(k in low for k in ("按鈕", "控制項", "buttons")):
            from myjarvis.jarvis_desktop import uia_tools

            m_hint = re.search(r"列出\s*(.+?)\s*(?:嘅|的)\s*(?:按鈕|控制項|buttons)", q, re.I)
            hint = m_hint.group(1).strip() if m_hint else None
            try:
                ctrls = uia_tools.list_controls(hint)
                if not ctrls:
                    return {"kind": "whitelist", "reply": "該視窗未搵到可操作嘅按鈕或控制項。", "ui_event": None}
                lines = [f"{c['n']}. [{c['type']}] {c['name']}" for c in ctrls]
                win = ctrls[0]["window"]
                return {"kind": "whitelist", "reply": f"「{win}」控制項：\n" + "\n".join(lines), "ui_event": None}
            except Exception as exc:
                return {"kind": "whitelist", "reply": str(exc), "ui_event": None}

        m_click = re.search(r"(?:撳|按)\s*第\s*(\d+)\s*個|click\s+(\d+)", q, re.I)
        if m_click:
            from myjarvis.jarvis_desktop import uia_tools

            idx = int(m_click.group(1) or m_click.group(2))
            try:
                info = uia_tools.get_control_info(idx)
                return self._create_pending(
                    kind="uia_click",
                    title="UI Automation 點擊確認",
                    will_do=f"將會喺「{info['window']}」點擊第 {idx} 項：[{info['type']}] {info['name']}",
                    target=str(idx),
                    risk_reason="會操作其他程式嘅介面，執行前必須確認。",
                )
            except Exception as exc:
                return {"kind": "whitelist", "reply": str(exc), "ui_event": None}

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
            site_aliases = {
                "youtube": ("YouTube", "https://www.youtube.com"),
                "google": ("Google", "https://www.google.com"),
                "github": ("GitHub", "https://github.com"),
                "wikipedia": ("Wikipedia", "https://zh.wikipedia.org"),
                "維基百科": ("維基百科", "https://zh.wikipedia.org"),
            }
            for alias, (label, url) in site_aliases.items():
                if alias in low:
                    import webbrowser

                    webbrowser.open(url)
                    self._record({"kind": "whitelist", "title": f"開啟網站 {label}", "status": "done", "detail": url})
                    return {"kind": "whitelist", "reply": f"已為你打開 {label}。", "ui_event": None}

        # 6. 非白名單電腦操作 → 交由 OpenUltron Pilot，必須先確認
        if _PILOT_HINT_RE.search(q):
            return self._create_pending(
                kind="pilot",
                title="OpenUltron Pilot 操作確認",
                will_do=f"將啟動 OpenUltron Pilot 控制桌面執行：「{q}」",
                target=q,
                risk_reason="此動作屬於白名單以外的桌面操作，執行前必須由你確認。",
            )

        # 6b. 本機技能明確呼叫 (/skill <name> [json_args]) 與自然語言快捷技能
        if self._skills is not None:
            m_auto = re.match(r"^/(?:auto|plan)\s+([\s\S]+)$", q, re.I)
            if m_auto:
                import json as _json
                from myjarvis.jarvis_desktop.offline_autonomy import (
                    execute_offline_workflow,
                    plan_offline_workflow,
                )

                goal = m_auto.group(1).strip()
                plan = plan_offline_workflow(goal, self._skills)
                if not plan.get("ok"):
                    return {"kind": "whitelist", "reply": str(plan.get("error") or "規劃失敗。"), "ui_event": None}
                if q.lower().startswith("/plan"):
                    steps_txt = "\n".join(
                        f"{i + 1}. {s['skill']} ({s['safety_level']})"
                        for i, s in enumerate(plan.get("steps", []))
                    )
                    return {"kind": "whitelist", "reply": f"離線工作流預覽：\n{steps_txt}", "ui_event": None}
                exec_res = execute_offline_workflow(plan, self._skills, approved=False)
                if exec_res.get("status") == "confirm_required":
                    return self._create_pending(
                        kind="skill_confirm",
                        title=f"離線工作流確認：{exec_res.get('pending_skill')}",
                        will_do=f"將執行需要確認的離線步驟：{goal}",
                        target=_json.dumps({"skill": exec_res.get("pending_skill"), "inputs": {}}, ensure_ascii=False),
                        risk_reason="此離線工作流包含需要使用者批核的步驟。",
                    )
                self._record({"kind": "autonomy", "title": f"離線自主執行：{goal[:60]}", "status": "done" if exec_res.get("ok") else "error", "detail": str(exec_res.get("final_content") or exec_res.get("error") or "")[:160]})
                return {"kind": "whitelist", "reply": str(exec_res.get("final_content") or exec_res.get("error") or "完成。"), "ui_event": None}

            m_skill = re.match(r"^/skill\s+([a-z0-9-]+)(?:\s+([\s\S]+))?$", q, re.I)
            if m_skill:
                sname = m_skill.group(1).strip().lower()
                raw_args = (m_skill.group(2) or "").strip()
                inputs: dict[str, Any] = {}
                if raw_args:
                    import json as _json

                    try:
                        parsed_args = _json.loads(raw_args)
                        if isinstance(parsed_args, dict):
                            inputs = parsed_args
                    except ValueError:
                        inputs = {"query": raw_args, "text": raw_args}
                res = self._skills.run_skill(sname, inputs)
                if res.get("status") == "confirm_required":
                    return self._create_pending(
                        kind="skill_confirm",
                        title=f"技能確認：{sname}",
                        will_do=f"將執行需要確認的本機技能「{sname}」：{inputs}",
                        target=_json.dumps({"skill": sname, "inputs": inputs}, ensure_ascii=False),
                        risk_reason=str(res.get("error", "此技能需要使用者確認。")),
                    )
                self._record({"kind": "skill", "title": f"技能 {sname}", "status": "done" if res.get("ok") else "error", "detail": str(res.get("content") or res.get("error") or "")[:160]})
                reply = str(res.get("content") or res.get("error") or "技能執行完成。")
                return {"kind": "whitelist", "reply": reply, "ui_event": None}

            m_doc = re.match(r"^(?:搜尋本機文件|檢索本機文件|search local docs)\s*[：:，,\s]*(.+)$", q, re.I)
            if m_doc:
                res = self._skills.run_skill("local-doc-search", {"query": m_doc.group(1).strip(), "top_k": 5})
                self._record({"kind": "skill", "title": "本機文件檢索", "status": "done" if res.get("ok") else "error", "detail": m_doc.group(1).strip()[:120]})
                return {"kind": "whitelist", "reply": str(res.get("content") or res.get("error") or ""), "ui_event": None}

            if any(k in low for k in ("系統規格", "硬件規格", "檢視硬件", "system constraints")):
                res = self._skills.run_skill("local-system-inspect", {"mode": "summary"})
                self._record({"kind": "skill", "title": "本機系統規格檢查", "status": "done" if res.get("ok") else "error", "detail": str(res.get("content") or "")[:120]})
                return {"kind": "whitelist", "reply": str(res.get("content") or res.get("error") or ""), "ui_event": None}

            if ("blender" in low or "3d 場景" in low or "3d場景" in low) and any(k in low for k in ("建立", "生成", "製作", "create", "render")):
                tmpl = "simple_room" if any(k in low for k in ("房間", "room")) else (
                    "abstract_sculpture" if any(k in low for k in ("抽象", "雕塑", "abstract")) else "product_turntable"
                )
                res = self._skills.run_skill("blender-3d-create", {"template": tmpl, "scene_name": "myjarvis_scene"})
                self._record({"kind": "skill", "title": f"Blender 3D ({tmpl})", "status": "done" if res.get("ok") else "error", "detail": str(res.get("content") or res.get("error") or "")[:160]})
                return {"kind": "whitelist", "reply": str(res.get("content") or res.get("error") or ""), "ui_event": None}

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

    def cancel_all_pending(self) -> int:
        cnt = 0
        for item in self._pending.values():
            if item.get("status") == "pending":
                item["status"] = "cancelled"
                cnt += 1
        if cnt:
            self._record({"kind": "emergency", "title": "緊急停止", "status": "cancelled", "detail": f"已取消 {cnt} 項待確認操作"})
        return cnt

    def confirm_action(self, action_id: str, approved: bool) -> dict[str, Any]:
        item = self._pending.get(action_id)
        if not item:
            raise ValueError(f"找不到待確認動作：{action_id}")
        if not approved:
            item["status"] = "cancelled"
            self._record({"kind": item["kind"], "title": item["title"], "status": "cancelled", "detail": "使用者取消，未執行"})
            return {"status": "cancelled", "reply": "明白，已經取消操作，唔會執行任何改動。"}

        if item.get("kind") == "skill_confirm" and self._skills is not None:
            import json as _json
            from myjarvis.jarvis_desktop.local_tool_loop import extract_tool_visual

            item["status"] = "running"
            try:
                payload = _json.loads(item["target"])
                res = self._skills.run_skill(payload["skill"], payload.get("inputs", {}), approved=True)
                ok = bool(res.get("ok"))
                item["status"] = "done" if ok else "error"
                msg = str(res.get("content") or res.get("error") or "技能執行完成。")
                vis = extract_tool_visual(
                    [{"skill": payload["skill"], "ok": ok, "structured": res.get("structured") or {}}]
                )
                self._record({"kind": "skill", "title": item["title"], "status": item["status"], "detail": msg[:160]})
                return {"status": item["status"], "reply": msg, "visual": vis}
            except Exception as exc:
                item["status"] = "error"
                self._record({"kind": "skill", "title": item["title"], "status": "error", "detail": str(exc)})
                return {"status": "error", "reply": f"技能執行失敗：{exc}"}

        if item.get("kind") == "uia_click":
            from myjarvis.jarvis_desktop import uia_tools

            item["status"] = "running"
            try:
                res_msg = uia_tools.click_control(int(item["target"]))
                item["status"] = "done"
                self._record({"kind": "uia_click", "title": item["title"], "status": "done", "detail": res_msg})
                return {"status": "done", "reply": res_msg}
            except Exception as exc:
                item["status"] = "error"
                self._record({"kind": "uia_click", "title": item["title"], "status": "error", "detail": str(exc)})
                return {"status": "error", "reply": f"UI 點擊失敗：{exc}"}

        item["status"] = "running"
        try:
            from myjarvis.server import pilot_mode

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
