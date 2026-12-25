"""Phase 3: Local screen capture skill (`local-screen-inspect`) for Qwen3VL / Gemini Vision."""

from __future__ import annotations

import base64
import json
import subprocess
import time
from pathlib import Path
from typing import Any

from myjarvis.core.registry import ToolRegistry
from myjarvis.core.types import ToolResult
from myjarvis.tools._stubs import BaseTool, ToolSpec

_DEFAULT_SCREEN_DIR = Path.home() / ".openjarvis" / "screen_captures"


def _capture_screen_windows(out_path: Path, *, max_width: int = 1280) -> tuple[int, int]:
    """Capture primary screen via built-in Windows .NET System.Drawing (no Pillow required)."""
    out_escaped = str(out_path).replace("'", "''")
    ps_script = (
        "Add-Type -AssemblyName System.Windows.Forms,System.Drawing; "
        "$b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds; "
        "$bmp = New-Object System.Drawing.Bitmap($b.Width, $b.Height); "
        "$g = [System.Drawing.Graphics]::FromImage($bmp); "
        "$g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size); "
        f"$maxW = {int(max_width)}; "
        "if ($b.Width -gt $maxW) { "
        "  $nh = [int][Math]::Max(1, [Math]::Round($b.Height * ($maxW / [double]$b.Width))); "
        "  $scaled = New-Object System.Drawing.Bitmap($maxW, $nh); "
        "  $sg = [System.Drawing.Graphics]::FromImage($scaled); "
        "  $sg.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic; "
        "  $sg.DrawImage($bmp, 0, 0, $maxW, $nh); "
        "  $sg.Dispose(); $g.Dispose(); $bmp.Dispose(); "
        "  $scaled.Save('" + out_escaped + "', [System.Drawing.Imaging.ImageFormat]::Png); "
        "  $w = $scaled.Width; $h = $scaled.Height; $scaled.Dispose(); "
        "} else { "
        "  $g.Dispose(); "
        "  $bmp.Save('" + out_escaped + "', [System.Drawing.Imaging.ImageFormat]::Png); "
        "  $w = $bmp.Width; $h = $bmp.Height; $bmp.Dispose(); "
        "} "
        "Write-Output (\"$w,$h\")"
    )
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_script],
        capture_output=True,
        text=True,
        timeout=15.0,
        creationflags=flags,
        check=False,
    )
    if proc.returncode != 0 or not out_path.is_file():
        raise RuntimeError((proc.stderr or proc.stdout or "PowerShell 螢幕截圖失敗").strip()[:300])
    dims = (proc.stdout or "").strip().splitlines()[-1].split(",")
    return int(dims[0]), int(dims[1])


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
        try:
            from PIL import ImageGrab

            img = ImageGrab.grab(all_screens=False)
            img.save(str(out_path), format="PNG")
            w, h = img.size
        except ImportError:
            w, h = _capture_screen_windows(out_path)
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
