"""MED-03/04/05: Wan 2.2 TI2V 5B local video, offline LoRA dataset prep, and approval-gated LoRA training."""

from __future__ import annotations

import hashlib
import json
import struct
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from myjarvis.core.registry import ToolRegistry
from myjarvis.core.types import ToolResult
from myjarvis.jarvis_desktop.config import assert_not_forbidden_drive, load_config, resolve_path
from myjarvis.jarvis_desktop.constraints import collect_deployment_constraints
from myjarvis.jarvis_desktop.file_access import check_access
from myjarvis.jarvis_desktop.local_media_skill import find_sd_cli
from myjarvis.jarvis_desktop.video_cutting_skill import extract_video_frames, probe_video
from myjarvis.security.file_policy import is_sensitive_file
from myjarvis.tools._stubs import BaseTool, ToolSpec

_DEFAULT_VIDEO_MEDIA_OUT = Path.home() / ".openjarvis" / "media_outputs"
_DEFAULT_DATASET_OUT = Path.home() / ".openjarvis" / "lora_datasets"

VIDEO_PRESETS: dict[str, dict[str, int]] = {
    "480p_fast": {"width": 640, "height": 384, "frames": 25, "fps": 16, "steps": 16},
    "480p_standard": {"width": 832, "height": 480, "frames": 41, "fps": 16, "steps": 20},
    "720p_short": {"width": 1024, "height": 576, "frames": 25, "fps": 16, "steps": 20},
}

_BLACKLISTED_VIDEO_MODELS = ("wan2.2-a14b", "wan2.2_a14b", "a14b", "ltx-2.5", "ltx2.5")
_IMAGE_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp"})
_VIDEO_EXTS = frozenset({".mp4", ".mov", ".webm", ".mkv"})
_LORA_BASE_MODELS = {
    "z-image-turbo": {"rel": "z-image-turbo/z-image-turbo-Q8_0.gguf", "est_vram_gb": 8.5},
    "qwen-image-2.1": {"rel": "qwen-image-2.1/qwen_image_2.1-Q4_K.gguf", "est_vram_gb": 9.5},
    "wan2.2-ti2v-5b": {"rel": "wan2.2-ti2v-5b/Wan2.2-TI2V-5B-Q8_0.gguf", "est_vram_gb": 10.5, "blocks_to_swap": 20},
}


