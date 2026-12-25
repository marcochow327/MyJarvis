from __future__ import annotations

import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from myjarvis.jarvis_desktop.blender_skill import (
    BlenderSceneSpec,
    PNG_SIGNATURE,
    resolve_safe_output_dir,
    run_blender_scene,
)
from myjarvis.jarvis_desktop.constraints import detect_blender


class BlenderSkillTests(unittest.TestCase):
    def test_schema_validation_rejects_invalid_and_extra_fields(self) -> None:
        spec = BlenderSceneSpec.model_validate(
            {
                "template": "product_turntable",
                "scene_name": "demo_01",
                "render": {"width": 256, "height": 256, "samples": 8},
            }
        )
        self.assertEqual(spec.scene_name, "demo_01")

        with self.assertRaises(Exception):
            BlenderSceneSpec.model_validate({"scene_name": "../evil"})
        with self.assertRaises(Exception):
            BlenderSceneSpec.model_validate({"unknown_field": 123})
        with self.assertRaises(Exception):
            BlenderSceneSpec.model_validate({"render": {"width": 4096}})

    def test_path_traversal_forbidden_drive_and_overwrite_rejected(self) -> None:
        with self.assertRaises(ValueError):
            resolve_safe_output_dir("../Windows", "scene1")
        with self.assertRaises(ValueError):
            resolve_safe_output_dir(r"D:\forbidden", "scene1")

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            existing = root / "scene1"
            existing.mkdir()
            (existing / "scene1.blend").write_bytes(b"old")
            with patch("myjarvis.jarvis_desktop.blender_skill.check_access", return_value=(True, "ok")):
                with self.assertRaises(FileExistsError):
                    resolve_safe_output_dir(str(existing), "scene1")

    def test_missing_blender_cancellation_and_process_failure(self) -> None:
        with patch("myjarvis.jarvis_desktop.blender_skill.detect_blender", return_value={"installed": False, "error": "missing"}):
            res = run_blender_scene({"template": "product_turntable"})
            self.assertFalse(res["ok"])
            self.assertEqual(res["error_code"], "blender_not_found")

        cancel_ev = threading.Event()
        cancel_ev.set()
        res_cancel = run_blender_scene({"template": "product_turntable"}, cancel_event=cancel_ev)
        self.assertFalse(res_cancel["ok"])
        self.assertEqual(res_cancel["error_code"], "cancelled")

        class _FakeProc:
            returncode = 1

            def poll(self):
                return 1

            def communicate(self):
                return ("", "render crash")

        with tempfile.TemporaryDirectory() as td, \
             patch("myjarvis.jarvis_desktop.blender_skill.detect_blender", return_value={"installed": True, "executable": "blender.exe", "version": "5.3.0"}), \
             patch("myjarvis.jarvis_desktop.blender_skill.subprocess.Popen", return_value=_FakeProc()):
            res_fail = run_blender_scene({"template": "product_turntable"}, managed_root=Path(td))
            self.assertFalse(res_fail["ok"])
            self.assertEqual(res_fail["error_code"], "blender_process_failed")

    def test_real_blender_smoke_when_installed(self) -> None:
        info = detect_blender()
        if not info.get("installed"):
            self.skipTest("Blender is not installed on this machine")

        with tempfile.TemporaryDirectory() as td:
            res = run_blender_scene(
                {
                    "template": "product_turntable",
                    "scene_name": "smoke_turntable",
                    "render": {"engine": "auto", "width": 128, "height": 128, "samples": 4},
                },
                managed_root=Path(td),
                timeout_seconds=90.0,
            )
            self.assertTrue(res["ok"], f"Blender smoke failed: {res}")
            blend_p = Path(res["blend_path"])
            render_p = Path(res["render_path"])
            self.assertTrue(blend_p.is_file() and blend_p.stat().st_size > 0)
            self.assertTrue(render_p.is_file() and render_p.read_bytes()[:8] == PNG_SIGNATURE)


if __name__ == "__main__":
    unittest.main()
