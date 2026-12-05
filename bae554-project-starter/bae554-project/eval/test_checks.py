
import json
from pathlib import Path
from checks import check_tool_usage, check_grounding

# Load evaluation cases.
path = Path(__file__).parent / "cases.json"
cases = json.loads(path.read_text(encoding="utf-8"))

case = cases[0]

# Simulated successful agent response.
passing_trace = {
    "tool_calls": [
        {"arguments": [200, 30, 80]}
    ],
    "reported_efficiency": 85
}

# Simulated unsuccessful agent response.
failing_trace = {
    "tool_calls": [
        {"arguments": [200, 50, 80]}
    ],
    "reported_efficiency": 95
}

# Verify both programmatic checks.
assert check_tool_usage(case, passing_trace) is True
print("PASS: Correct tool usage accepted.")

assert check_tool_usage(case, failing_trace) is False
print("PASS: Incorrect tool usage rejected.")

assert check_grounding(case, passing_trace) is True
print("PASS: Correct efficiency accepted.")

assert check_grounding(case, failing_trace) is False
print("PASS: Incorrect efficiency rejected.")

print("All checker tests passed.")
