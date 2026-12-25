"""Safe local Blender 3D creation skill & schema-validated runner (OFF-04)."""

from __future__ import annotations

import json
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from myjarvis.core.registry import ToolRegistry
from myjarvis.core.types import ToolResult
from myjarvis.jarvis_desktop.config import assert_not_forbidden_drive, load_config, resolve_path
from myjarvis.jarvis_desktop.constraints import detect_blender
from myjarvis.jarvis_desktop.file_access import check_access
from myjarvis.tools._stubs import BaseTool, ToolSpec

RUNNER_SCRIPT = Path(__file__).resolve().with_name("blender_runner_script.py")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_DEFAULT_OUTPUT_ROOT = Path.home() / ".openjarvis" / "blender_outputs"


class MaterialSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_color: tuple[
        float, float, float
    ] = (0.2, 0.72, 0.92)
    roughness: float = Field(default=0.35, ge=0.0, le=1.0)
    metallic: float = Field(default=0.1, ge=0.0, le=1.0)

    def model_post_init(self, __context: Any) -> None:
        for c in self.base_color:
            if not (0.0 <= float(c) <= 1.0):
                raise ValueError("base_color channels must be between 0.0 and 1.0")


class PrimitiveSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["cube", "sphere", "cylinder", "cone", "torus", "plane"] = "cube"
    name: str = Field(default="Object", pattern=r"^[A-Za-z0-9_-]{1,40}$")
    location: tuple[float, float, float] = (0.0, 0.0, 0.5)
    rotation_deg: tuple[float, float, float] = (0.0, 0.0, 0.0)
    scale: tuple[float, float, float] = (1.0, 1.0, 1.0)
    material: MaterialSpec = Field(default_factory=MaterialSpec)

    def model_post_init(self, __context: Any) -> None:
        for v in self.location:
            if not (-50.0 <= float(v) <= 50.0):
                raise ValueError("location coordinates must be in [-50, 50]")
        for v in self.rotation_deg:
            if not (-360.0 <= float(v) <= 360.0):
                raise ValueError("rotation_deg values must be in [-360, 360]")
        for v in self.scale:
            if not (0.05 <= float(v) <= 20.0):
                raise ValueError("scale values must be in [0.05, 20.0]")


class CameraSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    location: tuple[float, float, float] = (4.5, -4.5, 3.2)
    target: tuple[float, float, float] = (0.0, 0.0, 0.6)
    lens_mm: float = Field(default=50.0, ge=14.0, le=200.0)


class RenderSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    engine: Literal["auto", "eevee", "cycles", "workbench"] = "auto"
    width: int = Field(default=512, ge=128, le=1280)
    height: int = Field(default=512, ge=128, le=1280)
    samples: int = Field(default=16, ge=1, le=64)


class BlenderSceneSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    template: Literal[
        "product_turntable", "simple_room", "abstract_sculpture", "custom"
    ] = "product_turntable"
    scene_name: str = Field(
        default="myjarvis_scene", pattern=r"^[A-Za-z0-9_-]{1,48}$"
    )
    objects: list[PrimitiveSpec] = Field(default_factory=list, max_length=24)
    camera: CameraSpec = Field(default_factory=CameraSpec)
    render: RenderSpec = Field(default_factory=RenderSpec)
    output_dir: Optional[str] = None


def resolve_safe_output_dir(
    output_dir: str | None,
    scene_name: str,
    cfg: dict[str, Any] | None = None,
    *,
    managed_root: Path | None = None,
) -> Path:
    """Resolve and validate the output directory, rejecting traversal and overwrites."""
    cfg = cfg or load_config()
    if output_dir:
        raw_parts = Path(output_dir).parts
        if ".." in raw_parts:
            raise ValueError("拒絕路徑穿越：output_dir 不可包含 '..'")
        target_dir = resolve_path(output_dir)
        assert_not_forbidden_drive(target_dir, cfg)
        ok, msg = check_access(target_dir, "write", cfg)
        if not ok:
            raise PermissionError(msg)
    else:
        base_raw = cfg.get("blender", {}).get("output_dir")
        base_root = managed_root or (resolve_path(base_raw) if base_raw else _DEFAULT_OUTPUT_ROOT)
        assert_not_forbidden_drive(base_root, cfg)
        target_dir = base_root / f"{scene_name}_{uuid.uuid4().hex[:8]}"

    target_dir.mkdir(parents=True, exist_ok=True)
    blend_path = target_dir / f"{scene_name}.blend"
    render_path = target_dir / f"{scene_name}.png"
    if blend_path.exists() or render_path.exists():
        raise FileExistsError(
            f"輸出檔案已存在，拒絕覆寫：{blend_path.name} / {render_path.name}"
        )
    return target_dir


