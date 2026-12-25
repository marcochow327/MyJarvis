from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from ultron.jarvis_desktop.blender_character_skill import (
    bake_glb_lods_and_collider,
    create_character_glb,
    validate_character_rig_glb,
)
from ultron.jarvis_desktop.blender_glb_skill import export_glb_with_blender
from ultron.jarvis_desktop.constraints import detect_blender
from ultron.jarvis_desktop.local_media_skill import PNG_SIGNATURE
from ultron.jarvis_desktop.mapbible_skills import audit_mapbible_level, create_game_map
from ultron.jarvis_desktop.rust_3d_backend import (
    benchmark_rust_vs_blender,
    detect_rust_3d,
    verify_glb_blender_import,
)


class Rust3DFastPathTests(unittest.TestCase):
    def test_rust_3d_binary_detected(self) -> None:
        info = detect_rust_3d()
        self.assertTrue(info["installed"], info)
        self.assertIn("ultron-3d", info["version"])

    def test_rust_export_glb_all_templates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for tmpl in ("product_turntable", "simple_room", "abstract_sculpture"):
                res = export_glb_with_blender(
                    scene_name=f"rust_{tmpl}",
                    template=tmpl,
                    managed_root=Path(tmp) / tmpl,
                    backend="rust",
                )
                self.assertTrue(res["ok"], res)
                self.assertEqual(res["engine"], "rust")
                self.assertTrue(res["qa"]["budget_passed"], res["qa"])

    def test_rust_character_lod_and_map_pipeline_plus_blender_import(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            c_res = create_character_glb(
                {
                    "character_name": "rust_hero",
                    "archetype": "cyber_scout",
                    "rig_standard": "mixamo_humanoid",
                    "animations": ["idle", "walk", "run", "jump"],
                    "backend": "rust",
                },
                managed_root=root / "chars",
            )
            self.assertTrue(c_res["ok"], c_res)
            self.assertEqual(c_res["engine"], "rust")
            self.assertEqual(c_res["rig_qa"]["bone_count"], 17)
            self.assertEqual(c_res["rig_qa"]["animation_count"], 4)
            self.assertAlmostEqual(c_res["rig_qa"]["bounding_box_m"]["size"][1], 1.75, delta=0.15)

            lod_res = bake_glb_lods_and_collider(
                {"source_path": c_res["glb_path"], "collider_type": "capsule", "backend": "rust"},
                managed_root=root / "lods",
            )
            self.assertTrue(lod_res["ok"], lod_res)
            self.assertEqual(lod_res["engine"], "rust")
            self.assertEqual(len(lod_res["lods"]), 3)
            self.assertLessEqual(lod_res["lods"][2]["triangles"], lod_res["lods"][0]["triangles"])

            m_res = create_game_map(
                {"map_id": "rust_cyber_01", "biome": "cyber", "render_previews": True, "backend": "rust"},
                managed_root=root / "maps",
            )
            self.assertTrue(m_res["ok"], m_res)
            self.assertEqual(m_res["engine"], "rust")
            self.assertTrue(Path(m_res["minimap_path"]).read_bytes().startswith(PNG_SIGNATURE))
            self.assertTrue(Path(m_res["eyelevel_path"]).read_bytes().startswith(PNG_SIGNATURE))

            audit = audit_mapbible_level(m_res["manifest_path"])
            self.assertTrue(audit["passed"], audit)

            if detect_blender().get("installed"):
                imp_char = verify_glb_blender_import(c_res["glb_path"], expect_armature=True)
                self.assertTrue(imp_char["ok"], imp_char)
                imp_map = verify_glb_blender_import(m_res["glb_path"], expect_armature=False)
                self.assertTrue(imp_map["ok"], imp_map)

    def test_rust_vs_blender_head_to_head_speedup(self) -> None:
        if not detect_blender().get("installed"):
            self.skipTest("Blender not installed")
        bench = benchmark_rust_vs_blender()
        self.assertTrue(bench["ok"], bench)
        for key in ("export_glb", "character_glb", "lod_collider", "game_map"):
            row = bench["benchmarks"][key]
            self.assertTrue(row["rust_ok"], f"{key}: {row}")
            self.assertTrue(row["blender_ok"], f"{key}: {row}")
            self.assertGreater(row["speedup_x"], 5.0, f"{key} speedup too low: {row}")


if __name__ == "__main__":
    unittest.main()
