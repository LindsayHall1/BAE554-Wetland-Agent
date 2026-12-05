"""Hermes pre-inference validation; no model calls, arithmetic, or file access."""

import re


MODEL = "qwen3.5:4b-wetland"
CLARIFICATION = (
    "Please resend the influent and effluent TSS measurements with their units "
    "(mg/L), along with the target removal efficiency. I need confirmed units "
    "for both measurements before calculating performance."
)
NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?"
MG_L = r"mg\s*/\s*l\b"
MEASUREMENT = re.compile(
    r"\b(?P<label>influent|effluent)\b\s*(?:TSS\s*)?"
    r"(?:(?:is|of|=|:)\s*)?(?P<value>" + NUMBER + r")\s*"
    r"(?P<units>[a-z\u00b5\u03bc]+\s*/\s*[a-z]+\b)?", re.IGNORECASE)
SHARED_UNITS = re.compile(
    r"\b(?:both(?:\s+(?:TSS\s+)?(?:measurements|values|concentrations))?"
    r"\s+(?:are\s+)?(?:in\s+)?|units\s*(?:(?:are|is)\s*)?[:=]?\s*)"
    + MG_L, re.IGNORECASE)


def validate_units(user_message, model="", **kwargs):
    """Return a Hermes veto for ambiguous measurement units, otherwise None.

    Values are never inferred from examples, tool arguments, assistant messages,
    field observations, or the magnitude of a number. A blocked Hermes prompt is
    withheld from later inference, so ask the user to resend complete inputs.
    """
    if model != MODEL or not isinstance(user_message, str):
        return None
    measurements = re.split(r"\b(?:field\s+)?observations?\s*:", user_message,
                            maxsplit=1, flags=re.IGNORECASE)[0]
    labeled = list(MEASUREMENT.finditer(measurements))
    if not labeled:
        # Leave ordinary questions and missing-measurement requests to the model.
        # Ambiguous numeric syntax with both labels must be clarified first.
        both_labels = all(re.search(r"\b" + label + r"\b", measurements, re.IGNORECASE)
                          for label in ("influent", "effluent"))
        if not both_labels or not re.search(NUMBER, measurements, re.IGNORECASE):
            return None
        return {"action": "block", "message": CLARIFICATION}
    shared = SHARED_UNITS.search(measurements)
    if any((match["units"] and not re.fullmatch(MG_L, match["units"], re.IGNORECASE)) or
           (not match["units"] and not shared) for match in labeled):
        return {"action": "block", "message": CLARIFICATION}
    return None


def register(ctx):
    ctx.register_hook("pre_llm_call", validate_units)
