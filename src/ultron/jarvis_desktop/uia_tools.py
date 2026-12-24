"""Windows UI Automation 控制項列舉與安全點擊（延遲載入 uiautomation）。"""

from __future__ import annotations

from typing import Any

_TARGET_TYPES = {
    "ButtonControl",
    "MenuItemControl",
    "HyperlinkControl",
    "TabItemControl",
    "ListItemControl",
    "CheckBoxControl",
    "EditControl",
    "Button",
    "MenuItem",
    "Hyperlink",
    "TabItem",
    "ListItem",
    "CheckBox",
    "Edit",
}
_LAST: list[tuple[dict[str, Any], Any]] = []


def list_controls(window_hint: str | None = None) -> list[dict[str, Any]]:
    global _LAST
    import uiautomation as auto  # noqa: PLC0415

    target_win = None
    hint = (window_hint or "").strip().lower()
    if hint:
        root = auto.GetRootControl()
        for child in root.GetChildren():
            name = (child.Name or "").strip()
            if hint in name.lower() and "jarvis" not in name.lower() and "ultron" not in name.lower():
                target_win = child
                break
        if target_win is None:
            raise ValueError(f"搵不到名稱包含「{window_hint}」嘅視窗。")
    else:
        fg = auto.GetForegroundControl()
        fg_name = (fg.Name or "") if fg else ""
        if not fg or "jarvis" in fg_name.lower() or "ultron" in fg_name.lower():
            root = auto.GetRootControl()
            for child in root.GetChildren():
                cname = (child.Name or "").strip()
                if cname and "jarvis" not in cname.lower() and "ultron" not in cname.lower():
                    target_win = child
                    break
        else:
            target_win = fg

    if target_win is None:
        raise ValueError("目前搵不到可操作嘅目標視窗，請先打開或切換去目標程式。")

    win_name = (target_win.Name or "未命名視窗").strip()
    results: list[tuple[dict[str, Any], Any]] = []

    def _walk(ctrl: Any, depth: int) -> None:
        if depth > 12 or len(results) >= 40:
            return
        try:
            children = ctrl.GetChildren()
        except Exception:
            return
        for ch in children:
            if len(results) >= 40:
                return
            ctype = getattr(ch, "ControlTypeName", "") or ""
            cname = (getattr(ch, "Name", "") or "").strip()
            if cname and (ctype in _TARGET_TYPES or ctype.replace("Control", "") in _TARGET_TYPES):
                idx = len(results) + 1
                results.append(
                    (
                        {
                            "n": idx,
                            "name": cname[:80],
                            "type": ctype.replace("Control", ""),
                            "window": win_name[:60],
                        },
                        ch,
                    )
                )
            _walk(ch, depth + 1)

    _walk(target_win, 0)
    _LAST = results
    return [item for item, _ in results]


def get_control_info(n: int) -> dict[str, Any]:
    if not _LAST:
        raise ValueError("尚未列出任何視窗控制項，請先講「列出按鈕」。")
    if n < 1 or n > len(_LAST):
        raise ValueError(f"編號 {n} 超出範圍（目前共有 {len(_LAST)} 個控制項）。")
    return _LAST[n - 1][0]


def click_control(n: int) -> str:
    info = get_control_info(n)
    ctrl = _LAST[n - 1][1]
    try:
        inv = ctrl.GetInvokePattern()
        if inv:
            inv.Invoke()
            return f"已點擊「{info['window']}」嘅第 {n} 項：[{info['type']}] {info['name']}"
    except Exception:
        pass
    ctrl.Click(simulateMove=False)
    return f"已點擊「{info['window']}」嘅第 {n} 項：[{info['type']}] {info['name']}"
