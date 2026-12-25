from __future__ import annotations

import asyncio
import unittest
from pathlib import Path
from unittest import mock

from myjarvis.jarvis_desktop.local_tool_loop import (
    is_qwen3_model,
    run_local_tool_loop,
    select_top_k_skills,
    strip_thinking_blocks,
)
from myjarvis.jarvis_desktop.model_manager import ModelManager


class _FakeSkillsRuntime:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    def list_skills(self) -> list[dict]:
        return [
            {
                "name": "local-gpu-status",
                "description": "Inspect GPU and VRAM status.",
                "tags": ["offline", "system", "gpu"],
                "offline_ready": True,
                "safety_level": "read_only",
                "input_schema": {"type": "object", "properties": {}},
            },
            {
                "name": "mapbible-biome-kit",
                "description": "Build a themed MapBible biome prop kit .glb.",
                "tags": ["offline", "3d", "mapbible", "biome"],
                "offline_ready": True,
                "safety_level": "reversible",
                "input_schema": {
                    "type": "object",
                    "properties": {"biome": {"type": "string"}},
                },
            },
            {
                "name": "mapbible-staging-export",
                "description": "Promote staging map bundle into target directory.",
                "tags": ["offline", "3d", "mapbible", "export"],
                "offline_ready": True,
                "safety_level": "approval_gated",
                "input_schema": {
                    "type": "object",
                    "properties": {"manifest_path": {"type": "string"}, "target_dir": {"type": "string"}},
                },
            },
        ]

    def run_skill(self, name: str, inputs: dict | None = None, **kwargs: object) -> dict:
        self.calls.append((name, dict(inputs or {})))
        return {
            "ok": True,
            "skill": name,
            "content": f"executed {name}",
            "structured": {"vram_used_mib": 2400},
            "elapsed_ms": 12,
        }


