"""MED-02: Local AI image & LoRA studio skills wrapping LocModel sd-cli.exe."""

from __future__ import annotations

import json
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from myjarvis.core.registry import ToolRegistry
from myjarvis.core.types import ToolResult
from myjarvis.jarvis_desktop.config import assert_not_forbidden_drive, load_config, resolve_path
from myjarvis.tools._stubs import BaseTool, ToolSpec

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_DEFAULT_MEDIA_OUT = Path.home() / ".openjarvis" / "media_outputs"
_LOCMODEL_SD_ROOT = Path.home() / "AppData" / "Local" / "LocModelData" / "engines" / "sd"
_BLACKLISTED_12GB_MODELS = ("wan2.2-a14b", "wan2.2_a14b", "a14b", "ltx-2.5", "ltx2.5")

IMAGE_PRESETS: dict[str, dict[str, int]] = {
    "concept_art": {"width": 768, "height": 512, "steps": 12},
    "character_turnaround": {"width": 768, "height": 512, "steps": 16},
    "seamless_pbr_texture": {"width": 512, "height": 512, "steps": 12},
    "ui_icon": {"width": 512, "height": 512, "steps": 10},
    "photo_realistic": {"width": 768, "height": 768, "steps": 20},
}


def find_sd_cli() -> Path | None:
    if not _LOCMODEL_SD_ROOT.exists():
        return None
    matches = sorted(_LOCMODEL_SD_ROOT.glob("*/sd-cli.exe"))
    return matches[-1] if matches else None


