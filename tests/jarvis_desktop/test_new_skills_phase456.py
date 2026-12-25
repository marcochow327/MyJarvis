"""Tests for 3DE-01, MAP-01, and MED-02 skills."""

from __future__ import annotations

import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from myjarvis.jarvis_desktop.blender_glb_skill import export_glb_with_blender, inspect_glb
from myjarvis.jarvis_desktop.constraints import detect_blender
from myjarvis.jarvis_desktop.gpu_lease import GpuLeaseManager
from myjarvis.jarvis_desktop.local_media_skill import (
    PNG_SIGNATURE,
    discover_local_media_assets,
    generate_local_image,
)
from myjarvis.jarvis_desktop.mapbible_contract import validate_mapbible_bundle
from myjarvis.jarvis_desktop.skills_runtime import MyJarvisSkillRuntime


def _write_minimal_glb(path: Path, *, with_uv: bool = True, tri_count: int = 2) -> None:
    attrs = {"POSITION": 0}
    if with_uv:
        attrs["TEXCOORD_0"] = 1
    gltf = {
        "asset": {"version": "2.0"},
        "meshes": [{"name": "TestMesh", "primitives": [{"attributes": attrs, "indices": 2}]}],
        "materials": [{"name": "Mat0"}],
        "accessors": [
            {"count": 4, "type": "VEC3", "min": [-1.0, 0.0, -1.0], "max": [1.0, 2.0, 1.0]},
            {"count": 4, "type": "VEC2"},
            {"count": tri_count * 3, "type": "SCALAR"},
        ],
    }
    json_bytes = json.dumps(gltf).encode("utf-8")
    pad = (4 - (len(json_bytes) % 4)) % 4
    json_bytes += b" " * pad
    total_len = 12 + 8 + len(json_bytes)
    header = struct.pack("<III", 0x46546C67, 2, total_len)
    chunk_hdr = struct.pack("<II", len(json_bytes), 0x4E4F534A)
    path.write_bytes(header + chunk_hdr + json_bytes)


class NewSkillsPhase456Tests(unittest.TestCase):
    def test_glb_inspect_and_budget_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            glb = Path(tmp) / "prop_crate.glb"
            _write_minimal_glb(glb, with_uv=True, tri_count=12)
            ok_res = inspect_glb(glb, max_triangles=100)
            self.assertTrue(ok_res["ok"])
            self.assertTrue(ok_res["budget_passed"])
            self.assertEqual(ok_res["triangle_count"], 12)
            self.assertEqual(ok_res["bounding_box_m"]["size"], [2.0, 2.0, 2.0])

            over = inspect_glb(glb, max_triangles=4)
            self.assertFalse(over["budget_passed"])

    def test_blender_glb_export_smoke_when_installed(self) -> None:
        if not detect_blender().get("installed"):
            self.skipTest("Blender not installed")
        res = export_glb_with_blender(
            scene_name="smoke_orb",
            template="product_turntable",
        )
        self.assertTrue(res["ok"], res)
        glb_file = Path(res["glb_path"])
        try:
            self.assertTrue(glb_file.exists())
            self.assertTrue(res["qa"]["budget_passed"])
        finally:
            if glb_file.parent.exists():
                import shutil
                shutil.rmtree(glb_file.parent, ignore_errors=True)

    def test_mapbible_contract_validate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            glb = d / "prop_crate.glb"
            _write_minimal_glb(glb, with_uv=True, tri_count=10)
            manifest = d / "map_manifest.json"
            manifest.write_text(
                json.dumps(
                    {
                        "contract_version": "1.0",
                        "map_id": "cyber_alley_01",
                        "coordinate_system": "y_up_meters",
                        "biome": "cyber",
                        "chunk_size_m": 32,
                        "grid_chunks": [2, 2],
                        "markers": [{"id": "sp1", "type": "player_spawn", "position": [4.0, 0.0, 4.0]}],
                        "assets": [{"filename": "prop_crate.glb", "path": "prop_crate.glb", "pivot": "bottom_center", "scale_m": 1.0}],
                    }
                ),
                encoding="utf-8",
            )
            res = validate_mapbible_bundle(manifest)
            self.assertTrue(res["ok"], res)

            bad = d / "bad_manifest.json"
            bad.write_text(
                json.dumps(
                    {
                        "contract_version": "1.0",
                        "map_id": "bad",
                        "coordinate_system": "y_up_meters",
                        "biome": "cyber",
                        "chunk_size_m": 32,
                        "grid_chunks": [1, 1],
                        "markers": [{"id": "p1", "type": "poi", "position": [999.0, 0.0, 0.0]}],
                        "assets": [],
                    }
                ),
                encoding="utf-8",
            )
            bad_res = validate_mapbible_bundle(bad)
            self.assertFalse(bad_res["ok"])
            codes = {e["code"] for e in bad_res["errors"]}
            self.assertIn("missing_player_spawn", codes)
            self.assertIn("marker_out_of_bounds", codes)

    def test_local_media_discovery_and_mocked_sd_cli(self) -> None:
        assets = discover_local_media_assets()
        self.assertIn("sd_cli_exists", assets)

        with tempfile.TemporaryDirectory() as tmp:
            fake_proc = mock.MagicMock()
            fake_proc.poll.return_value = 0
            fake_proc.returncode = 0
            fake_proc.communicate.return_value = ("ok", "")

            def _fake_popen(cmd, **kwargs):
                out_idx = cmd.index("-o") + 1
                Path(cmd[out_idx]).write_bytes(PNG_SIGNATURE + b"fake_png_data")
                return fake_proc

            mgr = GpuLeaseManager()
            with mock.patch("myjarvis.jarvis_desktop.local_media_skill.subprocess.Popen", side_effect=_fake_popen):
                res = generate_local_image(
                    "neon cyberpunk alley",
                    preset="concept_art",
                    output_dir=tmp,
                    gpu_lease=mgr,
                )
            self.assertTrue(res["ok"], res)
            self.assertTrue(Path(res["image_path"]).exists())
            self.assertFalse(mgr.status()["busy"])

    def test_runtime_lists_new_skills(self) -> None:
        rt = MyJarvisSkillRuntime()
        names = {s["name"] for s in rt.list_skills()}
        for expected in (
            "glb-inspect",
            "blender-glb-export",
            "mapbible-contract-validate",
            "local-lora-list",
            "local-image-create",
            "local-texture-create",
        ):
            self.assertIn(expected, names)


if __name__ == "__main__":
    unittest.main()
