from __future__ import annotations

import json
import struct
import tempfile
import unittest
from pathlib import Path

from myjarvis.jarvis_desktop.blender_character_skill import (
    CharacterSheetSpec,
    CharacterSpec,
    LodBakeSpec,
    bake_glb_lods_and_collider,
    create_character_glb,
    setup_character_reference_blend,
    validate_character_rig_glb,
)
from myjarvis.jarvis_desktop.constraints import detect_blender


def _write_unrigged_glb(path: Path) -> None:
    gltf = {
        "asset": {"version": "2.0"},
        "meshes": [{"name": "Box", "primitives": [{"attributes": {"POSITION": 0}}]}],
        "accessors": [{"count": 3, "type": "VEC3", "min": [0, 0, 0], "max": [1, 1, 1]}],
    }
    jb = json.dumps(gltf).encode("utf-8")
    jb += b" " * ((4 - len(jb) % 4) % 4)
    hdr = struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(jb))
    ch = struct.pack("<II", len(jb), 0x4E4F534A)
    path.write_bytes(hdr + ch + jb)


class Phase4CharacterAndLodTests(unittest.TestCase):
    def test_specs_validation_and_unrigged_glb_rejected(self) -> None:
        spec = CharacterSpec.model_validate({"character_name": "hero_99", "archetype": "cyber_scout"})
        self.assertEqual(spec.character_name, "hero_99")
        with self.assertRaises(Exception):
            CharacterSpec.model_validate({"character_name": "../evil"})
        with self.assertRaises(Exception):
            LodBakeSpec.model_validate({"source_path": "a.glb", "unknown": 1})

        with tempfile.TemporaryDirectory() as tmp:
            bad_glb = Path(tmp) / "unrigged.glb"
            _write_unrigged_glb(bad_glb)
            qa = validate_character_rig_glb(bad_glb)
            self.assertTrue(qa["ok"])
            self.assertFalse(qa["passed"])
            self.assertTrue(qa["violations"])

    def test_real_blender_character_lod_and_sheet_smoke(self) -> None:
        if not detect_blender().get("installed"):
            self.skipTest("Blender not installed")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            res = create_character_glb(
                {
                    "character_name": "smoke_hero",
                    "archetype": "humanoid_hero",
                    "animations": ["idle", "walk"],
                    "backend": "blender",
                },
                managed_root=root,
                timeout_seconds=120.0,
            )
            self.assertTrue(res["ok"], res)
            self.assertTrue(Path(res["blend_path"]).is_file())
            self.assertTrue(Path(res["glb_path"]).is_file())
            self.assertTrue(res["round_trip_ok"])
            self.assertTrue(res["rig_qa"]["passed"])
            self.assertEqual(res["rig_qa"]["bone_count"], 17)

            lod_res = bake_glb_lods_and_collider(
                {"source_path": res["glb_path"], "collider_type": "box", "backend": "blender"},
                managed_root=root,
                timeout_seconds=120.0,
            )
            self.assertTrue(lod_res["ok"], lod_res)
            self.assertEqual(len(lod_res["lods"]), 3)
            self.assertTrue(Path(lod_res["collider_path"]).is_file())
            self.assertLessEqual(lod_res["lods"][2]["triangles"], lod_res["lods"][0]["triangles"])

            sheet_res = setup_character_reference_blend(
                {"character_name": "smoke_ref", "height_m": 1.8},
                managed_root=root,
                timeout_seconds=90.0,
            )
            self.assertTrue(sheet_res["ok"], sheet_res)
            self.assertTrue(Path(sheet_res["blend_path"]).is_file())


if __name__ == "__main__":
    unittest.main()