def discover_local_media_assets(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = cfg or load_config()
    models_root = resolve_path(cfg.get("locmodel", {}).get("models_dir", "E:/AI-Models")) / "image"
    sd_cli = find_sd_cli()
    models: list[dict[str, Any]] = []
    loras: list[dict[str, Any]] = []

    if models_root.exists():
        for p in sorted(models_root.rglob("*.gguf")):
            models.append(
                {
                    "name": p.stem,
                    "path": str(p),
                    "size_gb": round(p.stat().st_size / (1024**3), 2),
                }
            )
        lora_dir = models_root / "loras"
        if lora_dir.exists():
            for p in sorted(lora_dir.rglob("*.safetensors")):
                loras.append(
                    {
                        "name": p.stem,
                        "path": str(p),
                        "size_mb": round(p.stat().st_size / (1024**2), 2),
                    }
                )

    return {
        "sd_cli_path": str(sd_cli) if sd_cli else "",
        "sd_cli_exists": sd_cli is not None,
        "models_root": str(models_root),
        "models": models,
        "loras": loras,
        "presets": list(IMAGE_PRESETS.keys()),
    }


def resolve_sd_model_args(
    matched_model_path: Path,
    models_root: Path,
    *,
    preset: str = "",
    lora: str = "",
    lora_strength: float = 0.8,
) -> tuple[list[str], str]:
    """Build sd-cli.exe model/VAE/LLM/LoRA arguments for LocModel image models."""
    name_low = matched_model_path.name.lower()
    common_dir = models_root / "common"
    args: list[str] = []

    if "z-image-turbo" in name_low:
        args.extend(["--diffusion-model", str(matched_model_path)])
        vae = common_dir / "ae.safetensors"
        llm = common_dir / "Qwen3-4B-Instruct-2507-Q4_K_M.gguf"
        if vae.is_file():
            args.extend(["--vae", str(vae)])
        if llm.is_file():
            args.extend(["--llm", str(llm)])
        args.extend(["--vae-tiling", "--offload-to-cpu"])
    elif "qwen_image" in name_low or "qwen-image" in name_low:
        args.extend(["--diffusion-model", str(matched_model_path)])
        vae = common_dir / "qwen_image_2.1_vae_bf16.safetensors"
        llm = common_dir / "Qwen3VL-8B-Instruct-Q4_K_M.gguf"
        vit = common_dir / "mmproj-Qwen3VL-8B-Instruct-F16.gguf"
        if vae.is_file():
            args.extend(["--vae", str(vae)])
        if llm.is_file():
            args.extend(["--llm", str(llm)])
        if vit.is_file():
            args.extend(["--llm_vision", str(vit)])
        args.extend(["--vae-tiling", "--offload-to-cpu"])
    else:
        args.extend(["-m", str(matched_model_path)])

    if preset == "seamless_pbr_texture":
        args.append("--circular")

    lora_tag = ""
    if lora:
        lora_dir = models_root / "loras"
        args.extend(["--lora-model-dir", str(lora_dir)])
        stem = Path(lora).stem
        strength = max(0.0, min(1.5, float(lora_strength)))
        lora_tag = f"<lora:{stem}:{strength:.2f}>"

    return args, lora_tag


def generate_local_image(
    prompt: str,
    *,
    preset: str = "concept_art",
    model: str = "z-image-turbo",
    width: int | None = None,
    height: int | None = None,
    steps: int | None = None,
    seed: int = -1,
    lora: str = "",
    lora_strength: float = 0.8,
    output_dir: str | None = None,
    cfg: dict[str, Any] | None = None,
    gpu_lease: Any = None,
    timeout_seconds: int = 180,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    cfg = cfg or load_config()
    clean_prompt = str(prompt or "").strip()
    if not clean_prompt:
        return {"ok": False, "error_code": "invalid_input", "error": "prompt 不可為空"}
    if preset not in IMAGE_PRESETS:
        return {"ok": False, "error_code": "invalid_preset", "error": f"不支援的預設：{preset}"}
    model_low = (model or "").strip().lower()
    if any(bad in model_low for bad in _BLACKLISTED_12GB_MODELS):
        return {
            "ok": False,
            "error_code": "blacklisted_for_12gb_vram",
            "error": f"模型「{model}」已列入 RTX 3060 12GB 唔好做清單，拒絕執行。",
        }

    assets = discover_local_media_assets(cfg)
    if not assets["sd_cli_exists"]:
        return {"ok": False, "error_code": "sd_cli_missing", "error": "找不到 LocModel sd-cli.exe"}

    matched_model = next(
        (m for m in assets["models"] if model.lower() in m["name"].lower()),
        assets["models"][0] if assets["models"] else None,
    )
    if matched_model is None:
        return {"ok": False, "error_code": "model_missing", "error": "E:\\AI-Models\\image 內找不到可用 GGUF 模型"}

    preset_cfg = IMAGE_PRESETS[preset]
    w = max(256, min(1024, int(width or preset_cfg["width"])))
    h = max(256, min(1024, int(height or preset_cfg["height"])))
    st = max(4, min(40, int(steps or preset_cfg["steps"])))

    out_root = resolve_path(output_dir) if output_dir else _DEFAULT_MEDIA_OUT
    assert_not_forbidden_drive(out_root, cfg)
    out_root.mkdir(parents=True, exist_ok=True)
    job_id = uuid.uuid4().hex[:8]
    out_png = out_root / f"{preset}_{job_id}.png"
    meta_json = out_root / f"{preset}_{job_id}.json"

    lease_id = None
    if gpu_lease is not None:
        acq = gpu_lease.acquire(f"sd-cli:{preset}", min_free_vram_mib=3000)
        if not acq.get("ok"):
            return acq
        lease_id = acq["lease_id"]

    try:
        model_args, lora_tag = resolve_sd_model_args(
            Path(matched_model["path"]),
            Path(assets["models_root"]),
            preset=preset,
            lora=lora,
            lora_strength=lora_strength,
        )
        effective_prompt = (
            f"{clean_prompt} {lora_tag}".strip()
            if lora_tag and lora_tag not in clean_prompt
            else clean_prompt
        )
        cmd = [
            assets["sd_cli_path"],
            *model_args,
            "-p",
            effective_prompt,
            "-W",
            str(w),
            "-H",
            str(h),
            "--steps",
            str(st),
            "-s",
            str(int(seed)),
            "-o",
            str(out_png),
        ]

        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            creationflags=flags,
        )
        deadline = time.monotonic() + max(15, int(timeout_seconds))
        while proc.poll() is None:
            if cancel_event is not None and cancel_event.is_set():
                proc.terminate()
                return {"ok": False, "error_code": "cancelled", "error": "本機生圖已取消"}
            if time.monotonic() > deadline:
                proc.terminate()
                return {"ok": False, "error_code": "timeout", "error": f"sd-cli 逾時（>{timeout_seconds}s）"}
            time.sleep(0.25)

        stdout, stderr = proc.communicate()
        if proc.returncode != 0 or not out_png.exists() or not out_png.read_bytes().startswith(PNG_SIGNATURE):
            return {
                "ok": False,
                "error_code": "sd_cli_failed",
                "error": (stderr or stdout or "sd-cli 生圖失敗").strip()[-500:],
            }

        meta = {
            "prompt": clean_prompt,
            "preset": preset,
            "model": matched_model["name"],
            "width": w,
            "height": h,
            "steps": st,
            "seed": int(seed),
            "image_path": str(out_png),
        }
        meta_json.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"ok": True, "image_path": str(out_png), "metadata_path": str(meta_json), "meta": meta}
    finally:
        if gpu_lease is not None and lease_id is not None:
            gpu_lease.release(lease_id)


