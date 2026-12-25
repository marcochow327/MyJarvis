"""Brag launch-video environment check and storyboard/composition generator extracted from MapBible."""

from __future__ import annotations

import json
import re
import shutil
import uuid
from pathlib import Path
from typing import Any

from myjarvis.core.registry import ToolRegistry
from myjarvis.core.types import ToolResult
from myjarvis.jarvis_desktop.config import PROJECT_ROOT, assert_not_forbidden_drive, load_config, resolve_path
from myjarvis.jarvis_desktop.video_cutting_skill import find_ffmpeg_binary
from myjarvis.tools._stubs import BaseTool, ToolSpec

_GLOBAL_SKILLS_DIR = Path.home() / ".gemini" / "config" / "skills"
_DEFAULT_BRAG_OUT = Path.home() / ".openjarvis" / "brag_outputs"
_FORMAT_RES = {
    "landscape": (1920, 1080),
    "vertical": (1080, 1920),
    "square": (1080, 1080),
}


def check_brag_environment() -> dict[str, Any]:
    brag_dir = _GLOBAL_SKILLS_DIR / "brag"
    hf_dir = _GLOBAL_SKILLS_DIR / "hyperframes"
    music_tracks = [str(p) for p in sorted(brag_dir.rglob("*.mp3"))] if brag_dir.exists() else []
    chrome_candidates = [
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    ]
    chrome_path = next((str(p) for p in chrome_candidates if p.exists()), "")

    ffmpeg = find_ffmpeg_binary("ffmpeg") or ""
    ffprobe = find_ffmpeg_binary("ffprobe") or ""
    node = shutil.which("node") or ""
    npx = shutil.which("npx") or ""

    ready = bool(ffmpeg and ffprobe and node and brag_dir.exists())
    return {
        "ok": True,
        "ready": ready,
        "node": node,
        "npx": npx,
        "ffmpeg": ffmpeg,
        "ffprobe": ffprobe,
        "chrome": chrome_path,
        "brag_skill_installed": brag_dir.exists(),
        "hyperframes_skill_installed": hf_dir.exists(),
        "music_tracks": music_tracks,
    }


