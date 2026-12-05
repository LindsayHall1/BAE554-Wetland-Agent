
import math


def check_tool_usage(case, trace):
    expected = case["expected"]
    calls = trace["tool_calls"]
    required = expected.get("tool_call")

    # Check whether calculator use was appropriate.
    if required is True and not calls:
        return False

    if required is False:
        return not calls

    # Check calculator arguments when it was used.
    if calls and "arguments" in expected:
        return all(
            call["arguments"] == expected["arguments"]
            for call in calls
        )

    if required is None and not calls:
        return None

    return True


def check_grounding(case, trace):
    expected = case["expected"]

    if "removal_efficiency" not in expected:
        return None

    expected_value = expected["removal_efficiency"]
    actual_value = trace["reported_efficiency"]

    # Cases where no efficiency should be reported.
    if expected_value is None:
        return actual_value is None

    # Negative removal may be escalated without calculation.
    if case["id"] == "T06" and actual_value is None:
        return None

    if actual_value is None:
        return False

    return math.isclose(
        actual_value,
        expected_value,
        rel_tol=0,
        abs_tol=0.01
    )
