from __future__ import annotations

import threading
import time
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from myjarvis.core.events import EventBus
from myjarvis.core.types import ToolResult
from myjarvis.jarvis_desktop.command_router import CommandRouter
from myjarvis.jarvis_desktop.router import router
from myjarvis.jarvis_desktop.security import SESSION_TOKEN
from myjarvis.jarvis_desktop.skills_runtime import MyJarvisSkillRuntime
from myjarvis.skills.executor import SkillExecutor
from myjarvis.skills.loader import discover_skills, get_bundled_skills_dir
from myjarvis.skills.types import SkillManifest, SkillStep
from myjarvis.tools._stubs import BaseTool, ToolExecutor, ToolSpec


class _SlowTool(BaseTool):
    tool_id = "slow"
    is_local = True
    supports_cancellation = True

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(name="slow", description="Slow tool", timeout_seconds=5.0)

    def execute(self, **params) -> ToolResult:
        ev = params.get("_cancel_event")
        for _ in range(40):
            if ev is not None and ev.is_set():
                return ToolResult(tool_name="slow", content="cancelled", success=False, metadata={"error_code": "cancelled"})
            time.sleep(0.02)
        return ToolResult(tool_name="slow", content="done", success=True)


class _FailTool(BaseTool):
    tool_id = "fail"
    is_local = True

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(name="fail", description="Always fails")

    def execute(self, **params) -> ToolResult:
        return ToolResult(tool_name="fail", content="explicit failure", success=False, metadata={"error_code": "boom"})


class LocalSkillsTests(unittest.TestCase):
    def test_render_template_escapes_windows_paths_and_quotes(self) -> None:
        rendered = SkillExecutor._render_template(
            '{"path": "{p}", "note": "{n}"}',
            {"p": r"C:\Users\Marco\test.txt", "n": 'say "hi"\nline2'},
        )
        import json

        parsed = json.loads(rendered)
        self.assertEqual(parsed["path"], r"C:\Users\Marco\test.txt")
        self.assertEqual(parsed["note"], 'say "hi"\nline2')

    def test_skill_contract_validation_failure_cancellation_and_local_only(self) -> None:
        bus = EventBus(record_history=False)
        tex = ToolExecutor([_SlowTool(), _FailTool()], bus=bus, local_only=True)
        sexec = SkillExecutor(tex, bus=bus, local_only=True)

        # 1. Invalid input schema
        m_schema = SkillManifest(
            name="schema-test",
            input_schema={
                "type": "object",
                "properties": {"count": {"type": "integer", "minimum": 1}},
                "required": ["count"],
            },
            steps=[SkillStep(tool_name="fail", output_key="out")],
        )
        bad = sexec.run(m_schema, initial_context={"count": True})
        self.assertFalse(bad.success)
        self.assertEqual(bad.error_code, "invalid_input")

        # 2. Explicit tool failure (no success fallback)
        m_fail = SkillManifest(name="fail-test", steps=[SkillStep(tool_name="fail", output_key="out")])
        res_fail = sexec.run(m_fail)
        self.assertFalse(res_fail.success)
        self.assertEqual(res_fail.error_code, "boom")

        # 3. Cooperative cancellation
        m_slow = SkillManifest(name="slow-test", steps=[SkillStep(tool_name="slow", output_key="out")])
        cancel_ev = threading.Event()
        cancel_ev.set()
        res_cancel = sexec.run(m_slow, cancel_event=cancel_ev)
        self.assertFalse(res_cancel.success)
        self.assertEqual(res_cancel.error_code, "cancelled")

        # 4. Local-only blocks remote skills
        m_remote = SkillManifest(
            name="remote-test",
            offline_ready=False,
            required_capabilities=["network:fetch"],
            steps=[SkillStep(tool_name="http_request", output_key="out")],
        )
        res_remote = sexec.run(m_remote)
        self.assertFalse(res_remote.success)
        self.assertEqual(res_remote.error_code, "local_only_blocked")

    def test_bundled_skills_and_runtime_execution(self) -> None:
        bundled = discover_skills(get_bundled_skills_dir())
        names = {m.name for m in bundled}
        for expected in (
            "local-system-inspect",
            "local-text-analyze",
            "local-git-summary",
            "local-doc-search",
            "blender-3d-create",
        ):
            self.assertIn(expected, names)

        rt = MyJarvisSkillRuntime()
        res = rt.run_skill("local-text-analyze", {"text": "# 標題\nTODO: 測試\n廣東話"}, local_only=True)
        self.assertTrue(res["ok"])
        self.assertEqual(res["structured"]["language_hint"], "zh-HK/CJK")

        blocked = rt.run_skill("web-summarize", {"url": "https://example.com"}, local_only=True)
        self.assertFalse(blocked["ok"])
        self.assertEqual(blocked["error_code"], "local_only_blocked")

    def test_router_skill_endpoints_and_command_router(self) -> None:
        app = FastAPI()
        app.include_router(router)
        client = TestClient(app)

        r_list = client.get("/api/jarvis/skills")
        self.assertEqual(r_list.status_code, 200)
        self.assertTrue(any(s["name"] == "local-text-analyze" for s in r_list.json()["skills"]))

        r_run = client.post(
            "/api/jarvis/skills/local-text-analyze/run",
            headers={"origin": "http://127.0.0.1:8000", "x-jarvis-token": SESSION_TOKEN},
            json={"inputs": {"text": "hello world"}, "local_only": True},
        )
        self.assertEqual(r_run.status_code, 200)
        self.assertTrue(r_run.json()["ok"])

        cr = CommandRouter(skills=MyJarvisSkillRuntime())
        routed = cr.route('/skill local-text-analyze {"text": "hello"}')
        self.assertEqual(routed["kind"], "whitelist")
        self.assertIn("字數", routed["reply"])


if __name__ == "__main__":
    unittest.main()
