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

from myjarvis.jarvis_desktop import auto_route, outcomes, perf_tracker, quick_actions
from myjarvis.jarvis_desktop.action_log_store import append_action_log, prune_action_log
from myjarvis.jarvis_desktop.check import _check_cloud_dns
from myjarvis.jarvis_desktop.command_router import CommandRouter
from myjarvis.jarvis_desktop.dev_workspace import read_git_workspace
from myjarvis.jarvis_desktop.dpapi import PREFIX as DPAPI_PREFIX, protect_str, unprotect_str
from myjarvis.jarvis_desktop.memory_store import MemoryStore
from myjarvis.jarvis_desktop.privacy import redact_text
from myjarvis.jarvis_desktop.routines import save_routine
from myjarvis.jarvis_desktop.security import SESSION_TOKEN, verify_local_request
from myjarvis.jarvis_desktop.wake_word import check_audio_gate, match_wake_word


def _make_request(method: str, path: str, headers: dict[str, str] | None = None) -> Request:
    raw_headers = [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in (headers or {}).items()]
    scope = {"type": "http", "method": method, "path": path, "headers": raw_headers}
    return Request(scope)


class JarvisCoreTests(unittest.TestCase):
    def test_optional_cloud_dns_diagnostic(self) -> None:
        with patch("myjarvis.jarvis_desktop.check.socket.getaddrinfo", return_value=[("ok",)]):
            self.assertTrue(_check_cloud_dns()[0])
        with patch("myjarvis.jarvis_desktop.check.socket.getaddrinfo", side_effect=OSError("offline")):
            ok, detail = _check_cloud_dns()
            self.assertFalse(ok)
            self.assertIn("DNS", detail)

    def test_git_workspace_is_read_only_and_structures_status(self) -> None:
        outputs = [
            subprocess.CompletedProcess([], 0, "## feature/test\n M README.md\n?? new.txt\n", ""),
            subprocess.CompletedProcess([], 0, "diff --git a/README.md b/README.md\n+hello\n", ""),
            subprocess.CompletedProcess([], 0, "abc123 update docs\n", ""),
        ]
        with patch("myjarvis.jarvis_desktop.dev_workspace.subprocess.run", side_effect=outputs) as run:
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
        self.assertTrue(match_wake_word("啟動")["matched"])
        self.assertEqual(match_wake_word("我想問 今日天氣")["command"], "今日天氣")
        self.assertTrue(match_wake_word("開咪")["matched"])
        self.assertEqual(match_wake_word("開麥 今晚要開燈")["command"], "今晚要開燈")
        self.assertFalse(match_wake_word("開MIC")["matched"])
        self.assertFalse(match_wake_word("Java 程式點寫")["matched"])
        ok, _ = check_audio_gate([0.0] * 16000, 16000)
        self.assertFalse(ok)

    def test_perf_tracker_and_cron_validation(self) -> None:
        perf_tracker.record("stt", 120, model="SenseVoice")
        s = perf_tracker.summary(10)
        self.assertGreaterEqual(s["stats"]["count"], 1)
        with self.assertRaises(ValueError):
            save_routine({"name": "bad", "cron": "bad cron", "prompt": "hi"})

    def test_websocket_origin_validation(self) -> None:
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from starlette.websockets import WebSocketDisconnect
        from myjarvis.jarvis_desktop.router import router

        app = FastAPI()
        app.include_router(router)
        client = TestClient(app)

        with self.assertRaises(WebSocketDisconnect):
            with client.websocket_connect(
                "/api/jarvis/web-bridge/ws",
                headers={"origin": "https://evil.example"},
            ):
                pass

        with client.websocket_connect(
            "/api/jarvis/web-bridge/ws",
            headers={"origin": "chrome-extension://" + "a" * 32},
        ) as ws:
            ws.send_json({"type": "heartbeat", "tabs": []})
            ack = ws.receive_json()
            self.assertTrue(ack["ok"])

    def test_privacy_guard_on_prepare_chat_context(self) -> None:
        from myjarvis.jarvis_desktop import router as jarvis_router

        models_info = {"models": [], "active_model": {"id": "loc:1", "source": "locmodel"}}

        with patch.object(jarvis_router, "load_state", return_value={"web_search_enabled": True}), \
             patch.object(jarvis_router, "get_privacy_mode", return_value="strict"), \
             patch.object(jarvis_router, "search_web_detailed") as mock_search:
            content, *_ = asyncio.run(jarvis_router._prepare_chat_context("今日香港新聞", models_info))
            self.assertEqual(content, "今日香港新聞")
            mock_search.assert_not_called()

        with patch.object(jarvis_router, "load_state", return_value={"web_search_enabled": True}), \
             patch.object(jarvis_router, "get_privacy_mode", return_value="guarded"), \
             patch.object(jarvis_router, "search_web_detailed", return_value=[]) as mock_search:
            asyncio.run(jarvis_router._prepare_chat_context("查下 sk-abcdefghijklmnopqrstuv 嘅新聞", models_info))
            mock_search.assert_called_once()
            called_query = mock_search.call_args.args[0]
            self.assertNotIn("sk-abcdefghijklmnopqrstuv", called_query)

    def test_outcomes_rejects_path_traversal_and_memory_dedup_like_escape(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            om = outcomes.OutcomeManager(Path(td) / "journal")
            with self.assertRaises(ValueError):
                om.get_plan("../evil")

            ms = MemoryStore(Path(td) / "mem.db")
            try:
                first = ms.add("100% 本地運行")
                second = ms.add("100% 本地運行")
                self.assertEqual(first["id"], second["id"])
                self.assertEqual(ms.count(), 1)
                ms.add("200abc 測試")
                self.assertEqual(ms.forget_matching("100%"), 1)
                self.assertEqual(ms.count(), 1)
            finally:
                ms.close()

    def test_prune_cloud_log_atomic(self) -> None:
        from myjarvis.jarvis_desktop import privacy

        with tempfile.TemporaryDirectory() as td:
            log_path = Path(td) / "cloud_calls.jsonl"
            log_path.write_text(
                '{"ts": "2020-01-01 00:00:00", "provider": "old"}\n'
                '{"ts": "2026-12-01 00:00:00", "provider": "new"}\n',
                encoding="utf-8",
            )
            with patch.object(privacy, "CLOUD_LOG_PATH", log_path):
                pruned = privacy.prune_cloud_log("2025-01-01 00:00:00")
                self.assertEqual(pruned, 1)
                remaining = privacy.read_cloud_log(10)
                self.assertEqual(len(remaining), 1)
                self.assertEqual(remaining[0]["provider"], "new")

    def test_conversation_store_lifecycle_and_export(self) -> None:
        from myjarvis.jarvis_desktop.conversation_store import ConversationStore

        with tempfile.TemporaryDirectory() as td:
            cs = ConversationStore(Path(td) / "conv.db")
            try:
                created = cs.create_conversation()
                cid = created["id"]
                cs.append_message(cid, role="user", text="今日香港天氣點樣")
                cs.append_message(cid, role="assistant", text="今日天晴。", model="gemini")
                conv = cs.get_conversation(cid)
                self.assertIsNotNone(conv)
                self.assertEqual(conv["title"], "今日香港天氣點樣")
                self.assertEqual(len(conv["messages"]), 2)
                cs.rename_conversation(cid, "天氣查詢")
                listed = cs.list_conversations()
                self.assertEqual(listed[0]["title"], "天氣查詢")
                md = cs.export_markdown(cid)
                self.assertIn("# 天氣查詢", md or "")
                self.assertTrue(cs.delete_conversation(cid))
                self.assertIsNone(cs.get_conversation(cid))
            finally:
                cs.close()

    def test_knowledge_store_permissions_index_and_cjk_search(self) -> None:
        from myjarvis.jarvis_desktop import knowledge_store

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            docs = root / "notes"
            docs.mkdir()
            (docs / "guide.md").write_text("# 廣東話指南\nMyJarvis 支援完全離線知識庫檢索。", encoding="utf-8")
            (docs / "app.py").write_text("def hello():\n    return 'openjarvis_fts5'\n", encoding="utf-8")

            ks = knowledge_store.KnowledgeStore(root / "kb.db")
            try:
                with patch.object(knowledge_store, "check_access", return_value=(False, "denied")):
                    with self.assertRaises(PermissionError):
                        ks.index_folder(str(docs))

                with patch.object(knowledge_store, "check_access", return_value=(True, "ok")):
                    res = ks.index_folder(str(docs))
                    self.assertEqual(res["added"], 2)
                    hits_cjk = ks.search("離線知識庫")
                    self.assertGreaterEqual(len(hits_cjk), 1)
                    hits_en = ks.search("openjarvis_fts5")
                    self.assertGreaterEqual(len(hits_en), 1)
                    block = ks.prompt_block("離線知識庫")
                    self.assertIn("guide.md", block)
                    self.assertEqual(ks.remove_source(str(docs)), 1)
            finally:
                ks.close()

    def test_streaming_hk_converter_preserves_code_blocks(self) -> None:
        import opencc
        from myjarvis.jarvis_desktop.model_manager import StreamingHKConverter

        conv = StreamingHKConverter(opencc.OpenCC("s2hk"), strip_name="Alice")
        chunks = [
            "你好 Alice，",
            "这是一个测试。\n",
            "``",
            "`python\nprint('软件开发')\n``",
            "`\n谢谢！",
        ]
        out = "".join(conv.feed(c) for c in chunks) + conv.flush()
        self.assertFalse(out.startswith("你好 Alice"))
        self.assertIn("這是一個測試", out)
        self.assertIn("print('软件开发')", out)
        self.assertIn("謝謝", out)

    def test_gemini_true_sse_streaming_and_multimodal_redaction(self) -> None:
        from myjarvis.jarvis_desktop import cloud_models, privacy

        msgs = [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "幫我睇下呢張圖，key=sk-abcdefghijklmnopqrstuv"},
                    {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
                ],
            }
        ]
        redacted, cnt = privacy.redact_messages(msgs)
        self.assertGreaterEqual(cnt, 1)
        self.assertNotIn("sk-abcdefghijklmnopqrstuv", redacted[0]["content"][0]["text"])
        self.assertEqual(redacted[0]["content"][1]["image_url"]["url"], "data:image/png;base64,AAAA")

        sse_lines = [
            'data: {"event_type":"step.start","step":{"type":"thought"}}',
            'data: {"event_type":"step.delta","delta":{"type":"text","text":"今日"}}',
            'data: {"event_type":"step.delta","delta":{"type":"text","text":"天晴。"}}',
            'data: {"event_type":"interaction.completed"}',
        ]

        class _FakeResp:
            status_code = 200

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def aiter_lines(self):
                for ln in sse_lines:
                    yield ln

        class _FakeClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            def stream(self, *args, **kwargs):
                return _FakeResp()

        async def _collect() -> str:
            with patch.object(cloud_models.httpx, "AsyncClient", _FakeClient):
                parts = [c async for c in cloud_models._stream_gemini_interactions("k", "gemini-3.5-flash-lite", msgs)]
                return "".join(parts)

        self.assertEqual(asyncio.run(_collect()), "今日天晴。")

    def test_modular_router_mounts_and_mmproj_vision_flag(self) -> None:
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from myjarvis.jarvis_desktop.model_manager import ModelManager
        from myjarvis.jarvis_desktop.router import router

        with tempfile.TemporaryDirectory() as td:
            mdir = Path(td)
            gguf = mdir / "qwen-vl.gguf"
            mmproj = mdir / "mmproj-qwen-vl.gguf"
            gguf.write_bytes(b"0" * (51 * 1024 * 1024))
            mmproj.write_bytes(b"0" * 1024)
            mm = ModelManager({"locmodel": {"models_dir": str(mdir)}})
            items = mm._scan_locmodel_ggufs(mdir)
            self.assertEqual(len(items), 1)
            self.assertTrue(items[0]["supports_vision"])

        app = FastAPI()
        app.include_router(router)
        client = TestClient(app)
        self.assertEqual(client.get("/api/jarvis/conversations").status_code, 200)
        self.assertEqual(client.get("/api/jarvis/knowledge/sources").status_code, 200)
        st_resp = client.get("/api/jarvis/state")
        self.assertEqual(st_resp.status_code, 200)
        self.assertIn("user", st_resp.json())
        self.assertIn("chrome_bridge_dir", st_resp.json())


if __name__ == "__main__":
    unittest.main()
