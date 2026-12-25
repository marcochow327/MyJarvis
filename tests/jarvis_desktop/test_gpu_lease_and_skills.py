"""Tests for MED-01 GpuLeaseManager, TelemetryHub agent controls, and new local skills."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from myjarvis.jarvis_desktop.gpu_lease import GpuLeaseManager
from myjarvis.jarvis_desktop.skills_runtime import MyJarvisSkillRuntime
from myjarvis.jarvis_desktop.telemetry_hub import TelemetryHub


class _FakeTelemetry:
    def __init__(self, free_mib: int = 10000, used_mib: int = 2000, total_mib: int = 12288) -> None:
        self.free_mib = free_mib
        self.used_mib = used_mib
        self.total_mib = total_mib

    def query_gpu(self) -> dict:
        return {
            "gpu_name": "RTX 3060",
            "gpu": 10,
            "vram_used_mib": self.used_mib,
            "vram_total_mib": self.total_mib,
            "vram_free_mib": self.free_mib,
        }


class _FakeModels:
    def __init__(self) -> None:
        self.unloaded = False

    def unload_active_model(self) -> None:
        self.unloaded = True


class _FakeTts:
    def __init__(self) -> None:
        self.stopped = False

    def stop(self) -> None:
        self.stopped = True


class GpuLeaseAndSkillsTests(unittest.TestCase):
    def test_gpu_lease_exclusivity_unload_and_release(self) -> None:
        tel = _FakeTelemetry(free_mib=9000, used_mib=3288)
        models = _FakeModels()
        tts = _FakeTts()
        mgr = GpuLeaseManager(telemetry=tel, models=models, tts=tts)

        acq = mgr.acquire("sd-cli", min_free_vram_mib=4000)
        self.assertTrue(acq["ok"])
        self.assertTrue(models.unloaded)
        self.assertTrue(tts.stopped)

        busy = mgr.acquire("wan2.2")
        self.assertFalse(busy["ok"])
        self.assertEqual(busy["error_code"], "gpu_busy")

        rel = mgr.release(acq["lease_id"])
        self.assertTrue(rel["ok"])
        self.assertFalse(mgr.status()["busy"])

        tel.free_mib = 1000
        low = mgr.acquire("wan2.2", min_free_vram_mib=6000)
        self.assertFalse(low["ok"])
        self.assertEqual(low["error_code"], "insufficient_vram")

    def test_telemetry_hub_agent_progress_and_reset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            status_file = Path(tmp) / "agent-status.json"
            status_file.write_text(
                json.dumps(
                    {
                        "agents": [
                            {"id": "copilot", "name": "Copilot", "status": "idle", "task": "Test", "progress": 10}
                        ]
                    }
                ),
                encoding="utf-8",
            )
            hub = TelemetryHub(cfg={"app": {"agent_status_file": str(status_file)}})
            d1 = hub.adjust_agent_progress("copilot", 90)
            ag = next(a for a in d1["agents"] if a["id"] == "copilot")
            self.assertEqual(ag["progress"], 100)
            self.assertEqual(ag["status"], "done")

            d2 = hub.reset_agent("copilot")
            ag2 = next(a for a in d2["agents"] if a["id"] == "copilot")
            self.assertEqual(ag2["progress"], 0)
            self.assertEqual(ag2["status"], "idle")

    def test_new_consolidated_skills_run_offline(self) -> None:
        tel = _FakeTelemetry()
        mgr = GpuLeaseManager(telemetry=tel)
        rt = MyJarvisSkillRuntime(telemetry=tel, gpu_lease=mgr)

        r_bench = rt.run_skill("local-benchmark-summary", {}, local_only=True)
        self.assertTrue(r_bench["ok"])
        self.assertIn("OFF-01", r_bench["content"])

        r_gpu = rt.run_skill("local-gpu-status", {}, local_only=True)
        self.assertTrue(r_gpu["ok"])
        self.assertIn("RTX 3060", r_gpu["content"])


if __name__ == "__main__":
    unittest.main()