def run_blender_scene(
    spec_dict: dict[str, Any],
    *,
    cfg: dict[str, Any] | None = None,
    timeout_seconds: float | None = None,
    cancel_event: threading.Event | None = None,
    managed_root: Path | None = None,
) -> dict[str, Any]:
    """Validate *spec_dict*, invoke Blender in background mode, and verify outputs."""
    t0 = time.monotonic()
    cfg = cfg or load_config()
    try:
        spec = BlenderSceneSpec.model_validate(spec_dict)
    except Exception as exc:
        return {
            "ok": False,
            "error_code": "invalid_spec",
            "error": f"場景規格驗證失敗：{exc}",
        }

    if cancel_event is not None and cancel_event.is_set():
        return {"ok": False, "error_code": "cancelled", "error": "Blender 任務已取消。"}

    blender = detect_blender(cfg)
    if not blender.get("installed"):
        return {
            "ok": False,
            "error_code": "blender_not_found",
            "error": blender.get("error") or "本機未安裝 Blender。",
        }

    try:
        out_dir = resolve_safe_output_dir(
            spec.output_dir, spec.scene_name, cfg, managed_root=managed_root
        )
    except Exception as exc:
        return {
            "ok": False,
            "error_code": "unsafe_output_dir",
            "error": str(exc),
        }

    blend_path = out_dir / f"{spec.scene_name}.blend"
    render_path = out_dir / f"{spec.scene_name}.png"
    spec_path = out_dir / "scene_spec.json"

    payload = spec.model_dump()
    payload["blend_path"] = str(blend_path)
    payload["render_path"] = str(render_path)
    spec_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    timeout = float(
        timeout_seconds
        if timeout_seconds is not None
        else cfg.get("blender", {}).get("default_timeout_seconds", 120.0)
    )
    cmd = [
        blender["executable"],
        "--background",
        "--factory-startup",
        "--python",
        str(RUNNER_SCRIPT),
        "--",
        str(spec_path),
    ]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=flags,
    )

    deadline = time.monotonic() + timeout
    while proc.poll() is None:
        if cancel_event is not None and cancel_event.is_set():
            proc.terminate()
            try:
                proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                proc.kill()
            return {"ok": False, "error_code": "cancelled", "error": "Blender 渲染已被取消。"}
        if time.monotonic() >= deadline:
            proc.terminate()
            try:
                proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                proc.kill()
            return {
                "ok": False,
                "error_code": "timeout",
                "error": f"Blender 執行逾時（>{timeout:.0f} 秒）。",
            }
        time.sleep(0.05)

    stdout_txt, stderr_txt = proc.communicate()
    if proc.returncode != 0:
        detail = (stderr_txt or stdout_txt or "").strip()[-400:]
        return {
            "ok": False,
            "error_code": "blender_process_failed",
            "error": f"Blender 結束碼 {proc.returncode}：{detail}",
        }

    if not blend_path.is_file() or blend_path.stat().st_size == 0:
        return {
            "ok": False,
            "error_code": "missing_blend_output",
            "error": f"未產生有效的 .blend 檔案：{blend_path}",
        }
    if not render_path.is_file() or render_path.stat().st_size < len(PNG_SIGNATURE):
        return {
            "ok": False,
            "error_code": "missing_render_output",
            "error": f"未產生有效的渲染圖檔：{render_path}",
        }
    if render_path.read_bytes()[: len(PNG_SIGNATURE)] != PNG_SIGNATURE:
        return {
            "ok": False,
            "error_code": "invalid_png_output",
            "error": f"渲染檔案並非有效 PNG：{render_path}",
        }

    return {
        "ok": True,
        "template": spec.template,
        "scene_name": spec.scene_name,
        "blend_path": str(blend_path),
        "render_path": str(render_path),
        "spec_path": str(spec_path),
        "object_count": len(spec.objects),
        "blender_version": blender.get("version", ""),
        "elapsed_ms": round((time.monotonic() - t0) * 1000),
    }


def _register_blender_tool() -> None:
    if ToolRegistry.contains("blender_scene_create"):
        return

    @ToolRegistry.register("blender_scene_create")
    class BlenderSceneCreateTool(BaseTool):
        tool_id = "blender_scene_create"
        is_local = True
        supports_cancellation = True

        def __init__(self, cfg: dict[str, Any] | None = None) -> None:
            self._cfg = cfg or load_config()

        @property
        def spec(self) -> ToolSpec:
            return ToolSpec(
                name="blender_scene_create",
                description="Create a local 3D .blend scene and PNG render from a validated scene specification.",
                parameters={
                    "type": "object",
                    "properties": {
                        "template": {
                            "type": "string",
                            "enum": ["product_turntable", "simple_room", "abstract_sculpture", "custom"],
                        },
                        "scene_name": {"type": "string"},
                        "objects": {"type": "array"},
                        "camera": {"type": "object"},
                        "render": {"type": "object"},
                        "output_dir": {"type": "string"},
                    },
                },
                category="3d",
                safety_level="reversible",
                timeout_seconds=120.0,
                strict_schema=True,
            )

        def execute(self, **params: Any) -> ToolResult:
            cancel_event = params.pop("_cancel_event", None)
            res = run_blender_scene(params, cfg=self._cfg, cancel_event=cancel_event)
            if not res.get("ok"):
                return ToolResult(
                    tool_name="blender_scene_create",
                    content=str(res.get("error", "Blender scene creation failed.")),
                    success=False,
                    metadata={"error_code": res.get("error_code", "blender_error"), "structured": res},
                )
            msg = f"已建立 3D 場景「{res['scene_name']}」：{res['blend_path']}（渲染：{res['render_path']}）"
            return ToolResult(
                tool_name="blender_scene_create",
                content=msg,
                success=True,
                metadata={"structured": res},
            )


_register_blender_tool()

__all__ = [
    "BlenderSceneSpec",
    "CameraSpec",
    "MaterialSpec",
    "PrimitiveSpec",
    "RenderSpec",
    "resolve_safe_output_dir",
    "run_blender_scene",
]