def create_brag_launch_plan(
    project_dir: str = "",
    *,
    title: str = "",
    tone: str = "polished",
    fmt: str = "landscape",
    duration_sec: int = 20,
    no_music: bool = False,
    no_sfx: bool = False,
    output_dir: str | None = None,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cfg = cfg or load_config()
    proj = resolve_path(project_dir) if project_dir.strip() else PROJECT_ROOT
    if not proj.exists():
        return {"ok": False, "error_code": "project_not_found", "error": f"找不到專案目錄：{proj}"}

    fmt_key = fmt if fmt in _FORMAT_RES else "landscape"
    w, h = _FORMAT_RES[fmt_key]
    dur = max(10, min(60, int(duration_sec)))
    proj_title = title.strip() or proj.name
    slug = re.sub(r"[^a-z0-9_-]+", "-", proj_title.lower()).strip("-") or "project"

    if output_dir:
        if ".." in Path(output_dir).parts:
            raise ValueError("拒絕路徑穿越：output_dir 不可包含 '..'")
        out_dir = resolve_path(output_dir)
    else:
        out_dir = _DEFAULT_BRAG_OUT / f"{slug}_{uuid.uuid4().hex[:8]}"
    assert_not_forbidden_drive(out_dir, cfg)
    out_dir.mkdir(parents=True, exist_ok=True)
    comp_dir = out_dir / "composition"
    comp_dir.mkdir(parents=True, exist_ok=True)

    env = check_brag_environment()
    readme_preview = ""
    readme_file = proj / "README.md"
    if readme_file.exists():
        readme_preview = readme_file.read_text(encoding="utf-8", errors="replace")[:600].strip()

    plan_md = out_dir / "brag-plan.md"
    plan_md.write_text(
        f"# {proj_title} — Brag Launch Plan\n\n"
        f"- **Tone**: `{tone}`\n"
        f"- **Format**: `{fmt_key}` ({w}x{h} @ 30fps)\n"
        f"- **Duration**: `{dur}s`\n\n"
        f"## Storyboard\n"
        f"1. **0.0s – 3.5s (Hook)**: High-contrast problem statement & reveal of `{proj_title}`.\n"
        f"2. **3.5s – {dur - 4.0:.1f}s (Core Demo)**: Interactive UI / 3D / local-first workflow highlights.\n"
        f"3. **{dur - 4.0:.1f}s – {dur:.1f}s (Outro)**: Title lockup + local-first badge.\n",
        encoding="utf-8",
    )

    brief_md = out_dir / "composition-brief.md"
    brief_md.write_text(
        f"# Composition Brief — {proj_title}\n\n"
        f"- Resolution: `{w}x{h}`, 30fps, `{dur}s`\n"
        f"- Music: `{'disabled' if no_music else 'enabled'}` ({len(env['music_tracks'])} local tracks)\n"
        f"- SFX: `{'disabled' if no_sfx else 'enabled'}`\n"
        f"- Source README excerpt:\n\n```markdown\n{readme_preview}\n```\n",
        encoding="utf-8",
    )

    share_txt = out_dir / "share-copy.txt"
    share_txt.write_text(
        f"Introducing {proj_title} — local-first, fast, and built to run on your own machine.\n",
        encoding="utf-8",
    )

    index_html = comp_dir / "index.html"
    index_html.write_text(
        f"<!doctype html>\n<html lang=\"en\">\n<head><meta charset=\"utf-8\" />"
        f"<title>{proj_title} Launch</title>"
        f"<style>body{{margin:0;width:{w}px;height:{h}px;background:#020617;color:#67e8f9;display:flex;align-items:center;justify-content:center;font-family:sans-serif;}}</style>"
        f"</head>\n<body><h1>{proj_title}</h1></body>\n</html>\n",
        encoding="utf-8",
    )

    return {
        "ok": True,
        "output_dir": str(out_dir),
        "plan_path": str(plan_md),
        "brief_path": str(brief_md),
        "share_copy_path": str(share_txt),
        "composition_html": str(index_html),
        "music_tracks": env["music_tracks"],
    }


if not ToolRegistry.contains("brag_env_check"):

    @ToolRegistry.register("brag_env_check")
    class BragEnvCheckTool(BaseTool):
        tool_id = "brag_env_check"
        is_local = True

        @property
        def spec(self) -> ToolSpec:
            return ToolSpec(
                name="brag_env_check",
                description="Check local Brag / Hyperframes launch-video environment (Node, FFmpeg, Chrome, music tracks).",
                parameters={"type": "object", "properties": {}},
                category="video",
                safety_level="read_only",
                strict_schema=True,
            )

        def execute(self, **params: Any) -> ToolResult:
            res = check_brag_environment()
            msg = f"Brag 環境{'就緒' if res['ready'] else '未完整'}｜FFmpeg: {bool(res['ffmpeg'])}｜音樂: {len(res['music_tracks'])} 首"
            return ToolResult(tool_name="brag_env_check", content=msg, success=True, metadata={"structured": res})


if not ToolRegistry.contains("brag_launch_plan"):

    @ToolRegistry.register("brag_launch_plan")
    class BragLaunchPlanTool(BaseTool):
        tool_id = "brag_launch_plan"
        is_local = True

        @property
        def spec(self) -> ToolSpec:
            return ToolSpec(
                name="brag_launch_plan",
                description="Generate a Brag launch-video storyboard, Hyperframes brief, share copy, and starter HTML.",
                parameters={
                    "type": "object",
                    "properties": {
                        "project_dir": {"type": "string"},
                        "title": {"type": "string"},
                        "tone": {"type": "string"},
                        "format": {"type": "string", "enum": ["landscape", "vertical", "square"]},
                        "duration_sec": {"type": "integer", "minimum": 10, "maximum": 60},
                    },
                },
                category="video",
                safety_level="reversible",
                strict_schema=True,
            )

        def execute(self, **params: Any) -> ToolResult:
            res = create_brag_launch_plan(
                project_dir=str(params.get("project_dir") or ""),
                title=str(params.get("title") or ""),
                tone=str(params.get("tone") or "polished"),
                fmt=str(params.get("format") or "landscape"),
                duration_sec=int(params.get("duration_sec") or 20),
            )
            if not res.get("ok"):
                return ToolResult(tool_name="brag_launch_plan", content=res.get("error", "建立失敗"), success=False, metadata={"error_code": res.get("error_code"), "structured": res})
            return ToolResult(tool_name="brag_launch_plan", content=f"已建立 Brag 發佈短片企劃：{res['output_dir']}", success=True, metadata={"structured": res})


__all__ = ["check_brag_environment", "create_brag_launch_plan"]
