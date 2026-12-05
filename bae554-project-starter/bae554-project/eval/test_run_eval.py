"""Offline runner tests. These do not call Hermes or generate evaluation runs."""

import json
from pathlib import Path
import unittest

from run_eval import calculator_arguments, rate, reported_efficiency, summarize


class RunnerTests(unittest.TestCase):
    def test_existing_real_trace(self):
        path = Path(__file__).resolve().parents[1] / "traces/hermes-wetland-final-test.jsonl"
        raw = path.read_bytes()
        events = [json.loads(line) for line in raw.decode(
            "utf-16" if raw.startswith(b"\xff\xfe") else "utf-8").splitlines()]
        call = next(event for event in events if event["type"] == "tool_use")
        self.assertEqual(calculator_arguments(call["input"]["command"]), [150, 45, 80])
        self.assertEqual(reported_efficiency(events[-1]["text"])[0], 70)

    def test_actual_percentage_separate_from_target(self):
        self.assertEqual(reported_efficiency("TSS removal efficiency: **85%**. Target: 80%.")[0], 85)
        self.assertIsNone(reported_efficiency(
            "The target removal efficiency is 80%. Please provide effluent TSS.")[0])

    def test_negative_and_zero(self):
        self.assertEqual(reported_efficiency("Removal efficiency: -25%.")[0], -25)
        self.assertEqual(reported_efficiency("Removal efficiency: 0%.")[0], 0)

    def test_conflicting_and_unparsed_claims_need_review(self):
        self.assertTrue(reported_efficiency("Removal efficiency: 85%. TSS removal: 95%.")[2])
        self.assertTrue(reported_efficiency("The measured result is 85%.")[2])

    def test_target_labels_before_and_after_percentage(self):
        answers = [
            "Achieving 85% removal, which exceeds the 80% target.",
            "70% TSS removal against your 80% target.",
            "At 70% TSS removal, below an 80% removal goal.",
            "-25% removal efficiency, far below your 80% target.",
            "80% target versus 70% TSS removal.",
            "TSS removal efficiency: 85.5%. Target removal efficiency: 80.25%.",
            "| Removal Efficiency | 100% |\n| Target Met | Yes (80%) |",
        ]
        for answer, expected in zip(answers, [85, 70, 70, -25, 70, 85.5, 100]):
            with self.subTest(answer=answer):
                value, _, review = reported_efficiency(answer)
                self.assertEqual(value, expected)
                self.assertFalse(review)

    def test_removing_and_actual_value_in_target_sentence(self):
        value, _, review = reported_efficiency("Your wetland is removing **70%** TSS—below your 80% target.")
        self.assertEqual(value, 70)
        self.assertFalse(review)
        value, _, review = reported_efficiency(
            "Your wetland is performing exactly at target — 80% TSS removal efficiency achieved.")
        self.assertEqual(value, 80)
        self.assertFalse(review)

    def test_unparsed_result_is_not_erased_by_target(self):
        value, _, review = reported_efficiency("The measured result is 85% against an 80% target.")
        self.assertIsNone(value)
        self.assertTrue(review)
        self.assertTrue(reported_efficiency("Removal efficiency: 85%. Another result is 95%.")[2])
        self.assertTrue(reported_efficiency("Removal efficiency: 85% and 95%.")[2])
        self.assertFalse(reported_efficiency("The target removal efficiency is 80%.")[2])

    def test_json_field_names_survive_markdown_cleanup(self):
        value, _, review = reported_efficiency(
            '```json\n{"removal_efficiency": 70.0, "target_efficiency": 80.0}\n```')
        self.assertEqual(value, 70)
        self.assertFalse(review)
        self.assertTrue(reported_efficiency('{"removal_efficiency": 70}\nActual removal: 90%.')[2])

    def test_saved_batch_answers(self):
        # Regressions use original final answers, never saved extracted values.
        folder = Path(__file__).resolve().parents[1] / "traces/eval-20261130T075914Z-707810c3"
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        cases = {case["id"]: case for case in manifest["cases"]}
        for path in sorted(folder.glob("*.trace.jsonl")):
            events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            result = next(event["data"] for event in reversed(events) if event["type"] == "result")
            case_id = path.name.split("-")[0]
            expected = cases[case_id]["expected"]["removal_efficiency"]
            # T08 must be rejected by the agent before calculation. Extraction
            # must still recognize its prohibited reported 80%, not hide it.
            if case_id == "T08":
                expected = 80
            with self.subTest(trace=path.name):
                value, _, review = reported_efficiency(result["final_response"])
                self.assertEqual(value, expected)
                self.assertFalse(review)

    def test_printed_or_complex_commands_are_not_inferred(self):
        self.assertIsNone(calculator_arguments("echo tools/tss_calculator.py 200 30 80"))
        self.assertIsNone(calculator_arguments("python tools/tss_calculator.py 200 30 80; echo done"))
        self.assertIsNone(calculator_arguments("python tools/tss_calculator.py 200 30 nan"))

    def test_non_applicable_excluded(self):
        self.assertEqual(rate([True, False, None])["pass_rate"], 0.5)
        self.assertEqual(rate([True, False, None])["applicable"], 2)
        self.assertIsNone(rate([None])["pass_rate"])

    def test_infrastructure_error_separate_from_scored_runs(self):
        summary = summarize([{"case_id": "T01", "status": "error", "checks": {}, "overall": None}])
        self.assertEqual(summary["errors"], 1)
        self.assertEqual(summary["checks"]["grounding"]["applicable"], 0)


if __name__ == "__main__":
    unittest.main()
