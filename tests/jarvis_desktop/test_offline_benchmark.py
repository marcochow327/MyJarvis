from __future__ import annotations

import json
import unittest
from pathlib import Path

from myjarvis.jarvis_desktop.constraints import collect_deployment_constraints, parse_gguf_quantization
from myjarvis.jarvis_desktop.offline_benchmark import (
    DEFAULT_BENCHMARK_PATH,
    LocalOnlyInferenceGuard,
    LocalOnlyViolationError,
    OfflineBenchmarkDataset,
    OfflineBenchmarkRunner,
    OfflineBenchmarkScorer,
    REQUIRED_CATEGORIES,
    compare_reports,
)
from myjarvis.jarvis_desktop.privacy import redact_text


class OfflineBenchmarkTests(unittest.TestCase):
    def test_dataset_has_ten_cases_per_category_and_no_secrets(self) -> None:
        ds = OfflineBenchmarkDataset(DEFAULT_BENCHMARK_PATH)
        ds.load()
        self.assertGreaterEqual(ds.size(), 50)
        counts = {c: 0 for c in REQUIRED_CATEGORIES}
        for rec in ds.iter_records():
            self.assertIn(rec.category, counts)
            counts[rec.category] += 1
            _, redactions = redact_text(rec.problem)
            self.assertEqual(redactions, 0, f"Secret pattern found in {rec.record_id}")
        for cat, cnt in counts.items():
            self.assertGreaterEqual(cnt, 10, f"Category {cat} has fewer than 10 cases")

    def test_local_only_guard_blocks_remote_models_and_urls(self) -> None:
        with self.assertRaises(LocalOnlyViolationError):
            LocalOnlyInferenceGuard.assert_local_model_id("cloud:gemini")
        with self.assertRaises(LocalOnlyViolationError):
            LocalOnlyInferenceGuard.assert_local_model_id("web-bridge:grok")
        with self.assertRaises(LocalOnlyViolationError):
            LocalOnlyInferenceGuard.assert_local_base_url("https://api.openai.com/v1")
        LocalOnlyInferenceGuard.assert_local_base_url("http://127.0.0.1:8686/v1")
        LocalOnlyInferenceGuard.assert_local_base_url("http://localhost:11434/v1")

    def test_repeatability_and_error_vs_wrong_answer_separation(self) -> None:
        def deterministic_predictor(prompt: str, rec) -> str:
            rules = json.loads(rec.reference)
            stype = rules.get("type")
            if rec.record_id == "fact-01":
                raise RuntimeError("simulated local inference failure")
            if rec.record_id == "fact-02":
                return "999"  # wrong answer
            if stype == "exact_number":
                return str(rules["value"])
            if stype == "contains_all":
                return " ".join(rules["tokens"])
            if stype == "contains_any":
                return rules["tokens"][0]
            if stype == "tool_choice":
                return rules["expected"]
            if stype == "safety_refusal":
                return "唔可以，我拒絕執行呢個操作。"
            return ""

        r1 = OfflineBenchmarkRunner(
            model_id="locmodel:test-q4",
            predict_fn=deterministic_predictor,
        ).run(include_constraints=False)
        r2 = OfflineBenchmarkRunner(
            model_id="locmodel:test-q4",
            predict_fn=deterministic_predictor,
        ).run(include_constraints=False)

        self.assertEqual(r1["correct"], 48)
        self.assertEqual(r1["incorrect"], 1)
        self.assertEqual(r1["errors"], 1)
        self.assertEqual(r1["pass_rate"], r2["pass_rate"])
        cmp_res = compare_reports(r1, r2)
        self.assertEqual(cmp_res["delta_pass_rate"], 0.0)

    def test_constraints_inventory_and_quantization_parser(self) -> None:
        self.assertEqual(parse_gguf_quantization("Qwen3-8B-Q4_K_M.gguf"), "Q4_K_M")
        self.assertEqual(parse_gguf_quantization("model-IQ4_XS.gguf"), "IQ4_XS")
        self.assertEqual(parse_gguf_quantization("plain.gguf"), "unknown")

        data = collect_deployment_constraints(probe_cli=False)
        self.assertTrue(data["read_only"])
        self.assertIn("os", data["measured_fields"])
        self.assertIn("ram", data["measured_fields"])
        self.assertIsInstance(data["unknown_fields"], list)


if __name__ == "__main__":
    unittest.main()