class _FakeModels:
    def __init__(self, responses: list[dict], *, model_name: str = "Qwen3-4B-Q4_K_M") -> None:
        self._active_model = {"id": f"locmodel:{model_name}.gguf", "name": model_name, "source": "locmodel"}
        self._responses = list(responses)
        self.calls: list[dict] = []

    async def chat_completion(self, messages: list[dict], **kwargs: object) -> dict:
        self.calls.append({"messages": messages, **kwargs})
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class LocalToolLoopTests(unittest.TestCase):
    def test_helpers_qwen3_and_strip_think(self) -> None:
        self.assertTrue(is_qwen3_model({"name": "Qwen3-4B-Q4_K_M", "id": "locmodel:qwen3.gguf"}))
        self.assertFalse(is_qwen3_model({"name": "gemma-4-12b-it", "id": "locmodel:gemma4.gguf"}))
        self.assertEqual(strip_thinking_blocks("<think>internal</think>你好！"), "你好！")
        self.assertEqual(strip_thinking_blocks("<think>unclosed"), "")

    def test_select_top_k_skills_shortlists_relevant_and_skips_casual(self) -> None:
        rt = _FakeSkillsRuntime()
        skills = rt.list_skills()
        self.assertEqual(select_top_k_skills("今日天氣好唔好？", skills, k=6), [])
        gpu_hits = select_top_k_skills("幫我睇下而家 GPU VRAM 用咗幾多", skills, k=6)
        self.assertTrue(any(s["name"] == "local-gpu-status" for s in gpu_hits))
        map_hits = select_top_k_skills("整一個 cyber biome 3d kit", skills, k=6)
        self.assertTrue(any(s["name"] == "mapbible-biome-kit" for s in map_hits))

    def test_run_local_tool_loop_executes_tool_and_injects_no_think(self) -> None:
        rt = _FakeSkillsRuntime()
        models = _FakeModels(
            [
                {
                    "model_name": "Qwen3-4B-Q4_K_M",
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": None,
                                "tool_calls": [
                                    {"id": "c1", "function": {"name": "local_gpu_status", "arguments": "{}"}}
                                ],
                            }
                        }
                    ],
                },
                {
                    "model_name": "Qwen3-4B-Q4_K_M",
                    "choices": [{"message": {"role": "assistant", "content": "<think>ok</think>GPU 用咗 2400 MiB。"}}],
                },
            ]
        )
        res = asyncio.run(
            run_local_tool_loop(
                "幫我檢查 GPU VRAM 狀態",
                [],
                models=models,
                skills_runtime=rt,
                cfg={"locmodel": {"tool_top_k": 6, "qwen_fast_no_think": True, "fast_direct_reply": False}},
            )
        )
        self.assertEqual(res["kind"], "chat")
        self.assertTrue(res["used_tools"])
        self.assertEqual(res["reply"], "GPU 用咗 2400 MiB。")
        self.assertEqual(rt.calls, [("local-gpu-status", {})])
        self.assertIn("/no_think", models.calls[0]["messages"][1]["content"])

    def test_approval_gated_skill_pauses_for_confirmation(self) -> None:
        rt = _FakeSkillsRuntime()
        models = _FakeModels(
            [
                {
                    "model_name": "gemma-4-12b-it",
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": "",
                                "tool_calls": [
                                    {
                                        "id": "c1",
                                        "function": {
                                            "name": "mapbible_staging_export",
                                            "arguments": '{"manifest_path": "a.json", "target_dir": "C:/out"}',
                                        },
                                    }
                                ],
                            }
                        }
                    ],
                }
            ],
            model_name="gemma-4-12b-it",
        )
        res = asyncio.run(
            run_local_tool_loop(
                "匯出 mapbible-staging-export 到 C:/out",
                [],
                models=models,
                skills_runtime=rt,
                cfg={"locmodel": {"tool_top_k": 6}},
            )
        )
        self.assertEqual(res["kind"], "confirm_required")
        self.assertEqual(res["pending_skill"]["skill"], "mapbible-staging-export")
        self.assertEqual(rt.calls, [])

    def test_fallback_when_server_rejects_tools(self) -> None:
        rt = _FakeSkillsRuntime()
        models = _FakeModels([RuntimeError("HTTP 400: jinja not enabled")])
        res = asyncio.run(
            run_local_tool_loop(
                "檢查 GPU VRAM",
                [],
                models=models,
                skills_runtime=rt,
                cfg={"locmodel": {"tool_top_k": 6}},
            )
        )
        self.assertEqual(res["kind"], "fallback")

    def test_model_manager_passes_jinja_and_ctx_size(self) -> None:
        mm = ModelManager({"locmodel": {"ctx_size": 8192, "jinja": True, "llama_server_port": 18686}})
        fake_proc = mock.MagicMock()
        fake_proc.poll.return_value = None
        fake_resp = mock.MagicMock(status_code=200)
        with (
            mock.patch.object(mm, "list_models", return_value={"models": [{"id": "locmodel:q.gguf", "name": "q", "source": "locmodel", "status": "downloaded", "path": "E:/AI-Models/q.gguf"}]}),
            mock.patch.object(mm, "_locmodel_paths", return_value=(Path("E:/AI-Models"), Path("C:/llama-server.exe"))),
            mock.patch("pathlib.Path.is_file", return_value=True),
            mock.patch("myjarvis.jarvis_desktop.model_manager._port_in_use", return_value=False),
            mock.patch("myjarvis.jarvis_desktop.model_manager.save_state"),
            mock.patch("httpx.get", return_value=fake_resp),
            mock.patch("subprocess.Popen", return_value=fake_proc) as popen_mock,
        ):
            mm._load_model_unlocked("locmodel:q.gguf")
            cmd = popen_mock.call_args[0][0]
            self.assertIn("--jinja", cmd)
            idx = cmd.index("-c")
            self.assertEqual(cmd[idx + 1], "8192")

    def test_cloud_gemini_tool_calling_endpoint_and_override(self) -> None:
        from myjarvis.jarvis_desktop.cloud_models import chat_with_cloud_provider_tools

        fake_resp = mock.MagicMock(status_code=200)
        fake_resp.json.return_value = {
            "choices": [{"message": {"role": "assistant", "content": "ok", "tool_calls": []}}]
        }
        fake_client = mock.AsyncMock()
        fake_client.post.return_value = fake_resp
        fake_client.aclose = mock.AsyncMock()

        with (
            mock.patch("myjarvis.jarvis_desktop.cloud_models._read_keys_file", return_value={"GEMINI_API_KEY": "test-key"}),
            mock.patch("httpx.AsyncClient", return_value=fake_client),
        ):
            out = asyncio.run(
                chat_with_cloud_provider_tools(
                    "cloud:gemini",
                    [{"role": "user", "content": "hi"}],
                    [{"type": "function", "function": {"name": "local_gpu_status", "parameters": {"type": "object"}}}],
                )
            )
            self.assertEqual(out["choices"][0]["message"]["content"], "ok")
            called_url = fake_client.post.call_args[0][0]
            self.assertEqual(called_url, "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions")

        rt = _FakeSkillsRuntime()
        models = _FakeModels(
            [{"model_name": "Google Gemini API", "choices": [{"message": {"role": "assistant", "content": "Gemini 完成。"}}]}]
        )
        res = asyncio.run(
            run_local_tool_loop(
                "幫我檢查 GPU VRAM",
                [],
                models=models,
                skills_runtime=rt,
                cfg={"locmodel": {"tool_top_k": 6}},
                override_model_id="cloud:gemini",
                local_only=False,
            )
        )
        self.assertEqual(res["kind"], "chat")
        self.assertEqual(models.calls[0]["override_model_id"], "cloud:gemini")
        self.assertNotIn("/no_think", models.calls[0]["messages"][1]["content"])

    def test_cache_reuse_flag_and_http_client_pooling(self) -> None:
        from myjarvis.jarvis_desktop.cloud_models import _get_cloud_http_client
        from myjarvis.jarvis_desktop.model_manager import _get_local_http_client

        mm = ModelManager({"locmodel": {"ctx_size": 8192, "jinja": True, "cache_reuse": 256, "llama_server_port": 18687}})
        fake_proc = mock.MagicMock()
        fake_proc.poll.return_value = None
        fake_resp = mock.MagicMock(status_code=200)
        with (
            mock.patch.object(mm, "list_models", return_value={"models": [{"id": "locmodel:q.gguf", "name": "q", "source": "locmodel", "status": "downloaded", "path": "E:/AI-Models/q.gguf"}]}),
            mock.patch.object(mm, "_locmodel_paths", return_value=(Path("E:/AI-Models"), Path("C:/llama-server.exe"))),
            mock.patch("pathlib.Path.is_file", return_value=True),
            mock.patch("myjarvis.jarvis_desktop.model_manager._port_in_use", return_value=False),
            mock.patch("myjarvis.jarvis_desktop.model_manager.save_state"),
            mock.patch("httpx.get", return_value=fake_resp),
            mock.patch("subprocess.Popen", return_value=fake_proc) as popen_mock,
        ):
            mm._load_model_unlocked("locmodel:q.gguf")
            cmd = popen_mock.call_args[0][0]
            self.assertIn("--cache-reuse", cmd)
            self.assertEqual(cmd[cmd.index("--cache-reuse") + 1], "256")

        async def _check_pool() -> None:
            c1, sc1 = _get_cloud_http_client()
            c2, sc2 = _get_cloud_http_client()
            self.assertIs(c1, c2)
            self.assertFalse(sc1 or sc2)
            l1, sl1 = _get_local_http_client()
            l2, sl2 = _get_local_http_client()
            self.assertIs(l1, l2)
            self.assertFalse(sl1 or sl2)
            await c1.aclose()
            await l1.aclose()

        asyncio.run(_check_pool())

    def test_stream_local_tool_loop_streams_final_summary(self) -> None:
        from myjarvis.jarvis_desktop.local_tool_loop import stream_local_tool_loop

        class _StreamModels(_FakeModels):
            async def stream_chat_completion(self, messages: list[dict], **kwargs: object):
                yield {"type": "delta", "text": "GPU "}
                yield {"type": "delta", "text": "使用中 2400 MiB。"}
                yield {"type": "meta", "model_name": "Qwen3-4B-Q4_K_M"}

        rt = _FakeSkillsRuntime()
        models = _StreamModels(
            [
                {
                    "model_name": "Qwen3-4B-Q4_K_M",
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": None,
                                "tool_calls": [{"id": "c1", "function": {"name": "local_gpu_status", "arguments": "{}"}}],
                            }
                        }
                    ],
                }
            ]
        )

        async def _collect() -> list[dict]:
            events: list[dict] = []
            async for ev in stream_local_tool_loop(
                "幫我檢查 GPU VRAM",
                [],
                models=models,
                skills_runtime=rt,
                cfg={"locmodel": {"tool_top_k": 6, "fast_direct_reply": False}},
            ):
                events.append(ev)
            return events

        evs = asyncio.run(_collect())
        deltas = [e["text"] for e in evs if e.get("type") == "delta"]
        self.assertEqual(deltas, ["GPU ", "使用中 2400 MiB。"])
        comp = [e for e in evs if e.get("type") == "complete"][-1]
        self.assertEqual(comp["reply"], "GPU 使用中 2400 MiB。")
        self.assertEqual(len(comp["tool_trace"]), 1)

    def test_auto_route_defaults_to_qwen3_4b_and_gemini_and_parallel_tools(self) -> None:
        from myjarvis.jarvis_desktop import auto_route
        from myjarvis.jarvis_desktop.config import load_config

        cfg = load_config()
        listing = {
            "active_model": {"id": "locmodel:image/common/Qwen3-4B-Instruct-2507-Q4_K_M.gguf"},
            "models": [
                {"id": "locmodel:image/common/Qwen3-4B-Instruct-2507-Q4_K_M.gguf", "status": "running"},
                {"id": "cloud:gemini", "status": "downloaded"},
            ],
        }
        fast_id, _ = auto_route.pick_model("檢查 GPU", listing, {}, "guarded", cfg=cfg)
        self.assertIsNone(fast_id)
        strong_id, _ = auto_route.pick_model("詳細分析呢個系統架構", listing, {}, "guarded", cfg=cfg)
        self.assertEqual(strong_id, "cloud:gemini")
        strict_id, _ = auto_route.pick_model("詳細分析呢個系統架構", listing, {}, "strict", cfg=cfg)
        self.assertIsNone(strict_id)

        rt = _FakeSkillsRuntime()
        models = _FakeModels(
            [
                {
                    "model_name": "Qwen3-4B-Q4_K_M",
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": None,
                                "tool_calls": [
                                    {"id": "c1", "function": {"name": "local_gpu_status", "arguments": "{}"}},
                                    {"id": "c2", "function": {"name": "mapbible_biome_kit", "arguments": '{"biome": "cyber"}'}},
                                ],
                            }
                        }
                    ],
                },
                {
                    "model_name": "Qwen3-4B-Q4_K_M",
                    "choices": [{"message": {"role": "assistant", "content": "兩個工具都已完成。"}}],
                },
            ]
        )
        res = asyncio.run(
            run_local_tool_loop(
                "同時檢查 GPU 同整 cyber biome kit",
                [],
                models=models,
                skills_runtime=rt,
                cfg=cfg,
            )
        )
        self.assertEqual(res["kind"], "chat")
        self.assertEqual([t["skill"] for t in res["tool_trace"]], ["local-gpu-status", "mapbible-biome-kit"])

    def test_compact_tool_payload_and_kv_prefix_preservation(self) -> None:
        from myjarvis.jarvis_desktop.local_tool_loop import _compact_tool_payload, stream_local_tool_loop

        huge = {"ok": True, "content": "x" * 2000, "structured": {"gpu_name": "RTX 3060", "big_blob": "y" * 5000}}
        compact = _compact_tool_payload("local-gpu-status", huge, max_chars=650)
        self.assertLessEqual(len(compact), 650)
        self.assertIn("RTX 3060", compact)
        self.assertNotIn("big_blob", compact)

        class _CheckModels(_FakeModels):
            def __init__(self, responses):
                super().__init__(responses)
                self.stream_kwargs: dict = {}

            async def stream_chat_completion(self, messages: list[dict], **kwargs: object):
                self.stream_kwargs = dict(kwargs)
                yield {"type": "delta", "text": "完成。"}

        rt = _FakeSkillsRuntime()
        models = _CheckModels(
            [
                {
                    "model_name": "Qwen3-4B-Q4_K_M",
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": None,
                                "tool_calls": [{"id": "c1", "function": {"name": "local_gpu_status", "arguments": "{}"}}],
                            }
                        }
                    ],
                }
            ]
        )

        async def _run():
            return [
                ev
                async for ev in stream_local_tool_loop(
                    "檢查 GPU VRAM", [], models=models, skills_runtime=rt, cfg={"locmodel": {"tool_top_k": 6, "fast_direct_reply": False}}
                )
            ]

        asyncio.run(_run())
        self.assertEqual(models.calls[0]["max_tokens"], 256)
        self.assertEqual(models.stream_kwargs["tool_choice"], "none")
        self.assertTrue(models.stream_kwargs["tools"])

    def test_capability_refusal_rescues_with_local_image_skill(self) -> None:
        from myjarvis.jarvis_desktop.local_tool_loop import looks_like_capability_refusal, stream_local_tool_loop

        class _ImgSkillsRuntime(_FakeSkillsRuntime):
            def list_skills(self) -> list[dict]:
                return super().list_skills() + [
                    {
                        "name": "local-image-create",
                        "description": "Generate concept art or photos offline using LocModel sd-cli.exe.",
                        "tags": ["offline", "media", "image", "locmodel"],
                        "offline_ready": True,
                        "safety_level": "reversible",
                        "input_schema": {
                            "type": "object",
                            "properties": {
                                "prompt": {"type": "string"},
                                "preset": {"type": "string", "default": "concept_art"},
                            },
                        },
                    }
                ]

        rt = _ImgSkillsRuntime()
        query = "生成一張香港日落黃昏的城市照片"
        hits = select_top_k_skills(query, rt.list_skills(), k=6, local_only=True)
        self.assertTrue(any(s["name"] == "local-image-create" for s in hits))

        refusal = "我作為文字同數據助理，暫時直接生成唔到圖片檔案比你，不過你可以去 Getty Images 搵。"
        self.assertTrue(looks_like_capability_refusal(refusal))

        models = _FakeModels(
            [{"model_name": "Google Gemini API", "choices": [{"message": {"role": "assistant", "content": refusal}}]}]
        )

        async def _collect():
            return [
                ev
                async for ev in stream_local_tool_loop(
                    query, [], models=models, skills_runtime=rt, cfg={"locmodel": {"tool_top_k": 6}},
                    override_model_id="cloud:gemini", local_only=False,
                )
            ]

        evs = asyncio.run(_collect())
        comp = [e for e in evs if e.get("type") == "complete"][-1]
        self.assertIn("local-image-create", comp["reply"])
        self.assertEqual(rt.calls[0][0], "local-image-create")
        self.assertEqual(rt.calls[0][1]["preset"], "photo_realistic")

    def test_extract_tool_visual_and_media_file_endpoint(self) -> None:
        from fastapi import HTTPException
        from myjarvis.jarvis_desktop.local_tool_loop import extract_tool_visual
        from myjarvis.jarvis_desktop.router import serve_jarvis_media_file

        v_glb = extract_tool_visual(
            [{"ok": True, "skill": "blender-glb-export", "structured": {"glb_path": "C:/x/a.glb", "engine": "rust"}}]
        )
        self.assertIsNotNone(v_glb)
        self.assertEqual(v_glb["kind"], "model3d")
        self.assertIn("blender-glb-export", v_glb["title"])

        v_img = extract_tool_visual(
            [{"ok": True, "skill": "local-image-create", "structured": {"image_path": "C:/x/a.png"}}]
        )
        self.assertIsNotNone(v_img)
        self.assertEqual(v_img["kind"], "image")

        with self.assertRaises(HTTPException) as ctx:
            serve_jarvis_media_file("C:/Windows/System32/drivers/etc/hosts")
        self.assertEqual(ctx.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()
