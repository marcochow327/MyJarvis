"""Tests for FFmpeg video cutting skills and Brag launch-video skills."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from myjarvis.jarvis_desktop.brag_skill import check_brag_environment, create_brag_launch_plan
from myjarvis.jarvis_desktop.skills_runtime import MyJarvisSkillRuntime
from myjarvis.jarvis_desktop.video_cutting_skill import (
    concat_videos,
    extract_video_frames,
    find_ffmpeg_binary,
    probe_video,
    trim_video,
)


class VideoAndBragSkillsTests(unittest.TestCase):
    def test_video_cutting_end_to_end_with_ffmpeg(self) -> None:
        ffmpeg = find_ffmpeg_binary("ffmpeg")
        if not ffmpeg:
            self.skipTest("ffmpeg not installed")

        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            src = d / "sample.mp4"
            subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=c=cyan:s=320x240:d=2",
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    str(src),
                ],
                check=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

            info = probe_video(src)
            self.assertTrue(info["ok"], info)
            self.assertEqual(info["width"], 320)
            self.assertGreaterEqual(info["duration_sec"], 1.8)

            bad = trim_video(src, start_sec=2.0, end_sec=1.0, output_dir=str(d / "bad"))
            self.assertFalse(bad["ok"])
            self.assertEqual(bad["error_code"], "invalid_range")

            trimmed = trim_video(
                src,
                start_sec=0.2,
                duration_sec=1.0,
                reencode=True,
                output_dir=str(d / "trim_out"),
            )
            self.assertTrue(trimmed["ok"], trimmed)
            self.assertTrue(Path(trimmed["output_path"]).exists())

            merged = concat_videos(
                [trimmed["output_path"], trimmed["output_path"]],
                reencode=True,
                output_dir=str(d / "concat_out"),
            )
            self.assertTrue(merged["ok"], merged)
            self.assertGreaterEqual(merged["probe"]["duration_sec"], 1.8)

            frames = extract_video_frames(src, fps=2.0, max_frames=4, output_dir=str(d / "frames_out"))
            self.assertTrue(frames["ok"], frames)
            self.assertGreaterEqual(frames["frame_count"], 2)

    def test_brag_env_and_launch_plan(self) -> None:
        env = check_brag_environment()
        self.assertTrue(env["ok"])

        with tempfile.TemporaryDirectory() as tmp:
            res = create_brag_launch_plan(
                title="MyJarvis",
                tone="polished",
                fmt="landscape",
                duration_sec=20,
                output_dir=tmp,
            )
            self.assertTrue(res["ok"], res)
            self.assertTrue(Path(res["plan_path"]).exists())
            self.assertTrue(Path(res["brief_path"]).exists())
            self.assertTrue(Path(res["share_copy_path"]).exists())
            self.assertTrue(Path(res["composition_html"]).exists())

    def test_runtime_lists_and_runs_brag_env_check(self) -> None:
        rt = MyJarvisSkillRuntime()
        names = {s["name"] for s in rt.list_skills()}
        for expected in (
            "video-probe",
            "video-trim",
            "video-concat",
            "video-extract-frames",
            "brag-env-check",
            "brag-launch-plan",
        ):
            self.assertIn(expected, names)

        res = rt.run_skill("brag-env-check", {}, local_only=True)
        self.assertTrue(res["ok"])
        self.assertIn("Brag 環境", res["content"])


if __name__ == "__main__":
    unittest.main()
