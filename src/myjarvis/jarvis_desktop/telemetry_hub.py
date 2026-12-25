"""MyJarvis 系統資源監控（CPU/RAM/GPU/VRAM/SSD/網路）與 Agent 狀態中心。"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

import psutil

from myjarvis.jarvis_desktop.config import load_config, resolve_path

logger = logging.getLogger(__name__)


class TelemetryHub:
    def __init__(self, cfg: dict[str, Any] | None = None) -> None:
        self._cfg = cfg or load_config()
        self._prev_net = psutil.net_io_counters()
        self._prev_net_ts = time.monotonic()
        self._prev_disk = psutil.disk_io_counters()
        self._prev_disk_ts = time.monotonic()
        self._nvml = None
        self._gpu_handle = None
        self._gpu_fallback: dict[str, Any] | None = None
        self._gpu_fallback_at = float("-inf")
        self._agent_lock = threading.Lock()
        self._disks_cache: dict[str, Any] = {}
        self._disks_cache_at = float("-inf")
        try:
            import pynvml
        except ImportError as exc:
            logger.debug("NVML unavailable; using nvidia-smi fallback: %s", exc)
        else:
            try:
                pynvml.nvmlInit()
            except pynvml.NVMLError as exc:
                logger.debug("NVML unavailable; using nvidia-smi fallback: %s", exc)
            else:
                try:
                    self._gpu_handle = pynvml.nvmlDeviceGetHandleByIndex(0)
                except pynvml.NVMLError as exc:
                    pynvml.nvmlShutdown()
                    logger.debug("No NVML GPU found: %s", exc)
                else:
                    self._nvml = pynvml
        psutil.cpu_percent(interval=None)

    def _agent_status_path(self) -> Path:
        raw = self._cfg.get("app", {}).get("agent_status_file", "~/.openjarvis/agent-status.json")
        return resolve_path(raw)

    def read_agents(self) -> dict[str, Any]:
        path = self._agent_status_path()
        default = {
            "agents": [
                {"id": "jarvis", "name": "Jarvis", "status": "working", "task": "本機廣東話助理待機中", "progress": 100, "updatedAt": ""},
                {"id": "copilot", "name": "Copilot", "status": "idle", "task": "等待指派任務...", "progress": 0, "updatedAt": ""},
                {"id": "antigravity", "name": "Antigravity", "status": "idle", "task": "等待指派任務...", "progress": 0, "updatedAt": ""},
                {"id": "gemini", "name": "Gemini", "status": "idle", "task": "等待指派任務...", "progress": 0, "updatedAt": ""},
                {"id": "muse", "name": "Muse", "status": "idle", "task": "等待指派任務...", "progress": 0, "updatedAt": ""},
            ]
        }
        if not path.is_file():
            return default
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or not isinstance(data.get("agents"), list):
                return default
            for ag in data["agents"]:
                if not isinstance(ag.get("tasks"), list):
                    ag["tasks"] = [
                        {
                            "id": "default",
                            "task": ag.get("task", "等待指派任務..."),
                            "status": ag.get("status", "idle"),
                            "progress": ag.get("progress", 0),
                            "updatedAt": ag.get("updatedAt", ""),
                        }
                    ]
            return data
        except (OSError, ValueError):
            return default

    def update_agent(self, agent_id: str, status: str | None = None, task: str | None = None, progress: int | None = None) -> dict[str, Any]:
        with self._agent_lock:
            data = self.read_agents()
            now_str = time.strftime("%H:%M:%S")
            found = False
            for ag in data["agents"]:
                if ag.get("id") == agent_id:
                    if status is not None:
                        ag["status"] = status
                    if task is not None:
                        ag["task"] = task
                    if progress is not None:
                        ag["progress"] = max(0, min(100, int(progress)))
                    ag["updatedAt"] = now_str
                    if ag.get("tasks"):
                        t0 = ag["tasks"][0]
                        if status is not None:
                            t0["status"] = status
                        if task is not None:
                            t0["task"] = task
                        if progress is not None:
                            t0["progress"] = ag["progress"]
                        t0["updatedAt"] = now_str
                    found = True
                    break
            if not found:
                data["agents"].append(
                    {
                        "id": agent_id,
                        "name": agent_id.capitalize(),
                        "status": status or "idle",
                        "task": task or "等待指派任務...",
                        "progress": max(0, min(100, int(progress or 0))),
                        "updatedAt": now_str,
                    }
                )
            path = self._agent_status_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, path)
            return data

    def reset_agent(self, agent_id: str) -> dict[str, Any]:
        return self.update_agent(agent_id, status="idle", task="等待指派任務...", progress=0)

    def adjust_agent_progress(self, agent_id: str, delta: int) -> dict[str, Any]:
        data = self.read_agents()
        current_progress = 0
        current_status = "idle"
        for ag in data.get("agents", []):
            if ag.get("id") == agent_id:
                current_progress = int(ag.get("progress", 0))
                current_status = str(ag.get("status", "idle"))
                break
        new_progress = max(0, min(100, current_progress + int(delta)))
        new_status = current_status
        if new_progress >= 100:
            new_status = "done"
        elif new_progress > 0 and current_status == "idle":
            new_status = "working"
        return self.update_agent(agent_id, status=new_status, progress=new_progress)

    def close(self) -> None:
        if self._nvml is not None:
            try:
                self._nvml.nvmlShutdown()
            except Exception:
                pass
            self._nvml = None
            self._gpu_handle = None

    def query_gpu(self) -> dict[str, Any]:
        if self._nvml is not None and self._gpu_handle is not None:
            nvml = self._nvml
            try:
                name = nvml.nvmlDeviceGetName(self._gpu_handle)
                if isinstance(name, bytes):
                    name = name.decode("utf-8", errors="replace")
                util = nvml.nvmlDeviceGetUtilizationRates(self._gpu_handle).gpu
                temp = nvml.nvmlDeviceGetTemperature(
                    self._gpu_handle, nvml.NVML_TEMPERATURE_GPU
                )
                memory = nvml.nvmlDeviceGetMemoryInfo(self._gpu_handle)
                used = memory.used // (1024 * 1024)
                total = memory.total // (1024 * 1024)
                free = memory.free // (1024 * 1024)
                return {
                    "gpu_name": name,
                    "gpu": util,
                    "gpu_temp": temp,
                    "vram_used_mib": used,
                    "vram_total_mib": total,
                    "vram_free_mib": free,
                    "gpuText": f"{temp}°C · VRAM {used}/{total} MiB",
                }
            except nvml.NVMLError as exc:
                logger.warning("NVML GPU metrics unavailable: %s", exc)

        now = time.monotonic()
        if self._gpu_fallback is not None and now - self._gpu_fallback_at < 2:
            return self._gpu_fallback
        self._gpu_fallback_at = now
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            out = subprocess.check_output(
                [
                    "nvidia-smi",
                    "--query-gpu=name,utilization.gpu,temperature.gpu,memory.used,memory.total,memory.free",
                    "--format=csv,noheader,nounits",
                ],
                text=True,
                timeout=2.5,
                creationflags=flags,
            ).strip()
            if out:
                parts = [p.strip() for p in out.splitlines()[0].split(",")]
                if len(parts) >= 6:
                    self._gpu_fallback = {
                        "gpu_name": parts[0],
                        "gpu": int(float(parts[1])),
                        "gpu_temp": int(float(parts[2])),
                        "vram_used_mib": int(float(parts[3])),
                        "vram_total_mib": int(float(parts[4])),
                        "vram_free_mib": int(float(parts[5])),
                        "gpuText": f"{parts[2]}°C · VRAM {parts[3]}/{parts[4]} MiB",
                    }
                    return self._gpu_fallback
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            logger.debug("nvidia-smi GPU metrics unavailable: %s", exc)
        self._gpu_fallback = {
            "gpu_name": "未偵測",
            "gpu": 0,
            "gpu_temp": None,
            "vram_used_mib": 0,
            "vram_total_mib": 0,
            "vram_free_mib": 0,
            "gpuText": "無法取得 GPU 資訊",
        }
        return self._gpu_fallback

    def collect_metrics(self) -> dict[str, Any]:
        cpu = round(psutil.cpu_percent(interval=None))
        vm = psutil.virtual_memory()
        ram_pct = round(vm.percent)
        ram_used_gb = vm.used / (1024**3)
        ram_total_gb = vm.total / (1024**3)

        now = time.monotonic()
        net = psutil.net_io_counters()
        dt_net = max(0.2, now - self._prev_net_ts)
        net_send = round(max(0.0, (net.bytes_sent - self._prev_net.bytes_sent) / dt_net))
        net_recv = round(max(0.0, (net.bytes_recv - self._prev_net.bytes_recv) / dt_net))
        self._prev_net = net
        self._prev_net_ts = now

        disk_io = psutil.disk_io_counters()
        dt_disk = max(0.2, now - self._prev_disk_ts)
        disk_mb_s = 0.0
        if disk_io and self._prev_disk:
            delta_bytes = (disk_io.read_bytes - self._prev_disk.read_bytes) + (
                disk_io.write_bytes - self._prev_disk.write_bytes
            )
            disk_mb_s = round(max(0.0, delta_bytes / dt_disk / (1024 * 1024)), 1)
        self._prev_disk = disk_io
        self._prev_disk_ts = now

        if now - self._disks_cache_at >= 5.0:
            disks: dict[str, Any] = {}
            for drive in ("C:\\", "E:\\"):
                try:
                    du = psutil.disk_usage(drive)
                    disks[drive[0]] = {
                        "free_gb": round(du.free / (1024**3), 1),
                        "total_gb": round(du.total / (1024**3), 1),
                        "percent": round(du.percent),
                    }
                except OSError:
                    pass
            self._disks_cache = disks
            self._disks_cache_at = now
        disks = self._disks_cache

        gpu_info = self.query_gpu()
        return {
            "cpu": cpu,
            "ram": ram_pct,
            "ramText": f"{ram_used_gb:.1f} / {ram_total_gb:.0f} GB",
            "diskActive": min(100, round(disk_mb_s * 2)),
            "diskActiveText": f"I/O {disk_mb_s} MB/s · E: 剩餘 {disks.get('E', {}).get('free_gb', '?')} GB",
            "disks": disks,
            "networkSend": net_send,
            "networkReceive": net_recv,
            "networkText": f"↑ {net_send // 1024} KB/s · ↓ {net_recv // 1024} KB/s",
            **gpu_info,
        }
