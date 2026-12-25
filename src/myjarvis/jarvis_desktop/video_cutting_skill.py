"""Offline FFmpeg video cutting, probing, concatenation, and frame extraction skills."""

from __future__ import annotations

import json
import shutil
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

_DEFAULT_VIDEO_OUT = Path.home() / ".openjarvis" / "video_outputs"
_WINGET_PKG_ROOT = Path.home() / "AppData" / "Local" / "Microsoft" / "WinGet" / "Packages"


def find_ffmpeg_binary(name: str = "ffmpeg") -> str | None:
    exe = f"{name}.exe" if not name.endswith(".exe") else name
    found = shutil.which(name) or shutil.which(exe)
    if found:
        return found
    if _WINGET_PKG_ROOT.exists():
        matches = sorted(_WINGET_PKG_ROOT.glob(f"Gyan.FFmpeg*/**/bin/{exe}"))
        if matches:
            return str(matches[-1])
    return None


def _resolve_video_output_dir(
    output_dir: str | None,
    prefix: str,
    cfg: dict[str, Any] | None = None,
) -> Path:
    cfg = cfg or load_config()
    if output_dir:
        if ".." in Path(output_dir).parts:
            raise ValueError("拒絕路徑穿越：output_dir 不可包含 '..'")
        target = resolve_path(output_dir)
    else:
        target = _DEFAULT_VIDEO_OUT / f"{prefix}_{uuid.uuid4().hex[:8]}"
    assert_not_forbidden_drive(target, cfg)
    target.mkdir(parents=True, exist_ok=True)
    return target


def _run_subprocess(
    cmd: list[str],
    *,
    timeout_seconds: int = 180,
    cancel_event: threading.Event | None = None,
) -> tuple[int, str, str]:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        creationflags=flags,
    )
    deadline = time.monotonic() + max(5, int(timeout_seconds))
    while True:
        if cancel_event is not None and cancel_event.is_set():
            proc.terminate()
            return -1, "", "cancelled"
        if time.monotonic() > deadline:
            proc.terminate()
            return -2, "", f"timeout (>{timeout_seconds}s)"
        try:
            out, err = proc.communicate(timeout=0.2)
            return int(proc.returncode or 0), out or "", err or ""
        except subprocess.TimeoutExpired:
            continue


def probe_video(path: str | Path) -> dict[str, Any]:
    p = Path(path).expanduser()
    if not p.exists() or not p.is_file():
        return {"ok": False, "error_code": "file_not_found", "error": f"找不到影片：{p}"}
    ffprobe = find_ffmpeg_binary("ffprobe")
    if not ffprobe:
        return {"ok": False, "error_code": "ffprobe_missing", "error": "找不到 ffprobe.exe"}

    rc, out, err = _run_subprocess(
        [
            ffprobe,
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(p),
        ],
        timeout_seconds=20,
    )
    if rc != 0:
        return {"ok": False, "error_code": "ffprobe_failed", "error": err or "ffprobe 執行失敗"}

    data = json.loads(out or "{}")
    fmt = data.get("format", {})
    streams = data.get("streams", [])
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), {})
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    fps = 0.0
    r_fps = str(v_stream.get("r_frame_rate") or "0/1")
    if "/" in r_fps:
        num, den = r_fps.split("/", 1)
        if float(den or 1) > 0:
            fps = round(float(num or 0) / float(den or 1), 2)

    return {
        "ok": True,
        "path": str(p),
        "duration_sec": round(float(fmt.get("duration") or 0.0), 3),
        "width": int(v_stream.get("width") or 0),
        "height": int(v_stream.get("height") or 0),
        "fps": fps,
        "video_codec": str(v_stream.get("codec_name") or ""),
        "audio_codec": str(a_stream.get("codec_name") or "") if a_stream else "",
        "has_audio": a_stream is not None,
        "size_mb": round(p.stat().st_size / (1024 * 1024), 4),
    }


