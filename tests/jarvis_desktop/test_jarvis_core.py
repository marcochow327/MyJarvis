from __future__ import annotations

import asyncio
import subprocess
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException
from starlette.requests import Request

from ultron.jarvis_desktop import auto_route, outcomes, perf_tracker, quick_actions
from ultron.jarvis_desktop.action_log_store import append_action_log, prune_action_log
from ultron.jarvis_desktop.check import _check_cloud_dns
from ultron.jarvis_desktop.command_router import CommandRouter
from ultron.jarvis_desktop.dev_workspace import read_git_workspace
from ultron.jarvis_desktop.dpapi import PREFIX as DPAPI_PREFIX, protect_str, unprotect_str
from ultron.jarvis_desktop.memory_store import MemoryStore
from ultron.jarvis_desktop.privacy import redact_text
from ultron.jarvis_desktop.routines import save_routine
from ultron.jarvis_desktop.security import SESSION_TOKEN, verify_local_request
from ultron.jarvis_desktop.wake_word import check_audio_gate, match_wake_word


def _make_request(method: str, path: str, headers: dict[str, str] | None = None) -> Request:
    raw_headers = [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in (headers or {}).items()]
    scope = {"type": "http", "method": method, "path": path, "headers": raw_headers}
    return Request(scope)


