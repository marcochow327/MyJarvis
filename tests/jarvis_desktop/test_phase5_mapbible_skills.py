from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from myjarvis.jarvis_desktop.blender_character_skill import create_character_glb
from myjarvis.jarvis_desktop.constraints import detect_blender
from myjarvis.jarvis_desktop.mapbible_skills import (
    GameMapSpec,
    audit_mapbible_level,
    check_character_in_map_scale,
    create_game_map,
    plan_or_execute_mapbible_handoff,
    undo_mapbible_handoff,
)


class Phase5MapBibleTests(unittest.TestCase):
    def test_game_map_spec_validation(self) -> None:
        s = GameMapSpec.model_validate({"map_id": "urban_01", "biome": "urban"})
        self.assertEqual(s.biome, "urban")
        with self.assertRaises(Exception):
            GameMapSpec.model_validate({"map_id": "../bad"})
        with self.assertRaises(Exception):
            GameMapSpec.model_validate({"grid_chunks": [0, 2]})

    def test_real_blender_map_audit_scale_and_handoff(self) -> None:
        if not detect_blender().get("installed"):
            self.skipTest("Blender not installed")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            m_res = create_game_map(
                {"map_id": "smoke_cyber", "biome": "cyber", "render_previews": True, "backend": "blender"},
                managed_root=root / "staging",
                timeout_seconds=120.0,
            )
            self.assertTrue(m_res["ok"], m_res)
            self.assertTrue(Path(m_res["glb_path"]).is_file())
            self.assertTrue(Path(m_res["collider_path"]).is_file())
            self.assertTrue(Path(m_res["minimap_path"]).is_file())
            self.assertTrue(Path(m_res["eyelevel_path"]).is_file())
            self.assertTrue(m_res["contract"]["ok"])

            audit = audit_mapbible_level(m_res["manifest_path"])
            self.assertTrue(audit["ok"])
            self.assertTrue(audit["passed"], audit)
            self.assertTrue(audit["collider_ok"])
            self.assertTrue(audit["reachability"]["ok"])

            c_res = create_character_glb(
                {"character_name": "map_hero", "animations": ["idle"]},
                managed_root=root / "chars",
                timeout_seconds=120.0,
            )
            self.assertTrue(c_res["ok"], c_res)
            scale = check_character_in_map_scale(
                c_res["glb_path"],
                m_res["glb_path"],
                managed_root=root / "scale",
                timeout_seconds=90.0,
            )
            self.assertTrue(scale["ok"])
            self.assertTrue(scale["scale_ok"])
            self.assertTrue(scale["preview_path"] and Path(scale["preview_path"]).is_file())

            # Handoff: unapproved -> confirm_required; D: -> rejected; approved -> copy + undo
            d_bad = plan_or_execute_mapbible_handoff(m_res["manifest_path"], r"D:\MapBible")
            self.assertFalse(d_bad["ok"])
            self.assertEqual(d_bad["error_code"], "forbidden_drive")

            target_dir = root / "mapbible_target"
            with mock.patch("myjarvis.jarvis_desktop.mapbible_skills.check_access", return_value=(True, "ok")):
                preview = plan_or_execute_mapbible_handoff(m_res["manifest_path"], target_dir, approved=False)
                self.assertEqual(preview["status"], "confirm_required")
                self.assertFalse(target_dir.exists())

                done = plan_or_execute_mapbible_handoff(
                    m_res["manifest_path"],
                    target_dir,
                    approved=True,
                    journal_dir=root / "journal",
                )
                self.assertTrue(done["ok"], done)
                self.assertTrue((target_dir / "map_manifest.json").is_file())

                undone = undo_mapbible_handoff(done["handoff_id"], journal_dir=root / "journal")
                self.assertTrue(undone["ok"])
                self.assertFalse((target_dir / "map_manifest.json").exists())


if __name__ == "__main__":
    unittest.main()
