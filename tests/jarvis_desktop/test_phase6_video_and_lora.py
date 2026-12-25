from __future__ import annotations

import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from myjarvis.jarvis_desktop.gpu_lease import GpuLeaseManager
from myjarvis.jarvis_desktop.local_media_skill import PNG_SIGNATURE, resolve_sd_model_args
from myjarvis.jarvis_desktop.local_video_and_lora import (
    generate_local_video,
    plan_lora_training,
    prepare_lora_dataset,
    run_lora_training,
)
from myjarvis.jarvis_desktop.video_cutting_skill import find_ffmpeg_binary


def _make_png(path: Path, w: int = 64, h: int = 64, extra: bytes = b"1") -> None:
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    path.write_bytes(PNG_SIGNATURE + struct.pack(">I", len(ihdr)) + b"IHDR" + ihdr + extra)


class Phase6VideoAndLoraTests(unittest.TestCase):
    def test_resolve_sd_model_args_for_zimage_qwen_and_lora(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "image"
            common = root / "common"
            common.mkdir(parents=True)
            (common / "ae.safetensors").write_bytes(b"0")
            (common / "Qwen3-4B-Instruct-2507-Q4_K_M.gguf").write_bytes(b"0")
            (common / "qwen_image_2.1_vae_bf16.safetensors").write_bytes(b"0")
            (common / "Qwen3VL-8B-Instruct-Q4_K_M.gguf").write_bytes(b"0")
            (common / "mmproj-Qwen3VL-8B-Instruct-F16.gguf").write_bytes(b"0")

            z_args, lora_tag = resolve_sd_model_args(
                root / "z-image-turbo" / "z-image-turbo-Q8_0.gguf",
                root,
                preset="seamless_pbr_texture",
                lora="hero_style.safetensors",
                lora_strength=0.75,
            )
            self.assertIn("--diffusion-model", z_args)
            self.assertIn("--circular", z_args)
            self.assertIn("--lora-model-dir", z_args)
            self.assertEqual(lora_tag, "<lora:hero_style:0.75>")

            q_args, _ = resolve_sd_model_args(
                root / "qwen-image-2.1" / "qwen_image_2.1-Q4_K.gguf",
                root,
            )
            self.assertIn("--llm_vision", q_args)

    def test_generate_local_video_blacklist_and_mocked_wan5b(self) -> None:
        bad = generate_local_video("test", model="wan2.2-a14b")
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["error_code"], "blacklisted_for_12gb_vram")

        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            init_img = d / "init.png"
            _make_png(init_img)
            models_dir = d / "models"
            wan_dir = models_dir / "image" / "wan2.2-ti2v-5b"
            wan_dir.mkdir(parents=True)
            (wan_dir / "Wan2.2-TI2V-5B-Q8_0.gguf").write_bytes(b"wan5b")

            fake_proc = mock.MagicMock()
            fake_proc.poll.return_value = 0
            fake_proc.returncode = 0
            fake_proc.communicate.return_value = ("ok", "")
            captured_cmds: list[list[str]] = []

            def _fake_popen(cmd, **kwargs):
                captured_cmds.append(list(cmd))
                out_idx = cmd.index("-o") + 1
                Path(cmd[out_idx]).write_bytes(b"fake_mp4")
                return fake_proc

            mgr = GpuLeaseManager()
            with mock.patch("myjarvis.jarvis_desktop.local_video_and_lora.find_sd_cli", return_value=Path("sd-cli.exe")), \
                 mock.patch("myjarvis.jarvis_desktop.local_video_and_lora.subprocess.Popen", side_effect=_fake_popen), \
                 mock.patch("myjarvis.jarvis_desktop.local_video_and_lora.probe_video", return_value={"ok": True, "duration_sec": 1.5}):
                res = generate_local_video(
                    "cyberpunk drone flythrough",
                    preset="480p_fast",
                    init_image=str(init_img),
                    output_dir=str(d / "out"),
                    cfg={"locmodel": {"models_dir": str(models_dir)}},
                    gpu_lease=mgr,
                )
            self.assertTrue(res["ok"], res)
            self.assertFalse(mgr.status()["busy"])
            cmd0 = captured_cmds[0]
            self.assertIn("vid_gen", cmd0)
            self.assertIn("--vae-tiling", cmd0)
            self.assertIn("--offload-to-cpu", cmd0)
            self.assertIn("-i", cmd0)

    def test_prepare_lora_dataset_and_train_plan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            src = d / "raw"
            src.mkdir()
            _make_png(src / "img_a.png", 512, 512, b"aaa")
            _make_png(src / "img_dup.png", 512, 512, b"aaa")  # duplicate
            _make_png(src / "img_b.png", 768, 512, b"bbb")
            (src / ".env").write_text("SECRET=123", encoding="utf-8")

            ffmpeg = find_ffmpeg_binary("ffmpeg")
            if ffmpeg:
                subprocess.run(
                    [ffmpeg, "-y", "-f", "lavfi", "-i", "color=c=blue:s=320x240:d=1", str(src / "clip.mp4")],
                    check=True,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )

            ds = prepare_lora_dataset(
                src,
                trigger_word="cyber_hero",
                output_dir=d / "ds_out",
                enforce_permissions=False,
            )
            self.assertTrue(ds["ok"], ds)
            self.assertEqual(ds["duplicates_removed"], 1)
            self.assertEqual(len(ds["skipped_secrets"]), 1)
            self.assertGreaterEqual(ds["item_count"], 2)
            self.assertTrue(Path(ds["summary_path"]).is_file())

            plan = plan_lora_training(ds["dataset_dir"], base_model="wan2.2-ti2v-5b", lora_name="cyber_v1")
            self.assertTrue(plan["ok"], plan)
            self.assertEqual(plan["hyperparameters"]["blocks_to_swap"], 20)

            unapproved = run_lora_training(ds["dataset_dir"], approved=False)
            self.assertEqual(unapproved["status"], "confirm_required")

            no_trainer = run_lora_training(ds["dataset_dir"], approved=True)
            self.assertFalse(no_trainer["ok"])
            self.assertEqual(no_trainer["error_code"], "trainer_not_installed")


if __name__ == "__main__":
    unittest.main()
