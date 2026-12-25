from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from myjarvis.jarvis_desktop.dataset_curator import record_chat_feedback
from myjarvis.jarvis_desktop.local_tool_loop import select_top_k_skills, stream_local_tool_loop
from myjarvis.jarvis_desktop.local_video_and_lora import create_local_storyboard_chain
from myjarvis.jarvis_desktop.mapbible_skills import assemble_mapbible_scene, create_game_map
from myjarvis.jarvis_desktop.screen_inspect_skill import capture_screen_snapshot
from myjarvis.jarvis_desktop.skill_selector import audit_installed_skills
from myjarvis.jarvis_desktop.skills_runtime import MyJarvisSkillRuntime


class Phase234LevelUpTests(unittest.TestCase):
    def test_bm25_cantonese_synonyms_and_skill_audit(self) -> None:
        rt = MyJarvisSkillRuntime()
        all_skills = rt.list_skills()
        self.assertTrue(any(s["name"] == "local-gpu-status" for s in select_top_k_skills("張顯卡熱唔熱", all_skills, k=6)))
        self.assertTrue(any(s["name"] == "local-screen-inspect" for s in select_top_k_skills("睇我個芒發生咩事", all_skills, k=6)))
        self.assertTrue(any(s["name"] == "mapbible-scene-assemble" for s in select_top_k_skills("幫我拼裝 mapbible 場景", all_skills, k=6)))
        self.assertTrue(any(s["name"] == "local-storyboard-chain" for s in select_top_k_skills("整一個 3 鏡分鏡故事板", all_skills, k=6)))

        audit = audit_installed_skills()
        for name in ("local-screen-inspect", "mapbible-scene-assemble", "local-storyboard-chain"):
            item = next((i for i in audit["items"] if i["name"] == name), None)
            self.assertIsNotNone(item, name)
            self.assertTrue(item["ok"], item)

    def test_fast_direct_reply_skips_second_llm_call(self) -> None:
        class _FakeModels:
            def __init__(self) -> None:
                self._active_model = {"id": "locmodel:qwen3.gguf", "name": "Qwen3-4B", "source": "locmodel"}
                self.chat_calls = 0
                self.stream_calls = 0

            async def chat_completion(self, messages: list[dict], **kwargs: object) -> dict:
                self.chat_calls += 1
                return {
                    "model_name": "Qwen3-4B",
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

            async def stream_chat_completion(self, messages: list[dict], **kwargs: object):
                self.stream_calls += 1
                yield {"type": "delta", "text": "should not be called"}

        class _FakeRT:
            def list_skills(self) -> list[dict]:
                return [
                    {
                        "name": "local-gpu-status",
                        "description": "Inspect GPU and VRAM",
                        "tags": ["offline", "system", "gpu"],
                        "offline_ready": True,
                        "safety_level": "read_only",
                        "input_schema": {"type": "object", "properties": {}},
                    }
                ]

            def run_skill(self, name: str, inputs: dict | None = None, **kwargs: object) -> dict:
                return {"ok": True, "skill": name, "content": "GPU: RTX 3060 | VRAM: 2400/12288 MiB", "structured": {"vram_used_mib": 2400}}

        models = _FakeModels()
        rt = _FakeRT()
        evs = asyncio.run(
            self._collect_stream(
                stream_local_tool_loop(
                    "檢查 GPU VRAM", [], models=models, skills_runtime=rt, cfg={"locmodel": {"fast_direct_reply": True}}
                )
            )
        )
        self.assertEqual(models.chat_calls, 1)
        self.assertEqual(models.stream_calls, 0)
        comp = [e for e in evs if e.get("type") == "complete"][-1]
        self.assertIn("RTX 3060", comp["reply"])

    @staticmethod
    async def _collect_stream(gen):
        return [ev async for ev in gen]

    def test_screen_inspect_storyboard_scene_assemble_and_feedback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_img = mock.MagicMock()
            fake_img.size = (64, 48)
            fake_img.save.side_effect = lambda p, format="PNG": Path(p).write_bytes(b"\x89PNG\r\n\x1a\nfake")
            fake_pil = mock.MagicMock()
            fake_pil.ImageGrab.grab.return_value = fake_img
            with mock.patch.dict("sys.modules", {"PIL": fake_pil, "PIL.ImageGrab": fake_pil.ImageGrab}):
                snap = capture_screen_snapshot(output_dir=root / "screens", note="test")
            self.assertTrue(snap["ok"], snap)
            self.assertTrue(Path(snap["image_path"]).is_file())
            self.assertTrue(snap["data_url"].startswith("data:image/png;base64,"))

            sb = create_local_storyboard_chain(
                {"prompt": "hong kong neon street", "shots": 3, "dry_run": True},
                managed_root=root / "sb",
            )
            self.assertTrue(sb["ok"], sb)
            self.assertEqual(len(sb["shots"]), 3)
            self.assertTrue(Path(sb["manifest_path"]).is_file())

            m_res = create_game_map(
                {"map_id": "asm_map_01", "biome": "cyber", "render_previews": False, "backend": "rust"},
                managed_root=root / "maps",
            )
            self.assertTrue(m_res["ok"], m_res)
            asm = assemble_mapbible_scene(
                {"map_manifest_path": m_res["manifest_path"], "scene_name": "asm_scene_01"},
                managed_root=root / "assembled",
            )
            self.assertTrue(asm["ok"], asm)
            self.assertGreaterEqual(asm["placement_count"], 1)
            self.assertTrue(Path(asm["manifest_path"]).is_file())

            fb_path = root / "feedback.jsonl"
            fb = record_chat_feedback(
                "down",
                "my key is sk-12345678901234567890",
                "reply text",
                model="Qwen3-4B",
                dataset_path=fb_path,
            )
            self.assertTrue(fb["ok"])
            line = json.loads(fb_path.read_text(encoding="utf-8").strip())
            self.assertEqual(line["rating"], "down")
            self.assertNotIn("sk-12345678901234567890", line["input"])


if __name__ == "__main__":
    unittest.main()
