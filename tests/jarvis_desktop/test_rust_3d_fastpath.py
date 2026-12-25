from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from myjarvis.jarvis_desktop.blender_character_skill import (
    bake_glb_lods_and_collider,
    create_character_glb,
    validate_character_rig_glb,
)
from myjarvis.jarvis_desktop.blender_glb_skill import export_glb_with_blender
from myjarvis.jarvis_desktop.constraints import detect_blender
from myjarvis.jarvis_desktop.local_media_skill import PNG_SIGNATURE
from myjarvis.jarvis_desktop.mapbible_skills import audit_mapbible_level, create_game_map
from myjarvis.jarvis_desktop.rust_3d_backend import (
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

    def test_constraints_includes_rust_3d_and_skill_runtime_3d_manifests(self) -> None:
        from myjarvis.jarvis_desktop.constraints import collect_deployment_constraints
        from myjarvis.jarvis_desktop.skill_selector import audit_installed_skills
        from myjarvis.jarvis_desktop.skills_runtime import MyJarvisSkillRuntime

        constraints = collect_deployment_constraints(probe_cli=True)
        self.assertIn("rust_3d", constraints)
        self.assertTrue(constraints["rust_3d"]["installed"], constraints["rust_3d"])
        self.assertIn("rust_3d", constraints["measured_fields"])

        audit = audit_installed_skills()
        biome_item = next((i for i in audit["items"] if i["name"] == "mapbible-biome-kit"), None)
        self.assertIsNotNone(biome_item)
        self.assertTrue(biome_item["ok"], biome_item)

        rt = MyJarvisSkillRuntime()
        r_glb = rt.run_skill("blender-glb-export", {"scene_name": "rt_rust_orb", "backend": "rust"})
        self.assertTrue(r_glb["ok"], r_glb)
        self.assertEqual(r_glb["structured"]["engine"], "rust")

        r_char = rt.run_skill("character-glb-create", {"character_name": "rt_rust_hero", "backend": "rust"})
        self.assertTrue(r_char["ok"], r_char)
        self.assertEqual(r_char["structured"]["engine"], "rust")

        r_lod = rt.run_skill(
            "glb-lod-bake",
            {"source_path": r_char["structured"]["glb_path"], "backend": "rust"},
        )
        self.assertTrue(r_lod["ok"], r_lod)
        self.assertEqual(r_lod["structured"]["engine"], "rust")

        r_map = rt.run_skill("game-map-create", {"map_id": "rt_rust_map", "biome": "cyber", "backend": "rust"})
        self.assertTrue(r_map["ok"], r_map)
        self.assertEqual(r_map["structured"]["engine"], "rust")

        r_kit = rt.run_skill(
            "mapbible-biome-kit",
            {"biome": "cyber", "kit_name": "rt_cyber_kit", "backend": "rust", "generate_texture": False},
        )
        self.assertTrue(r_kit["ok"], r_kit)
        self.assertEqual(r_kit["structured"]["engine"], "rust")
        self.assertTrue(Path(r_kit["structured"]["manifest_path"]).is_file())


if __name__ == "__main__":
    unittest.main()