class JarvisCoreTests(unittest.TestCase):
    def test_optional_cloud_dns_diagnostic(self) -> None:
        with patch("ultron.jarvis_desktop.check.socket.getaddrinfo", return_value=[("ok",)]):
            self.assertTrue(_check_cloud_dns()[0])
        with patch("ultron.jarvis_desktop.check.socket.getaddrinfo", side_effect=OSError("offline")):
            ok, detail = _check_cloud_dns()
            self.assertFalse(ok)
            self.assertIn("DNS", detail)

    def test_git_workspace_is_read_only_and_structures_status(self) -> None:
        outputs = [
            subprocess.CompletedProcess([], 0, "## feature/test\n M README.md\n?? new.txt\n", ""),
            subprocess.CompletedProcess([], 0, "diff --git a/README.md b/README.md\n+hello\n", ""),
            subprocess.CompletedProcess([], 0, "abc123 update docs\n", ""),
        ]
        with patch("ultron.jarvis_desktop.dev_workspace.subprocess.run", side_effect=outputs) as run:
            result = read_git_workspace(Path("C:/repo"))
        self.assertEqual(result["branch"], "feature/test")
        self.assertEqual([x["path"] for x in result["changed"]], ["README.md", "new.txt"])
        self.assertEqual(result["recent_commits"], ["abc123 update docs"])
        self.assertFalse(result["diff_truncated"])
        self.assertTrue(all(call.args[0][0:2] == ["git", "--no-pager"] for call in run.call_args_list))
        self.assertTrue(all(call.kwargs["cwd"] == Path("C:/repo").resolve() for call in run.call_args_list))

    def test_action_history_persists_redacted_entries_and_can_be_cleared(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "actions.jsonl"
            router = CommandRouter(action_log_path=path)
            secret = "sk-abcdefghijklmnopqrstuv"
            router._record({"kind": "chat", "title": "key=" + secret, "status": "done", "detail": "completed"})
            restored = CommandRouter(action_log_path=path)
            items = restored.list_log()
            self.assertEqual(len(items), 1)
            self.assertNotIn(secret, items[0]["title"])
            append_action_log(
                {"ts": "2000-01-01 00:00:00", "kind": "old", "title": "old", "status": "done", "detail": ""},
                path,
            )
            self.assertEqual(prune_action_log(datetime(2020, 1, 1), path), 1)
            self.assertEqual(restored.clear_log(), 1)
            self.assertEqual(CommandRouter(action_log_path=path).list_log(), [])

    def test_dpapi_roundtrip_and_plaintext_fallback(self) -> None:
        secret = "sk-test-secret-123456"
        enc = protect_str(secret)
        self.assertTrue(enc.startswith(DPAPI_PREFIX))
        self.assertEqual(unprotect_str(enc), secret)
        self.assertEqual(unprotect_str("legacy-plain-key"), "legacy-plain-key")

    def test_privacy_redaction(self) -> None:
        masked, cnt = redact_text("key=sk-abcdefghijklmnopqrstuv and 密碼：hunter2")
        self.assertGreaterEqual(cnt, 2)
        self.assertNotIn("sk-abcdefghijklmnopqrstuv", masked)
        self.assertNotIn("hunter2", masked)
        plain, p_cnt = redact_text("今日香港天氣幾好")
        self.assertEqual(p_cnt, 0)
        self.assertEqual(plain, "今日香港天氣幾好")

    def test_security_guard(self) -> None:
        # Cross-site blocked
        with self.assertRaises(HTTPException) as ctx1:
            asyncio.run(verify_local_request(_make_request("POST", "/api/jarvis/privacy", {"sec-fetch-site": "cross-site"})))
        self.assertEqual(ctx1.exception.status_code, 403)

        # Foreign origin blocked
        with self.assertRaises(HTTPException) as ctx2:
            asyncio.run(verify_local_request(_make_request("GET", "/api/jarvis/session", {"origin": "https://evil.example"})))
        self.assertEqual(ctx2.exception.status_code, 403)

        # Missing token on POST blocked
        with self.assertRaises(HTTPException) as ctx3:
            asyncio.run(verify_local_request(_make_request("POST", "/api/jarvis/privacy", {"origin": "http://127.0.0.1:8000"})))
        self.assertEqual(ctx3.exception.status_code, 403)

        # Valid token allowed
        asyncio.run(verify_local_request(_make_request("POST", "/api/jarvis/privacy", {"origin": "http://127.0.0.1:8000", "x-jarvis-token": SESSION_TOKEN})))

        # Chrome extension web-bridge allowed without token
        asyncio.run(verify_local_request(_make_request("POST", "/api/jarvis/web-bridge/heartbeat", {"origin": "chrome-extension://" + "a" * 32})))

    def test_memory_store_and_clear(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ms = MemoryStore(Path(td) / "mem.db")
            try:
                ms.add("用戶住喺香港")
                self.assertEqual(len(ms.list()), 1)
                self.assertIn("用戶住喺香港", ms.prompt_block())
                self.assertEqual(ms.forget_matching("香港"), 1)
                self.assertEqual(ms.prompt_block(), "")
                ms.add("測試記憶")
                self.assertEqual(ms.clear_all(), 1)
            finally:
                ms._conn.close()

    def test_outcomes_plan_execute_undo(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "target"
            target.mkdir()
            for fn in ("a.pdf", "b.jpg", "c.mp3"):
                (target / fn).write_text("x", encoding="utf-8")
            orig_check = outcomes.check_access
            outcomes.check_access = lambda p, m, cfg=None: (True, "ok")
            try:
                om = outcomes.OutcomeManager(Path(td) / "journal")
                plan = om.build_organize_plan(str(target))
                self.assertEqual(len(plan["steps"]), 3)
                res = om.execute_plan(plan["plan_id"])
                self.assertEqual(res["done"], 3)
                self.assertTrue((target / "文件" / "a.pdf").exists())
                undo_res = om.undo_plan(plan["plan_id"])
                self.assertEqual(undo_res["restored"], 3)
                self.assertTrue((target / "a.pdf").exists())
            finally:
                outcomes.check_access = orig_check

    def test_auto_route_and_command_router(self) -> None:
        self.assertEqual(auto_route.classify("詳細分析一下呢個架構")[0], "strong")
        self.assertEqual(auto_route.classify("今日天氣")[0], "fast")
        mid, _ = auto_route.pick_model(
            "詳細分析",
            {"models": [{"id": "cloud:gemini", "status": "downloaded"}], "active_model": {"id": "loc:1"}},
            {"auto_route_enabled": True, "auto_route_strong_model_id": "cloud:gemini"},
            "strict",
        )
        self.assertIsNone(mid)

        with tempfile.TemporaryDirectory() as td:
            ms = MemoryStore(Path(td) / "mem2.db")
            try:
                cr = CommandRouter(memory=ms)
                self.assertEqual(cr.route("記住我鍾意簡短回答")["kind"], "whitelist")
                self.assertEqual(cr.route("刪除 C:\\x")["kind"], "confirm_required")
                orig_vk = quick_actions.send_vk
                quick_actions.send_vk = lambda vk, repeat=1: None
                try:
                    self.assertEqual(cr.route("大聲啲")["kind"], "whitelist")
                finally:
                    quick_actions.send_vk = orig_vk
            finally:
                ms._conn.close()

    def test_local_time_question_uses_local_clock_instead_of_chat(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            router = CommandRouter(action_log_path=Path(td) / "actions.jsonl")
            result = router.route("而家幾多點")

        self.assertEqual(result["kind"], "whitelist")
        self.assertIn("而家係", result["reply"])

    def test_wake_word_and_audio_gate(self) -> None:
        self.assertTrue(match_wake_word("JARVIS")["matched"])
        self.assertTrue(match_wake_word("開MIC")["matched"])
        self.assertEqual(match_wake_word("開 MIC 今日天氣")["command"], "今日天氣")
        self.assertFalse(match_wake_word("Java 程式點寫")["matched"])
        ok, _ = check_audio_gate([0.0] * 16000, 16000)
        self.assertFalse(ok)

    def test_perf_tracker_and_cron_validation(self) -> None:
        perf_tracker.record("stt", 120, model="SenseVoice")
        s = perf_tracker.summary(10)
        self.assertGreaterEqual(s["stats"]["count"], 1)
        with self.assertRaises(ValueError):
            save_routine({"name": "bad", "cron": "bad cron", "prompt": "hi"})


if __name__ == "__main__":
    unittest.main()
