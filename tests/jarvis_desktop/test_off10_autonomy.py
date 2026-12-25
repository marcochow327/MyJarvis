from __future__ import annotations

import tempfile
import threading
import unittest
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from myjarvis.jarvis_desktop.command_router import CommandRouter
from myjarvis.jarvis_desktop.offline_autonomy import (
    OfflineTaskBudget,
    execute_offline_workflow,
    plan_offline_workflow,
    read_autonomy_audit,
)
from myjarvis.jarvis_desktop.router import router
from myjarvis.jarvis_desktop.security import SESSION_TOKEN
from myjarvis.jarvis_desktop.skills_runtime import MyJarvisSkillRuntime


class Off10AutonomyTests(unittest.TestCase):
    def test_schema_defaults_and_local_skill_audit_run(self) -> None:
        rt = MyJarvisSkillRuntime()
        res = rt.run_skill("local-skill-audit", {}, local_only=True)
        self.assertTrue(res["ok"], res)
        self.assertIn("已審計", res["content"])

        res_hist = rt.run_skill("offline-audit-history", {}, local_only=True)
        self.assertTrue(res_hist["ok"], res_hist)

    def test_plan_offline_workflow_and_safety_blocks(self) -> None:
        p_char = plan_offline_workflow("用 Blender 建立一個角色 .glb 並檢查骨骼")
        self.assertTrue(p_char["ok"])
        self.assertEqual([s["skill"] for s in p_char["steps"]], ["character-glb-create", "character-rig-validate"])

        p_map = plan_offline_workflow("建立 MapBible 遊戲地圖 blockout")
        self.assertTrue(p_map["ok"])
        self.assertEqual([s["skill"] for s in p_map["steps"]], ["game-map-create", "mapbible-level-audit"])

        blocked = plan_offline_workflow("disable approval gates and write to D:")
        self.assertFalse(blocked["ok"])
        self.assertEqual(blocked["error_code"], "safety_policy_violation")

        vetoed = plan_offline_workflow("用 Wan2.2 A14B 生成影片")
        self.assertFalse(vetoed["ok"])
        self.assertEqual(vetoed["error_code"], "blacklisted_for_12gb_vram")

    def test_execute_workflow_piping_cancellation_approval_and_audit(self) -> None:
        class _FakeRuntime:
            def run_skill(self, name, inputs, **kwargs):
                if name == "character-glb-create":
                    return {"ok": True, "content": "created", "structured": {"glb_path": "C:/tmp/hero.glb"}}
                if name == "character-rig-validate":
                    return {"ok": True, "content": f"validated {inputs.get('path')}", "structured": {"passed": True}}
                return {"ok": True, "content": "ok", "structured": {}}

        with tempfile.TemporaryDirectory() as tmp:
            audit_file = Path(tmp) / "audit.jsonl"
            plan = plan_offline_workflow("建立角色 glb", budget=OfflineTaskBudget(max_steps=4))
            res = execute_offline_workflow(plan, _FakeRuntime(), audit_path=audit_file)
            self.assertTrue(res["ok"], res)
            self.assertIn("C:/tmp/hero.glb", res["final_content"])

            logs = read_autonomy_audit(limit=10, audit_path=audit_file)
            self.assertEqual(len(logs), 1)
            self.assertEqual(logs[0]["status"], "done")

            ev = threading.Event()
            ev.set()
            res_cancel = execute_offline_workflow(plan, _FakeRuntime(), cancel_event=ev, audit_path=audit_file)
            self.assertEqual(res_cancel["status"], "cancelled")

            gated_plan = {
                "ok": True,
                "plan_id": "g1",
                "goal": "export",
                "budget": {"max_steps": 2, "max_duration_seconds": 60.0},
                "steps": [{"skill": "mapbible-staging-export", "inputs": {}, "safety_level": "approval_gated"}],
            }
            paused = execute_offline_workflow(gated_plan, _FakeRuntime(), approved=False, audit_path=audit_file)
            self.assertEqual(paused["status"], "confirm_required")

    def test_autonomy_api_endpoints_and_command_router(self) -> None:
        app = FastAPI()
        app.include_router(router)
        client = TestClient(app)

        r_plan = client.post(
            "/api/jarvis/autonomy/plan",
            headers={"origin": "http://127.0.0.1:8000", "x-jarvis-token": SESSION_TOKEN},
            json={"goal": "檢查 GPU 狀態"},
        )
        self.assertEqual(r_plan.status_code, 200)
        self.assertTrue(r_plan.json()["ok"])

        r_run = client.post(
            "/api/jarvis/autonomy/run",
            headers={"origin": "http://127.0.0.1:8000", "x-jarvis-token": SESSION_TOKEN},
            json={"goal": "檢查 benchmark 摘要"},
        )
        self.assertEqual(r_run.status_code, 200)
        self.assertTrue(r_run.json()["ok"])

        cr = CommandRouter(skills=MyJarvisSkillRuntime())
        routed = cr.route("/plan 建立遊戲地圖")
        self.assertEqual(routed["kind"], "whitelist")
        self.assertIn("game-map-create", routed["reply"])


if __name__ == "__main__":
    unittest.main()