def trim_video(
    input_path: str | Path,
    start_sec: float,
    end_sec: float | None = None,
    duration_sec: float | None = None,
    *,
    reencode: bool = False,
    output_name: str = "trimmed",
    output_dir: str | None = None,
    cfg: dict[str, Any] | None = None,
    timeout_seconds: int = 180,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    src = Path(input_path).expanduser()
    if not src.exists() or not src.is_file():
        return {"ok": False, "error_code": "file_not_found", "error": f"找不到輸入影片：{src}"}
    if float(start_sec) < 0:
        return {"ok": False, "error_code": "invalid_range", "error": "start_sec 不可小於 0"}
    if end_sec is not None and float(end_sec) <= float(start_sec):
        return {"ok": False, "error_code": "invalid_range", "error": "end_sec 必須大於 start_sec"}
    if duration_sec is not None and float(duration_sec) <= 0:
        return {"ok": False, "error_code": "invalid_range", "error": "duration_sec 必須大於 0"}
    if end_sec is None and duration_sec is None:
        return {"ok": False, "error_code": "invalid_range", "error": "必須提供 end_sec 或 duration_sec"}

    ffmpeg = find_ffmpeg_binary("ffmpeg")
    if not ffmpeg:
        return {"ok": False, "error_code": "ffmpeg_missing", "error": "找不到 ffmpeg.exe"}

    out_dir = _resolve_video_output_dir(output_dir, "trim", cfg)
    out_mp4 = out_dir / f"{output_name}.mp4"
    if out_mp4.exists():
        return {"ok": False, "error_code": "overwrite_rejected", "error": f"拒絕覆寫既有檔案：{out_mp4}"}

    dur = float(duration_sec) if duration_sec is not None else (float(end_sec) - float(start_sec))
    cmd = [ffmpeg, "-y", "-ss", str(float(start_sec)), "-i", str(src), "-t", str(dur)]
    if reencode:
        cmd.extend(["-c:v", "libx264", "-preset", "fast", "-c:a", "aac"])
    else:
        cmd.extend(["-c", "copy"])
    cmd.append(str(out_mp4))

    rc, _out, err = _run_subprocess(cmd, timeout_seconds=timeout_seconds, cancel_event=cancel_event)
    if rc == -1:
        return {"ok": False, "error_code": "cancelled", "error": "影片剪輯已取消"}
    if rc == -2:
        return {"ok": False, "error_code": "timeout", "error": f"ffmpeg 逾時：{err}"}
    if rc != 0 or not out_mp4.exists():
        return {"ok": False, "error_code": "ffmpeg_failed", "error": err[-500:] or "影片剪輯失敗"}

    info = probe_video(out_mp4)
    return {"ok": True, "output_path": str(out_mp4), "probe": info}


def concat_videos(
    clip_paths: list[str],
    *,
    reencode: bool = False,
    output_name: str = "merged",
    output_dir: str | None = None,
    cfg: dict[str, Any] | None = None,
    timeout_seconds: int = 240,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    if not isinstance(clip_paths, list) or len(clip_paths) < 2:
        return {"ok": False, "error_code": "invalid_input", "error": "至少需要 2 個影片片段才能合併"}
    resolved = [Path(c).expanduser() for c in clip_paths]
    for p in resolved:
        if not p.exists() or not p.is_file():
            return {"ok": False, "error_code": "file_not_found", "error": f"找不到片段：{p}"}

    ffmpeg = find_ffmpeg_binary("ffmpeg")
    if not ffmpeg:
        return {"ok": False, "error_code": "ffmpeg_missing", "error": "找不到 ffmpeg.exe"}

    out_dir = _resolve_video_output_dir(output_dir, "concat", cfg)
    out_mp4 = out_dir / f"{output_name}.mp4"
    if out_mp4.exists():
        return {"ok": False, "error_code": "overwrite_rejected", "error": f"拒絕覆寫既有檔案：{out_mp4}"}

    list_file = out_dir / f"concat_{uuid.uuid4().hex[:6]}.txt"
    lines = [f"file '{str(p.resolve()).replace(chr(39), chr(39) + chr(92) + chr(39) + chr(39))}'" for p in resolved]
    list_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    cmd = [ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(list_file)]
    if reencode:
        cmd.extend(["-c:v", "libx264", "-preset", "fast", "-c:a", "aac"])
    else:
        cmd.extend(["-c", "copy"])
    cmd.append(str(out_mp4))

    rc, _out, err = _run_subprocess(cmd, timeout_seconds=timeout_seconds, cancel_event=cancel_event)
    if rc == -1:
        return {"ok": False, "error_code": "cancelled", "error": "影片合併已取消"}
    if rc == -2:
        return {"ok": False, "error_code": "timeout", "error": f"ffmpeg 逾時：{err}"}
    if rc != 0 or not out_mp4.exists():
        return {"ok": False, "error_code": "ffmpeg_failed", "error": err[-500:] or "影片合併失敗"}

    info = probe_video(out_mp4)
    return {"ok": True, "output_path": str(out_mp4), "clip_count": len(resolved), "probe": info}


def extract_video_frames(
    input_path: str | Path,
    *,
    fps: float = 1.0,
    max_frames: int = 24,
    output_dir: str | None = None,
    cfg: dict[str, Any] | None = None,
    timeout_seconds: int = 120,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    src = Path(input_path).expanduser()
    if not src.exists() or not src.is_file():
        return {"ok": False, "error_code": "file_not_found", "error": f"找不到輸入影片：{src}"}
    ffmpeg = find_ffmpeg_binary("ffmpeg")
    if not ffmpeg:
        return {"ok": False, "error_code": "ffmpeg_missing", "error": "找不到 ffmpeg.exe"}

    bounded_max = max(1, min(60, int(max_frames)))
    bounded_fps = max(0.1, min(30.0, float(fps)))
    out_dir = _resolve_video_output_dir(output_dir, "frames", cfg)
    pattern = str(out_dir / "frame_%04d.png")

    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(src),
        "-vf",
        f"fps={bounded_fps}",
        "-frames:v",
        str(bounded_max),
        pattern,
    ]
    rc, _out, err = _run_subprocess(cmd, timeout_seconds=timeout_seconds, cancel_event=cancel_event)
    if rc == -1:
        return {"ok": False, "error_code": "cancelled", "error": "擷取影格已取消"}
    if rc == -2:
        return {"ok": False, "error_code": "timeout", "error": f"ffmpeg 逾時：{err}"}
    if rc != 0:
        return {"ok": False, "error_code": "ffmpeg_failed", "error": err[-500:] or "擷取影格失敗"}

    frames = [str(p) for p in sorted(out_dir.glob("frame_*.png"))]
    return {"ok": True, "output_dir": str(out_dir), "frame_count": len(frames), "frames": frames}


if not ToolRegistry.contains("video_probe"):

    @ToolRegistry.register("video_probe")
    class VideoProbeTool(BaseTool):
        tool_id = "video_probe"
        is_local = True

        @property
        def spec(self) -> ToolSpec:
            return ToolSpec(
                name="video_probe",
                description="Inspect a local video file's duration, resolution, FPS, codecs, and size (read-only).",
                parameters={
                    "type": "object",
                    "properties": {"path": {"type": "string", "minLength": 1}},
                    "required": ["path"],
                },
                category="video",
                safety_level="read_only",
                strict_schema=True,
            )

        def execute(self, **params: Any) -> ToolResult:
            res = probe_video(params["path"])
            if not res.get("ok"):
                return ToolResult(tool_name="video_probe", content=res.get("error", "讀取失敗"), success=False, metadata={"error_code": res.get("error_code"), "structured": res})
            msg = f"影片：{res['width']}x{res['height']} · {res['duration_sec']}s · {res['fps']}fps · {res['video_codec']}"
            return ToolResult(tool_name="video_probe", content=msg, success=True, metadata={"structured": res})


if not ToolRegistry.contains("video_trim"):

    @ToolRegistry.register("video_trim")
    class VideoTrimTool(BaseTool):
        tool_id = "video_trim"
        is_local = True

        @property
        def spec(self) -> ToolSpec:
            return ToolSpec(
                name="video_trim",
                description="Trim a local video segment using FFmpeg (reversible, writes to managed output dir).",
                parameters={
                    "type": "object",
                    "properties": {
                        "input_path": {"type": "string", "minLength": 1},
                        "start_sec": {"type": "number", "minimum": 0},
                        "end_sec": {"type": "number"},
                        "duration_sec": {"type": "number"},
                        "reencode": {"type": "boolean"},
                    },
                    "required": ["input_path", "start_sec"],
                },
                category="video",
                safety_level="reversible",
                strict_schema=True,
            )

        def execute(self, **params: Any) -> ToolResult:
            res = trim_video(
                params["input_path"],
                float(params["start_sec"]),
                end_sec=params.get("end_sec"),
                duration_sec=params.get("duration_sec"),
                reencode=bool(params.get("reencode", False)),
            )
            if not res.get("ok"):
                return ToolResult(tool_name="video_trim", content=res.get("error", "剪輯失敗"), success=False, metadata={"error_code": res.get("error_code"), "structured": res})
            return ToolResult(tool_name="video_trim", content=f"已剪輯影片：{res['output_path']}", success=True, metadata={"structured": res})


if not ToolRegistry.contains("video_concat"):

    @ToolRegistry.register("video_concat")
    class VideoConcatTool(BaseTool):
        tool_id = "video_concat"
        is_local = True

        @property
        def spec(self) -> ToolSpec:
            return ToolSpec(
                name="video_concat",
                description="Concatenate multiple local video clips into one MP4 using FFmpeg (reversible).",
                parameters={
                    "type": "object",
                    "properties": {
                        "clip_paths": {"type": "array", "items": {"type": "string"}},
                        "reencode": {"type": "boolean"},
                    },
                    "required": ["clip_paths"],
                },
                category="video",
                safety_level="reversible",
                strict_schema=True,
            )

        def execute(self, **params: Any) -> ToolResult:
            res = concat_videos(list(params["clip_paths"]), reencode=bool(params.get("reencode", False)))
            if not res.get("ok"):
                return ToolResult(tool_name="video_concat", content=res.get("error", "合併失敗"), success=False, metadata={"error_code": res.get("error_code"), "structured": res})
            return ToolResult(tool_name="video_concat", content=f"已合併 {res['clip_count']} 段影片：{res['output_path']}", success=True, metadata={"structured": res})


if not ToolRegistry.contains("video_extract_frames"):

    @ToolRegistry.register("video_extract_frames")
    class VideoExtractFramesTool(BaseTool):
        tool_id = "video_extract_frames"
        is_local = True

        @property
        def spec(self) -> ToolSpec:
            return ToolSpec(
                name="video_extract_frames",
                description="Extract bounded PNG keyframes from a local video using FFmpeg (reversible).",
                parameters={
                    "type": "object",
                    "properties": {
                        "input_path": {"type": "string", "minLength": 1},
                        "fps": {"type": "number"},
                        "max_frames": {"type": "integer", "minimum": 1, "maximum": 60},
                    },
                    "required": ["input_path"],
                },
                category="video",
                safety_level="reversible",
                strict_schema=True,
            )

        def execute(self, **params: Any) -> ToolResult:
            res = extract_video_frames(
                params["input_path"],
                fps=float(params.get("fps") or 1.0),
                max_frames=int(params.get("max_frames") or 24),
            )
            if not res.get("ok"):
                return ToolResult(tool_name="video_extract_frames", content=res.get("error", "擷取失敗"), success=False, metadata={"error_code": res.get("error_code"), "structured": res})
            return ToolResult(tool_name="video_extract_frames", content=f"已擷取 {res['frame_count']} 張影格至 {res['output_dir']}", success=True, metadata={"structured": res})


__all__ = [
    "concat_videos",
    "extract_video_frames",
    "find_ffmpeg_binary",
    "probe_video",
    "trim_video",
]