def generate_local_video(
    prompt: str,
    *,
    preset: str = "480p_fast",
    model: str = "wan2.2-ti2v-5b",
    init_image: str | None = None,
    seed: int = -1,
    output_dir: str | None = None,
    cfg: dict[str, Any] | None = None,
    gpu_lease: Any = None,
    timeout_seconds: int = 300,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    """Generate a bounded local video via LocModel sd-cli.exe using Wan 2.2 TI2V 5B."""
    cfg = cfg or load_config()
    clean_prompt = str(prompt or "").strip()
    if not clean_prompt:
        return {"ok": False, "error_code": "invalid_input", "error": "prompt 不可為空"}
    if preset not in VIDEO_PRESETS:
        return {"ok": False, "error_code": "invalid_preset", "error": f"不支援的影片預設：{preset}"}

    model_low = (model or "").strip().lower()
    if any(bad in model_low for bad in _BLACKLISTED_VIDEO_MODELS):
        return {
            "ok": False,
            "error_code": "blacklisted_for_12gb_vram",
            "error": f"模型「{model}」已列入 RTX 3060 12GB 唔好做清單（單鏡過慢或超出 VRAM），請改用 wan2.2-ti2v-5b。",
        }

    sd_cli = find_sd_cli()
    if sd_cli is None:
        return {"ok": False, "error_code": "sd_cli_missing", "error": "找不到 LocModel sd-cli.exe"}

    models_root = resolve_path(cfg.get("locmodel", {}).get("models_dir", "E:/AI-Models")) / "image"
    wan5b = models_root / "wan2.2-ti2v-5b" / "Wan2.2-TI2V-5B-Q8_0.gguf"
    wan_vae = models_root / "common" / "wan_2.1_vae.safetensors"
    umt5 = models_root / "common" / "umt5-xxl-encoder-Q8_0.gguf"
    if not wan5b.is_file():
        return {"ok": False, "error_code": "model_missing", "error": f"找不到本機影片模型：{wan5b}"}

    out_root = resolve_path(output_dir) if output_dir else _DEFAULT_VIDEO_MEDIA_OUT
    assert_not_forbidden_drive(out_root, cfg)
    out_root.mkdir(parents=True, exist_ok=True)
    job_id = uuid.uuid4().hex[:8]
    out_mp4 = out_root / f"wan5b_{preset}_{job_id}.mp4"
    meta_json = out_root / f"wan5b_{preset}_{job_id}.json"

    p_cfg = VIDEO_PRESETS[preset]
    lease_id = None
    if gpu_lease is not None:
        acq = gpu_lease.acquire(f"sd-cli-vid:{preset}", min_free_vram_mib=4500)
        if not acq.get("ok"):
            return acq
        lease_id = acq["lease_id"]

    try:
        cmd = [
            str(sd_cli),
            "-M",
            "vid_gen",
            "--diffusion-model",
            str(wan5b),
        ]
        if wan_vae.is_file():
            cmd.extend(["--vae", str(wan_vae)])
        if umt5.is_file():
            cmd.extend(["--t5xxl", str(umt5)])
        cmd.extend(
            [
                "--vae-tiling",
                "--offload-to-cpu",
                "-W",
                str(p_cfg["width"]),
                "-H",
                str(p_cfg["height"]),
                "--video-frames",
                str(p_cfg["frames"]),
                "--fps",
                str(p_cfg["fps"]),
                "--steps",
                str(p_cfg["steps"]),
                "-s",
                str(int(seed)),
                "-p",
                clean_prompt,
                "-o",
                str(out_mp4),
            ]
        )
        if init_image:
            init_p = Path(init_image).expanduser()
            if not init_p.is_file():
                return {"ok": False, "error_code": "file_not_found", "error": f"找不到起始圖片：{init_p}"}
            cmd.extend(["-i", str(init_p)])

        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            creationflags=flags,
        )
        deadline = time.monotonic() + max(20, int(timeout_seconds))
        while proc.poll() is None:
            if cancel_event is not None and cancel_event.is_set():
                proc.terminate()
                return {"ok": False, "error_code": "cancelled", "error": "本機影片生成已取消"}
            if time.monotonic() > deadline:
                proc.terminate()
                return {"ok": False, "error_code": "timeout", "error": f"影片生成逾時（>{timeout_seconds}s）"}
            time.sleep(0.25)

        stdout, stderr = proc.communicate()
        if proc.returncode != 0 or not out_mp4.is_file() or out_mp4.stat().st_size == 0:
            return {
                "ok": False,
                "error_code": "sd_cli_failed",
                "error": (stderr or stdout or "sd-cli 影片生成失敗").strip()[-500:],
            }

        probe = probe_video(out_mp4)
        meta = {
            "prompt": clean_prompt,
            "preset": preset,
            "model": "Wan2.2-TI2V-5B-Q8_0",
            "video_path": str(out_mp4),
            "probe": probe if probe.get("ok") else {},
        }
        meta_json.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"ok": True, "video_path": str(out_mp4), "metadata_path": str(meta_json), "meta": meta}
    finally:
        if gpu_lease is not None and lease_id is not None:
            gpu_lease.release(lease_id)


def _image_dimensions(path: Path) -> tuple[int, int]:
    """Read PNG/JPEG dimensions without requiring Pillow."""
    try:
        data = path.read_bytes()[:32]
        if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
            w, h = struct.unpack(">II", data[16:24])
            return int(w), int(h)
    except Exception:
        pass
    return 0, 0