def register_local_media_tools(cfg: dict[str, Any] | None = None, gpu_lease: Any = None) -> None:
    if not ToolRegistry.contains("local_lora_list"):

        @ToolRegistry.register("local_lora_list")
        class LocalLoraListTool(BaseTool):
            tool_id = "local_lora_list"
            is_local = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="local_lora_list",
                    description="List installed LocModel image GGUF weights, sd-cli.exe, and LoRAs (read-only).",
                    parameters={"type": "object", "properties": {}},
                    category="media",
                    safety_level="read_only",
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                data = discover_local_media_assets(cfg)
                msg = f"sd-cli: {'就緒' if data['sd_cli_exists'] else '未找到'}｜影像模型：{len(data['models'])} 個｜LoRA：{len(data['loras'])} 個"
                return ToolResult(tool_name="local_lora_list", content=msg, success=True, metadata={"structured": data})

    if not ToolRegistry.contains("local_image_create"):

        @ToolRegistry.register("local_image_create")
        class LocalImageCreateTool(BaseTool):
            tool_id = "local_image_create"
            is_local = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="local_image_create",
                    description="Generate concept art or turnaround images offline using LocModel sd-cli.exe.",
                    parameters={
                        "type": "object",
                        "properties": {
                            "prompt": {"type": "string", "minLength": 1},
                            "preset": {"type": "string", "enum": list(IMAGE_PRESETS.keys())},
                            "model": {"type": "string"},
                            "seed": {"type": "integer"},
                        },
                        "required": ["prompt"],
                    },
                    category="media",
                    safety_level="reversible",
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                res = generate_local_image(
                    params["prompt"],
                    preset=str(params.get("preset") or "concept_art"),
                    model=str(params.get("model") or "z-image-turbo"),
                    seed=int(params.get("seed") if params.get("seed") is not None else -1),
                    cfg=cfg,
                    gpu_lease=gpu_lease,
                )
                if not res.get("ok"):
                    return ToolResult(
                        tool_name="local_image_create",
                        content=res.get("error", "生圖失敗"),
                        success=False,
                        metadata={"error_code": res.get("error_code"), "structured": res},
                    )
                return ToolResult(
                    tool_name="local_image_create",
                    content=f"已生成圖片：{res['image_path']}",
                    success=True,
                    metadata={"structured": res},
                )

    if not ToolRegistry.contains("local_texture_create"):

        @ToolRegistry.register("local_texture_create")
        class LocalTextureCreateTool(BaseTool):
            tool_id = "local_texture_create"
            is_local = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="local_texture_create",
                    description="Generate seamless PBR textures offline using LocModel sd-cli.exe.",
                    parameters={
                        "type": "object",
                        "properties": {
                            "prompt": {"type": "string", "minLength": 1},
                            "seed": {"type": "integer"},
                        },
                        "required": ["prompt"],
                    },
                    category="media",
                    safety_level="reversible",
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                res = generate_local_image(
                    f"seamless tileable PBR texture, {params['prompt']}",
                    preset="seamless_pbr_texture",
                    model="z-image-turbo",
                    seed=int(params.get("seed") if params.get("seed") is not None else -1),
                    cfg=cfg,
                    gpu_lease=gpu_lease,
                )
                if not res.get("ok"):
                    return ToolResult(
                        tool_name="local_texture_create",
                        content=res.get("error", "材質生成失敗"),
                        success=False,
                        metadata={"error_code": res.get("error_code"), "structured": res},
                    )
                return ToolResult(
                    tool_name="local_texture_create",
                    content=f"已生成無縫材質：{res['image_path']}",
                    success=True,
                    metadata={"structured": res},
                )


__all__ = ["IMAGE_PRESETS", "discover_local_media_assets", "generate_local_image", "register_local_media_tools"]
