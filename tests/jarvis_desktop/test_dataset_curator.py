"""Tests for OFF-06 dataset format and quality checks."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from myjarvis.jarvis_desktop.dataset_curator import (
    DATASET_SCHEMA_VERSION,
    validate_dataset_jsonl,
    validate_records,
)
from myjarvis.jarvis_desktop.skills_runtime import MyJarvisSkillRuntime


def _valid_record(rec_id: str = "ex-001", **overrides) -> dict:
    base = {
        "id": rec_id,
        "schema_version": DATASET_SCHEMA_VERSION,
        "category": "factual",
        "language": "yue",
        "input": f"香港最高嘅山係邊座？ ({rec_id})",
        "expected_output": "大帽山",
        "provenance": "human_authored_v1",
        "license_status": "owned",
        "review_status": "approved",
        "split": "train",
    }
    base.update(overrides)
    return base


class DatasetCuratorTests(unittest.TestCase):
    def test_valid_records_pass_deterministically(self) -> None:
        recs = [
            (1, _valid_record("ex-001"), None),
            (2, _valid_record("ex-002", split="validation", input="2 + 2 等於幾多？", expected_output="4"), None),
        ]
        r1 = validate_records(recs)
        r2 = validate_records(recs)
        self.assertTrue(r1["ok"])
        self.assertEqual(r1, r2)
        self.assertEqual(r1["valid_count"], 2)
        self.assertEqual(r1["split_counts"]["train"], 1)
        self.assertEqual(r1["split_counts"]["validation"], 1)

    def test_rejects_malformed_missing_duplicate_and_near_dup(self) -> None:
        recs = [
            (1, None, "JSON 語法錯誤"),
            (2, _valid_record("ex-001", expected_output="", verifier=""), None),
            (3, _valid_record("ex-001"), None),
            (4, _valid_record("ex-002", input="香港最高嘅山係邊座？ (ex-001)"), None),
        ]
        report = validate_records(recs)
        self.assertFalse(report["ok"])
        codes = {e["code"] for e in report["errors"]}
        self.assertIn("malformed_json", codes)
        self.assertIn("missing_field", codes)
        self.assertIn("duplicate_id", codes)
        self.assertIn("duplicate_input", codes)

    def test_rejects_unapproved_or_unlicensed_train_records(self) -> None:
        recs = [
            (1, _valid_record("ex-001", review_status="draft"), None),
            (2, _valid_record("ex-002", input="另一條問題", license_status="unlicensed"), None),
        ]
        report = validate_records(recs)
        self.assertFalse(report["ok"])
        codes = {e["code"] for e in report["errors"]}
        self.assertIn("unreviewed_train_record", codes)
        self.assertIn("unlicensed_train_record", codes)

    def test_rejects_train_eval_and_benchmark_leakage(self) -> None:
        recs = [
            (1, _valid_record("ex-001", input="What is the capital of France?"), None),
            (2, _valid_record("ex-002", split="test", input="What is the capital of France?", expected_output="Paris"), None),
        ]
        report = validate_records(recs, benchmark_prompts=["What is the capital of France?"])
        self.assertFalse(report["ok"])
        codes = {e["code"] for e in report["errors"]}
        self.assertIn("benchmark_leakage", codes)

    def test_rejects_secrets_pii_and_unsafe_payloads(self) -> None:
        recs = [
            (1, _valid_record("ex-001", expected_output="AIzaSyDummyKeyValue123456789012345"), None),
            (2, _valid_record("ex-002", input="聯絡 user@example.com", expected_output="ok"), None),
            (3, _valid_record("ex-003", input="清理磁碟", expected_output="rm -rf /"), None),
        ]
        report = validate_records(recs)
        self.assertFalse(report["ok"])
        codes = {e["code"] for e in report["errors"]}
        self.assertIn("secret_detected", codes)
        self.assertIn("pii_detected", codes)
        self.assertIn("unsafe_payload", codes)

    def test_jsonl_file_and_skill_runtime(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "pilot.jsonl"
            p.write_text(json.dumps(_valid_record("ex-001"), ensure_ascii=False) + "\n", encoding="utf-8")
            report = validate_dataset_jsonl(p)
            self.assertTrue(report["ok"])

            rt = MyJarvisSkillRuntime()
            res = rt.run_skill("local-dataset-validate", {"path": str(p)}, local_only=True)
            self.assertTrue(res["ok"])
            self.assertIn("通過", res["content"])
            self.assertEqual(res["structured"]["valid_count"], 1)


if __name__ == "__main__":
    unittest.main()