def prepare_lora_dataset(
    source_dir: str | Path,
    *,
    trigger_word: str = "myjarvis_style",
    output_dir: str | Path | None = None,
    enforce_permissions: bool = True,
    caption_fn: Callable[[Path, str], str] | None = None,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Prepare and caption a LoRA dataset from a user-approved local folder (MED-04)."""
    cfg = cfg or load_config()
    src = resolve_path(source_dir)
    if enforce_permissions:
        ok, msg = check_access(src, "read", cfg)
        if not ok:
            return {"ok": False, "error_code": "permission_denied", "error": msg}
    if not src.is_dir():
        return {"ok": False, "error_code": "not_found", "error": f"找不到資料夾：{src}"}

    if output_dir:
        if ".." in Path(output_dir).parts:
            return {"ok": False, "error_code": "path_traversal", "error": "output_dir 不可包含 '..'"}
        out_dir = resolve_path(output_dir)
    else:
        out_dir = _DEFAULT_DATASET_OUT / f"{trigger_word}_{uuid.uuid4().hex[:8]}"

    try:
        assert_not_forbidden_drive(out_dir, cfg)
    except ValueError as exc:
        return {"ok": False, "error_code": "forbidden_drive", "error": str(exc)}
    out_dir.mkdir(parents=True, exist_ok=True)

    seen_hashes: set[str] = set()
    items: list[dict[str, Any]] = []
    buckets: dict[str, int] = {}
    skipped_secrets: list[str] = []
    duplicates_removed = 0

    for item in sorted(src.rglob("*")):
        if item.is_dir():
            continue
        if is_sensitive_file(item):
            skipped_secrets.append(str(item))
            continue
        suf = item.suffix.lower()
        if suf in _VIDEO_EXTS:
            frames_res = extract_video_frames(
                item, fps=1.0, max_frames=4, output_dir=str(out_dir / f"frames_{item.stem}")
            )
            if frames_res.get("ok"):
                for fp in frames_res.get("frames", []):
                    p = Path(fp)
                    h = hashlib.sha256(p.read_bytes()).hexdigest()
                    if h in seen_hashes:
                        duplicates_removed += 1
                        continue
                    seen_hashes.add(h)
                    w, ht = _image_dimensions(p)
                    bucket = f"{w}x{ht}" if w and ht else "unknown"
                    buckets[bucket] = buckets.get(bucket, 0) + 1
                    cap = caption_fn(p, trigger_word) if caption_fn else f"{trigger_word}, keyframe from {item.stem}"
                    p.with_suffix(".txt").write_text(cap, encoding="utf-8")
                    items.append({"file": str(p), "caption_file": str(p.with_suffix(".txt")), "bucket": bucket})
            continue
        if suf not in _IMAGE_EXTS:
            continue

        raw_bytes = item.read_bytes()
        h = hashlib.sha256(raw_bytes).hexdigest()
        if h in seen_hashes:
            duplicates_removed += 1
            continue
        seen_hashes.add(h)
        w, ht = _image_dimensions(item)
        bucket = f"{w}x{ht}" if w and ht else "unknown"
        buckets[bucket] = buckets.get(bucket, 0) + 1
        cap = caption_fn(item, trigger_word) if caption_fn else f"{trigger_word}, {item.stem.replace('_', ' ')}"
        cap_path = out_dir / f"{item.stem}.txt"
        cap_path.write_text(cap, encoding="utf-8")
        items.append({"file": str(item), "caption_file": str(cap_path), "bucket": bucket})

    summary = {
        "ok": True,
        "trigger_word": trigger_word,
        "source_dir": str(src),
        "dataset_dir": str(out_dir),
        "review_status": "pending_review",
        "item_count": len(items),
        "duplicates_removed": duplicates_removed,
        "skipped_secrets": skipped_secrets,
        "buckets": buckets,
        "items": items,
    }
    summary_path = out_dir / "dataset_summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return {**summary, "summary_path": str(summary_path)}


def plan_lora_training(
    dataset_dir: str | Path,
    *,
    base_model: str = "wan2.2-ti2v-5b",
    lora_name: str = "myjarvis_lora",
    rank: int = 16,
    steps: int = 400,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate a hardware-aware LoRA training preflight plan for RTX 3060 12GB (MED-05)."""
    cfg = cfg or load_config()
    model_low = (base_model or "").strip().lower()
    if any(bad in model_low for bad in _BLACKLISTED_VIDEO_MODELS):
        return {
            "ok": False,
            "error_code": "blacklisted_for_12gb_vram",
            "error": f"模型「{base_model}」不適合於 RTX 3060 12GB 本機訓練，請改用 wan2.2-ti2v-5b 或 z-image-turbo。",
        }
    if model_low not in _LORA_BASE_MODELS:
        return {"ok": False, "error_code": "unsupported_model", "error": f"不支援的訓練基底：{base_model}"}

    ds_dir = resolve_path(dataset_dir)
    summary_path = ds_dir / "dataset_summary.json"
    if not summary_path.is_file():
        return {"ok": False, "error_code": "dataset_not_prepared", "error": f"找不到 dataset_summary.json：{summary_path}"}
    ds_data = json.loads(summary_path.read_text(encoding="utf-8"))
    if int(ds_data.get("item_count", 0)) == 0:
        return {"ok": False, "error_code": "empty_dataset", "error": "資料集為空，無法訓練。"}

    models_root = resolve_path(cfg.get("locmodel", {}).get("models_dir", "E:/AI-Models"))
    output_lora = models_root / "image" / "loras" / f"{lora_name}_v1.safetensors"
    try:
        assert_not_forbidden_drive(output_lora, cfg)
    except ValueError as exc:
        return {"ok": False, "error_code": "forbidden_drive", "error": str(exc)}

    constraints = collect_deployment_constraints(cfg, probe_cli=False)
    trainer_python = Path(str(cfg.get("lora_trainer", {}).get("python_exe", "E:/AI-Models/trainers/musubi-tuner/.venv/Scripts/python.exe")))
    trainer_installed = trainer_python.is_file()

    m_info = _LORA_BASE_MODELS[model_low]
    warnings: list[str] = []
    if ds_data.get("review_status") != "approved":
        warnings.append("dataset_summary.json 尚未標記為 approved，正式訓練前需先人工覆核。")
    if not trainer_installed:
        warnings.append(f"未偵測到本機訓練器環境：{trainer_python}（需使用者明確批核後安裝）。")

    return {
        "ok": True,
        "base_model": model_low,
        "base_model_path": str(models_root / "image" / m_info["rel"]),
        "output_lora_path": str(output_lora),
        "dataset_items": ds_data.get("item_count", 0),
        "review_status": ds_data.get("review_status", "pending_review"),
        "trainer_installed": trainer_installed,
        "hyperparameters": {
            "rank": max(4, min(64, int(rank))),
            "steps": max(50, min(5000, int(steps))),
            "fp8_base": True,
            "gradient_checkpointing": True,
            "cache_latents": True,
            "blocks_to_swap": m_info.get("blocks_to_swap", 0),
        },
        "estimated_vram_gb": m_info["est_vram_gb"],
        "ram_total_gb": constraints["ram"]["total_gb"],
        "warnings": warnings,
    }


def run_lora_training(
    dataset_dir: str | Path,
    *,
    base_model: str = "wan2.2-ti2v-5b",
    lora_name: str = "myjarvis_lora",
    approved: bool = False,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Approval-gated LoRA training launcher (never installs trainers or weights automatically)."""
    if not approved:
        return {
            "ok": False,
            "status": "confirm_required",
            "error_code": "approval_required",
            "error": "LoRA 訓練屬於高資源操作，必須先由使用者明確批核。",
        }
    plan = plan_lora_training(dataset_dir, base_model=base_model, lora_name=lora_name, cfg=cfg)
    if not plan.get("ok"):
        return plan
    if not plan.get("trainer_installed"):
        return {
            "ok": False,
            "error_code": "trainer_not_installed",
            "error": "未安裝本機 LoRA 訓練器（musubi-tuner），系統不會擅自下載或安裝。",
            "plan": plan,
        }
    return {
        "ok": True,
        "status": "ready_to_launch",
        "plan": plan,
        "ab_eval_prompts": [
            {"label": "base", "prompt": f"cinematic shot, {lora_name}"},
            {"label": "lora", "prompt": f"cinematic shot, {lora_name} <lora:{lora_name}_v1:1.0>"},
        ],
    }


def _register_video_lora_tools(cfg: dict[str, Any] | None = None, gpu_lease: Any = None) -> None:
    if not ToolRegistry.contains("local_video_create"):

        @ToolRegistry.register("local_video_create")
        class LocalVideoCreateTool(BaseTool):
            tool_id = "local_video_create"
            is_local = True
            supports_cancellation = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="local_video_create",
                    description="Generate a short local AI video using Wan 2.2 TI2V 5B via LocModel sd-cli.exe.",
                    parameters={
                        "type": "object",
                        "properties": {
                            "prompt": {"type": "string", "minLength": 1},
                            "preset": {"type": "string", "enum": list(VIDEO_PRESETS.keys())},
                            "model": {"type": "string"},
                            "init_image": {"type": "string"},
                        },
                        "required": ["prompt"],
                    },
                    category="media",
                    safety_level="reversible",
                    timeout_seconds=300.0,
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                ev = params.pop("_cancel_event", None)
                res = generate_local_video(
                    params["prompt"],
                    preset=str(params.get("preset") or "480p_fast"),
                    model=str(params.get("model") or "wan2.2-ti2v-5b"),
                    init_image=params.get("init_image"),
                    cfg=cfg,
                    gpu_lease=gpu_lease,
                    cancel_event=ev,
                )
                return ToolResult(
                    tool_name="local_video_create",
                    content=f"已生成影片：{res['video_path']}" if res.get("ok") else str(res.get("error", "影片生成失敗")),
                    success=bool(res.get("ok")),
                    metadata={"structured": res, "error_code": res.get("error_code", "")},
                )

    if not ToolRegistry.contains("lora_dataset_prepare"):

        @ToolRegistry.register("lora_dataset_prepare")
        class LoraDatasetPrepareTool(BaseTool):
            tool_id = "lora_dataset_prepare"
            is_local = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="lora_dataset_prepare",
                    description="Prepare and caption an offline LoRA dataset from an approved local folder.",
                    parameters={
                        "type": "object",
                        "properties": {
                            "source_dir": {"type": "string", "minLength": 1},
                            "trigger_word": {"type": "string"},
                        },
                        "required": ["source_dir"],
                    },
                    category="media",
                    safety_level="reversible",
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                res = prepare_lora_dataset(
                    params["source_dir"],
                    trigger_word=str(params.get("trigger_word") or "myjarvis_style"),
                    cfg=cfg,
                )
                return ToolResult(
                    tool_name="lora_dataset_prepare",
                    content=f"已整理 {res.get('item_count', 0)} 筆 LoRA 訓練樣本：{res.get('summary_path', '')}" if res.get("ok") else str(res.get("error")),
                    success=bool(res.get("ok")),
                    metadata={"structured": res, "error_code": res.get("error_code", "")},
                )

    if not ToolRegistry.contains("lora_train_plan"):

        @ToolRegistry.register("lora_train_plan")
        class LoraTrainPlanTool(BaseTool):
            tool_id = "lora_train_plan"
            is_local = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="lora_train_plan",
                    description="Build a read-only preflight plan for local LoRA training on RTX 3060 12GB.",
                    parameters={
                        "type": "object",
                        "properties": {
                            "dataset_dir": {"type": "string", "minLength": 1},
                            "base_model": {"type": "string"},
                            "lora_name": {"type": "string"},
                        },
                        "required": ["dataset_dir"],
                    },
                    category="media",
                    safety_level="read_only",
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                res = plan_lora_training(
                    params["dataset_dir"],
                    base_model=str(params.get("base_model") or "wan2.2-ti2v-5b"),
                    lora_name=str(params.get("lora_name") or "myjarvis_lora"),
                    cfg=cfg,
                )
                return ToolResult(
                    tool_name="lora_train_plan",
                    content=f"LoRA 訓練預檢完成（基底：{res.get('base_model', '')}，預估 VRAM：{res.get('estimated_vram_gb', 0)} GB）" if res.get("ok") else str(res.get("error")),
                    success=bool(res.get("ok")),
                    metadata={"structured": res, "error_code": res.get("error_code", "")},
                )

    if not ToolRegistry.contains("lora_train_run"):

        @ToolRegistry.register("lora_train_run")
        class LoraTrainRunTool(BaseTool):
            tool_id = "lora_train_run"
            is_local = True

            @property
            def spec(self) -> ToolSpec:
                return ToolSpec(
                    name="lora_train_run",
                    description="Approval-gated local LoRA training launcher.",
                    parameters={
                        "type": "object",
                        "properties": {
                            "dataset_dir": {"type": "string", "minLength": 1},
                            "base_model": {"type": "string"},
                            "lora_name": {"type": "string"},
                            "approved": {"type": "boolean"},
                        },
                        "required": ["dataset_dir"],
                    },
                    category="media",
                    safety_level="approval_gated",
                    requires_confirmation=True,
                    strict_schema=True,
                )

            def execute(self, **params: Any) -> ToolResult:
                res = run_lora_training(
                    params["dataset_dir"],
                    base_model=str(params.get("base_model") or "wan2.2-ti2v-5b"),
                    lora_name=str(params.get("lora_name") or "myjarvis_lora"),
                    approved=bool(params.get("approved", False)),
                    cfg=cfg,
                )
                return ToolResult(
                    tool_name="lora_train_run",
                    content=str(res.get("error") or "LoRA 訓練就緒"),
                    success=bool(res.get("ok")),
                    metadata={"structured": res, "error_code": res.get("error_code", "")},
                )


_register_video_lora_tools()

__all__ = [
    "VIDEO_PRESETS",
    "generate_local_video",
    "plan_lora_training",
    "prepare_lora_dataset",
    "run_lora_training",
]


def create_local_storyboard_chain(
    spec_dict: dict[str, Any],
    *,
    cfg: dict[str, Any] | None = None,
    managed_root: Path | None = None,
) -> dict[str, Any]:
    """Plan and optionally render a multi-shot local storyboard chain (borrowed from Open-Generative-AI)."""
    prompt = str(spec_dict.get("prompt") or "").strip()
    if not prompt:
        return {"ok": False, "error_code": "invalid_prompt", "error": "請提供 storyboard prompt"}
    shots = max(1, min(4, int(spec_dict.get("shots") or 2)))
    preset = str(spec_dict.get("preset") or "concept_art").strip()
    dry_run = bool(spec_dict.get("dry_run", False))

    root = Path(managed_root) if managed_root else (Path.home() / ".openjarvis" / "media_outputs" / "storyboards")
    sb_id = f"sb_{time.strftime('%Y%m%d_%H%M%S')}"
    out_dir = root / sb_id
    out_dir.mkdir(parents=True, exist_ok=True)

    shot_items: list[dict[str, Any]] = []
    first_img = ""
    for idx in range(1, shots + 1):
        shot_prompt = f"{prompt}, shot {idx}/{shots}"
        item: dict[str, Any] = {"shot": idx, "prompt": shot_prompt, "preset": preset, "status": "planned"}
        if not dry_run:
            try:
                from myjarvis.jarvis_desktop.local_media_skill import generate_local_image

                img_res = generate_local_image(
                    {"prompt": shot_prompt, "preset": preset, "output_dir": str(out_dir / f"shot_{idx}")},
                    cfg=cfg,
                )
                item["status"] = "rendered" if img_res.get("ok") else "failed"
                item["image_path"] = img_res.get("image_path", "")
                if img_res.get("ok") and not first_img:
                    first_img = str(img_res.get("image_path") or "")
            except Exception as exc:
                item["status"] = "failed"
                item["error"] = str(exc)
        shot_items.append(item)

    manifest = {
        "storyboard_id": sb_id,
        "prompt": prompt,
        "shots": shot_items,
        "dry_run": dry_run,
    }
    manifest_path = out_dir / "storyboard_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "ok": True,
        "storyboard_id": sb_id,
        "manifest_path": str(manifest_path),
        "image_path": first_img,
        "shots": shot_items,
        "dry_run": dry_run,
    }


if not ToolRegistry.contains("local_storyboard_chain"):

    @ToolRegistry.register("local_storyboard_chain")
    class LocalStoryboardChainTool(BaseTool):
        tool_id = "local_storyboard_chain"
        is_local = True

        @property
        def spec(self) -> ToolSpec:
            return ToolSpec(
                name="local_storyboard_chain",
                description="Create a multi-shot local storyboard chain (1-4 shots) and manifest offline.",
                parameters={
                    "type": "object",
                    "properties": {
                        "prompt": {"type": "string", "minLength": 1},
                        "shots": {"type": "integer", "minimum": 1, "maximum": 4},
                        "preset": {"type": "string"},
                        "dry_run": {"type": "boolean"},
                    },
                    "required": ["prompt"],
                },
                category="media",
                safety_level="reversible",
                timeout_seconds=240.0,
                strict_schema=True,
            )

        def execute(self, **params: Any) -> ToolResult:
            res = create_local_storyboard_chain(params)
            return ToolResult(
                tool_name="local_storyboard_chain",
                content=(
                    f"已建立 {len(res.get('shots', []))} 鏡分鏡故事板：{res.get('manifest_path')}"
                    if res.get("ok")
                    else str(res.get("error", "分鏡建立失敗"))
                ),
                success=bool(res.get("ok")),
                metadata={"structured": res},
            )
