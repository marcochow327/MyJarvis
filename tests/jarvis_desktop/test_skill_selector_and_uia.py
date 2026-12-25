from __future__ import annotations

import unittest

from myjarvis.jarvis_desktop import skill_selector, uia_tools


class _FakeControl:
    def __init__(self, name: str) -> None:
        self.Name = name
        self.clicked = False

    def GetInvokePattern(self):
        return None

    def Click(self, simulateMove: bool = False) -> None:
        self.clicked = True


class SkillSelectorAndUiaTests(unittest.TestCase):
    def test_evaluate_candidate_enforces_hard_vetoes(self) -> None:
        for bad in ("Wan2.2 A14B", "OpenFX", "FaceFusion"):
            res = skill_selector.evaluate_candidate(
                {"name": bad, "vram_gb": 0, "license": "MIT", "source_verified": True}
            )
            self.assertEqual(res["decision"], "reject")
            self.assertTrue(res["veto_reasons"])

        over_vram = skill_selector.evaluate_candidate(
            {"name": "LTX 2.5", "vram_gb": 24, "license": "MIT", "source_verified": True}
        )
        self.assertEqual(over_vram["decision"], "reject")

        d_drive = skill_selector.evaluate_candidate(
            {"name": "SafeTool", "vram_gb": 4, "license": "MIT", "source_verified": True, "target_drive": "D:\\models"}
        )
        self.assertEqual(d_drive["decision"], "reject")

        conflict = skill_selector.evaluate_candidate(
            {"name": "IsoRewrite", "vram_gb": 0, "license": "MIT", "source_verified": True, "conflicts_locked_assets": True}
        )
        self.assertEqual(conflict["decision"], "reject")

        unverified = skill_selector.evaluate_candidate(
            {"name": "MysterySkill", "vram_gb": 0, "license": "MIT", "source_verified": False}
        )
        self.assertEqual(unverified["decision"], "reject")

    def test_compare_group_picks_pixelfx_and_playwright(self) -> None:
        fx_cmp = skill_selector.compare_group(
            "遊戲特效",
            [
                {"name": "OpenFX", "vram_gb": 0, "license": "unknown", "source_verified": False},
                {"name": "pixelfx", "vram_gb": 0, "license": "MIT", "source_verified": True, "asset_compat_score": 95, "maintenance_score": 90, "modularity_score": 95},
            ],
        )
        self.assertEqual(fx_cmp["recommended"], "pixelfx")

        web_cmp = skill_selector.compare_group(
            "網站測試",
            [
                {"name": "Freefall", "vram_gb": 0, "license": "proprietary", "source_verified": True},
                {"name": "Playwright", "vram_gb": 0, "license": "Apache-2.0", "source_verified": True, "asset_compat_score": 95, "maintenance_score": 95, "modularity_score": 90},
            ],
        )
        self.assertEqual(web_cmp["recommended"], "Playwright")

    def test_audit_installed_skills_includes_local_skill_audit(self) -> None:
        report = skill_selector.audit_installed_skills()
        self.assertGreaterEqual(report["total"], 1)
        names = {item.get("name") for item in report["items"]}
        self.assertIn("local-skill-audit", names)

    def test_uia_tools_stale_ref_and_completion_proof(self) -> None:
        orig_last = uia_tools._LAST
        orig_snap = uia_tools._SNAPSHOT_ID
        orig_proof = uia_tools._LAST_PROOF
        try:
            ctrl = _FakeControl("儲存")
            uia_tools._SNAPSHOT_ID = "snap001"
            uia_tools._LAST = [
                ({"n": 1, "ref": "@r1", "snapshot_id": "snap001", "name": "儲存", "type": "Button", "window": "記事本"}, ctrl)
            ]

            with self.assertRaises(uia_tools.StaleRefError):
                uia_tools.click_control(1, snapshot_id="old_snap")

            ctrl.Name = "刪除"
            with self.assertRaises(uia_tools.StaleRefError):
                uia_tools.click_control(1, snapshot_id="snap001")

            ctrl.Name = "儲存"
            msg = uia_tools.click_control(1, snapshot_id="snap001")
            self.assertIn("已點擊", msg)
            self.assertTrue(ctrl.clicked)
            proof = uia_tools.get_last_completion_proof()
            self.assertIsNotNone(proof)
            self.assertTrue(proof["verified"])
            self.assertEqual(proof["ref"], "@r1")
        finally:
            uia_tools._LAST = orig_last
            uia_tools._SNAPSHOT_ID = orig_snap
            uia_tools._LAST_PROOF = orig_proof


if __name__ == "__main__":
    unittest.main()
