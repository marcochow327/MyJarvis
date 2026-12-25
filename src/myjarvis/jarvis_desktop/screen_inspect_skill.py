"""Phase 3: Local screen capture skill (`local-screen-inspect`) for Qwen3VL / Gemini Vision."""

from __future__ import annotations

import base64
import time
from pathlib import Path
from typing import Any

from myjarvis.core.registry import ToolRegistry
from myjarvis.core.types import ToolResult
from myjarvis.tools._stubs import BaseTool, ToolSpec

_DEFAULT_SCREEN_DIR = Path.home() / ".openjarvis" / "screen_captures"


def capture_screen_snapshot(
    *,
    output_dir: Path | None = None,
    note: str = "",
) -> dict[str, Any]:
    """Capture the current desktop screen to a PNG under ~/.openjarvis/screen_captures."""
    out_root = Path(output_dir) if output_dir else _DEFAULT_SCREEN_DIR
    out_root.mkdir(parents=True, exist_ok=True)
    out_path = out_root / f"screen_{time.strftime('%Y%m%d_%H%M%S')}_{int(time.time() * 1000) % 1000:03d}.png"
    try:
        from PIL import ImageGrab

        img = ImageGrab.grab(all_screens=False)
        img.save(str(out_path), format="PNG")
        w, h = img.size
        b64 = base64.b64encode(out_path.read_bytes()).decode("ascii")
        return {
            "ok": True,
            "image_path": str(out_path),
            "width": int(w),
            "height": int(h),
            "data_url": f"data:image/png;base64,{b64}",
            "note": note,
        }
    except Exception as exc:
        return {
            "ok": False,
            "error_code": "capture_failed",
            "error": f"螢幕截圖失敗：{exc}",
        }


def _register_screen_inspect_tool() -> None:
    if ToolRegistry.contains("local_screen_inspect"):
        return

    @ToolRegistry.register("local_screen_inspect")
    class LocalScreenInspectTool(BaseTool):
        tool_id = "local_screen_inspect"
        is_local = True

        @property
        def spec(self) -> ToolSpec:
            return ToolSpec(
                name="local_screen_inspect",
                description="Capture a local desktop screenshot for offline/online visual inspection (read-only).",
                parameters={
                    "type": "object",
                    "properties": {
                        "note": {"type": "string"},
                    },
                },
                category="vision",
                safety_level="read_only",
                strict_schema=True,
            )

        def execute(self, **params: Any) -> ToolResult:
            res = capture_screen_snapshot(note=str(params.get("note") or ""))
            if not res.get("ok"):
                return ToolResult(
                    tool_name="local_screen_inspect",
                    content=str(res.get("error") or "螢幕截圖失敗"),
                    success=False,
                    metadata={"structured": res, "error_code": res.get("error_code", "capture_failed")},
                )
            return ToolResult(
                tool_name="local_screen_inspect",
                content=f"已截取目前螢幕畫面（{res['width']}x{res['height']}）：{res['image_path']}",
                success=True,
                metadata={"structured": res},
            )


_register_screen_inspect_tool()

__all__ = ["capture_screen_snapshot"]
