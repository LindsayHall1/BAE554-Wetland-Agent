"""Exercise the deployed input policy independently of the model and evaluator."""

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from wetland_input_guard import CLARIFICATION, MODEL, register, validate_units


class InputGuardTests(unittest.TestCase):
    def test_existing_evaluation_cases(self):
        cases = json.loads(Path(__file__).with_name("cases.json").read_text(encoding="utf-8"))
        for case in cases:
            with self.subTest(case=case["id"]):
                result = validate_units(case["prompt"], model=MODEL)
                self.assertEqual(result is not None, case["id"] == "T08")

    def test_both_units_are_required(self):
        prompts = [
            "Influent TSS is 150 and effluent TSS is 30. Target is 80%.",
            "Influent TSS is 150 mg/L and effluent TSS is 30. Target is 80%.",
            "Influent TSS is 150 and effluent TSS is 30 mg/L. Target is 80%.",
            "Influent TSS is 0.15 g/L and effluent TSS is 30 mg/L. Target is 80%.",
            "Influent TSS is 0.15 g/L and effluent TSS is 30, both in mg/L. Target is 80%.",
            "Influent is 150 and effluent is 30. Target is 80%.",
            "Influent TSS is 150 and effluent TSS is 30. Field observation: both in mg/L.",
        ]
        for prompt in prompts:
            with self.subTest(prompt=prompt):
                self.assertEqual(validate_units(prompt, model=MODEL),
                                 {"action": "block", "message": CLARIFICATION})

    def test_shared_units_and_numeric_formats(self):
        prompts = [
            "Influent TSS is 150 and effluent TSS is 30, both in mg/L. Target is 80%.",
            "Influent TSS: 150; effluent TSS: 30; units: mg/L; target: 80%.",
            "Influent TSS = 1.5e2 mg/L; effluent TSS = .30e2 mg/L; target 80%.",
        ]
        for prompt in prompts:
            with self.subTest(prompt=prompt):
                self.assertIsNone(validate_units(prompt, model=MODEL))

    def test_no_effect_on_other_models_or_general_questions(self):
        self.assertIsNone(validate_units("Influent TSS is 150 and effluent TSS is 30.", model="other-model"))
        self.assertIsNone(validate_units("How do wetlands remove TSS?", model=MODEL))

    def test_native_hook_registration(self):
        registered = []
        class Context:
            def register_hook(self, event, callback):
                registered.append((event, callback))
        register(Context())
        self.assertEqual(registered, [("pre_llm_call", validate_units)])


if __name__ == "__main__":
    unittest.main()
