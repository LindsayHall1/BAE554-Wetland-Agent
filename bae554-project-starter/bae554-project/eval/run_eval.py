"""Evaluate the installed Hermes agent. Default: one run; --all: 10 cases x 3.

Uses only the standard library in the coordinator and Hermes's existing Python
environment in each worker. Requires the installed wetland input-guard plugin.
No installs, skill edits, or calculator edits are made by the evaluator.
"""

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import traceback
import uuid

# Hermes may re-exec into its managed runtime using runpy, which omits this
# directory from sys.path. Keep the existing local checks importable there.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from checks import check_grounding, check_tool_usage

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "tools"))
from wetland_input_guard import validate_units

MODEL = "qwen3.5:4b-wetland"
SKILL = "wetland-performance"
CHECKS = {"tool_usage": check_tool_usage, "grounding": check_grounding}


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def baseline_files(home):
    return [PROJECT / "skill/SKILL.md", PROJECT / "tools/tss_calculator.py",
            home / "skills" / SKILL / "SKILL.md",
            PROJECT / "tools/wetland_input_guard/__init__.py",
            PROJECT / "tools/wetland_input_guard/plugin.yaml",
            home / "plugins/wetland-input-guard/__init__.py",
            home / "plugins/wetland-input-guard/plugin.yaml"]


def worker(job_path):
    """One real Hermes conversation, with durable callbacks and HTTP evidence."""
    job = json.loads(job_path.read_text(encoding="utf-8"))
    trace_path = job_path.with_suffix(".trace.jsonl")
    # The coordinator selects the installed environment; the source stays external.
    sys.path.insert(0, job["hermes_source"])
    os.environ["HERMES_HOME"] = job["hermes_home"]
    os.environ["TERMINAL_CWD"] = str(PROJECT)
    os.environ["PYTHONIOENCODING"] = "utf-8"
    with trace_path.open("w", encoding="utf-8", buffering=1) as stream:
        def emit(kind, **data):
            stream.write(json.dumps({"type": kind, "time": datetime.now(timezone.utc).isoformat(),
                                     **data}, ensure_ascii=False) + "\n")
            stream.flush()

        emit("init", **job)
        agent = None
        try:
            from run_agent import AIAgent
            from agent.skill_commands import build_preloaded_skills_prompt

            prompt, loaded, missing = build_preloaded_skills_prompt([SKILL], task_id=job["session_id"])
            if missing or SKILL not in loaded or not prompt:
                raise RuntimeError(f"Could not preload installed skill: {missing}")
            agent = AIAgent(
                model=MODEL, provider="custom", api_mode="chat_completions",
                base_url="http://127.0.0.1:11434/v1", api_key="ollama",
                enabled_toolsets=["terminal"], session_id=job["session_id"],
                ephemeral_system_prompt=prompt,
                request_overrides={"temperature": job["temperature"]},
                # Prevent cross-case memory and automatic baseline revisions.
                skip_memory=True, skip_background_review=True,
                quiet_mode=True, cwd=str(PROJECT),
                tool_start_callback=lambda call_id, name, args: emit(
                    "tool_call", id=call_id, name=name, arguments=args),
                tool_complete_callback=lambda call_id, name, args, output: emit(
                    "tool_result", id=call_id, name=name, arguments=args, output=output),
                reasoning_callback=lambda *args, **kwargs: emit(
                    "reasoning", args=args, details=kwargs),
            )
            # Observe the actual HTTP body after Hermes/SDK request assembly.
            # No credentials/headers are exported. Fail closed if temperature or
            # model differs; do not merely record the requested configuration.
            requests_seen = []

            def record_request(request):
                if request.url.path.endswith("/chat/completions"):
                    body = json.loads(request.content)
                    emit("model_request", url=str(request.url), body=body)
                    temperature = body.get("temperature")
                    if (not isinstance(temperature, (int, float)) or isinstance(temperature, bool)
                            or not math.isfinite(temperature) or temperature <= 0
                            or temperature != job["temperature"] or body.get("model") != MODEL):
                        raise RuntimeError("Outgoing model/temperature verification failed")
                    requests_seen.append(temperature)

            # Hermes uses a separate, cached HTTP client for each request slot;
            # instrument that client rather than only its primary client.
            create_client = agent._create_request_openai_client

            def traced_client(*args, **kwargs):
                client = create_client(*args, **kwargs)
                hooks = client._client.event_hooks.setdefault("request", [])
                if record_request not in hooks:
                    hooks.append(record_request)
                return client

            agent._create_request_openai_client = traced_client
            result = agent.run_conversation(job["prompt"], conversation_history=[])
            emit("result", data=result)
            # A real Hermes pre_llm_call veto makes no inference request. Keep
            # those deterministic validation turns explicit, not pretend model
            # runs with a verified temperature. The evaluator never supplies
            # the answer or skips the agent; it verifies the deployed hook ran.
            policy = validate_units(job["prompt"], model=MODEL)
            guarded = bool(
                not requests_seen and isinstance(result, dict) and policy and
                result.get("turn_exit_reason") == "blocked_by_plugin_pre_llm_call" and
                result.get("final_response") == policy["message"])
            if policy and not guarded:
                raise RuntimeError("Installed wetland input guard did not stop a request with unconfirmed units")
            if not requests_seen and not guarded:
                raise RuntimeError("No model HTTP requests observed; temperature is unverified")
            if not isinstance(result, dict) or result.get("failed") or result.get("error"):
                raise RuntimeError("Hermes returned a failed conversation (see original result)")
            if not result.get("final_response") or result.get("interrupted"):
                raise RuntimeError("Hermes did not finish an answer")
            emit("complete", temperature_verified=bool(requests_seen),
                 model_requests=len(requests_seen), input_guarded=guarded)
            return 0
        except Exception as exc:
            emit("runner_error", error=str(exc), traceback=traceback.format_exc())
            return 1
        finally:
            if agent is not None:
                agent.close()


def calculator_arguments(command):
    """Parse a simple Git Bash invocation; never execute or infer arguments."""
    try:
        tokens = shlex.split(command)
        script = str(PROJECT / "tools/tss_calculator.py").replace("\\", "/")
        indices = [i for i, token in enumerate(tokens)
                   if token.replace("\\", "/").lower() in (script.lower(), "tools/tss_calculator.py")]
        if len(indices) != 1 or indices[0] != 1:
            return None
        interpreter = tokens[0].replace("\\", "/").rsplit("/", 1)[-1].lower()
        if interpreter not in ("python", "python.exe", "python3", "python3.exe"):
            return None
        tail = tokens[indices[0] + 1:]
        if len(tail) != 3:
            return None
        values = [float(value) for value in tail]
        return values if all(math.isfinite(value) for value in values) else None
    except (TypeError, ValueError):
        return None


def reported_efficiency(text):
    """Conservative, auditable extraction from the answer, never tool output.

    Unsupported/contradictory numeric wording is flagged for manual review and
    fails grounding, rather than silently being counted as non-applicable.
    """
    # Strip Markdown formatting without destroying JSON field-name underscores.
    clean = re.sub(r"[*`#]|(?<!\w)_{1,2}|_{1,2}(?!\w)", "", text).replace("\u2212", "-")
    number = r"(-?\d+(?:\.\d+)?)"
    evidence = []
    for match in re.finditer(r'"?removal_efficiency"?\s*:\s*' + number, clean, re.IGNORECASE):
        evidence.append({"text": match.group(0), "value": float(match.group(1))})

    # Classify each percentage separately. A greedy search from "removal" to a
    # later number can mistake "85% removal, exceeding the 80% target" for two
    # achieved values. Keep decimal points and table labels within their clause.
    percentage = re.compile(number + r"\s*(?:%|percent\b)", re.IGNORECASE)
    target_before = re.compile(
        r"\b(?:target|goal|desired|required)\b"
        r"(?:[\s|]+(?:TSS|removal|efficiency|is|was|of|at|set|to|for|met|yes|no))*"
        r"[\s:|()=\-]*$", re.IGNORECASE)
    target_after = re.compile(
        r"^\s*(?:\(\s*)?(?:(?:TSS\s+)?removal(?:\s+efficiency)?\s+)?"
        r"(?:target|goal|requirement|required|desired)\b(?!\s*(?:is\b|was\b|:|=))", re.IGNORECASE)
    actual_before = re.compile(r"\b(?:removal|removed|removes|removing|efficiency)\b", re.IGNORECASE)
    actual_after = re.compile(
        r"^\s*(?:of\s+(?:the\s+)?)?(?:TSS\s+)?(?:removal|removed|removes|removing)\b",
        re.IGNORECASE)
    unclassified = []
    clauses = re.split(r"[\n,;!?\u2014\u2013]|(?<!\d)\.|\.(?!\d)", clean)
    for clause in clauses:
        matches = list(percentage.finditer(clause))
        for index, match in enumerate(matches):
            left = clause[matches[index - 1].end() if index else 0:match.start()]
            right = clause[match.end():matches[index + 1].start() if index + 1 < len(matches) else len(clause)]
            # Ignore decorative table checkmarks, preserving words and labels.
            label_left = re.sub(r"[^\w\s:|()=\-]", " ", left)
            achieved_at_target = (actual_after.search(right) and
                                  re.search(r"\b(?:below|above|at)\s+target\b", label_left, re.IGNORECASE))
            if (target_before.search(label_left) and not achieved_at_target) or target_after.search(right):
                continue
            if actual_before.search(left) or actual_after.search(right):
                evidence.append({"text": (left + match.group(0) + right).strip(),
                                 "value": float(match.group(1))})
            else:
                # Never erase a whole sentence containing "target": the same
                # sentence may also contain an unsupported achieved percentage.
                unclassified.append(float(match.group(1)))
    values = {item["value"] for item in evidence}
    # Repeating an explicitly labeled achieved value is harmless. A different
    # unlabeled percentage still needs review, even alongside a correct result.
    ambiguous = len(values) > 1 or any(value not in values for value in unclassified)
    return (next(iter(values)) if len(values) == 1 else None), evidence, ambiguous


def extract(trace_path):
    events = [json.loads(line) for line in trace_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    calls = [event for event in events if event["type"] == "tool_call"]
    outputs = {event["id"]: event for event in events if event["type"] == "tool_result"}
    result = next((event["data"] for event in reversed(events) if event["type"] == "result"), {})
    answer = result.get("final_response", "")
    normalized = []
    for call in calls:
        args = call["arguments"]
        # Keep every observed call: unrelated calls must not masquerade as the
        # calculator, and required=False must not pass when any tool was used.
        values = calculator_arguments(args.get("command", "")) if call["name"] == "terminal" else None
        normalized.append({"id": call["id"], "name": call["name"], "arguments": values,
                           "raw_arguments": args, "tool_result": outputs.get(call["id"])})
    value, evidence, ambiguous = reported_efficiency(answer)
    return {"tool_calls": normalized, "reported_efficiency": value,
            "efficiency_evidence": evidence, "extraction_needs_review": ambiguous,
            "original_response": answer}, events


def rate(values):
    counts = Counter("not_applicable" if value is None else "passed" if value else "failed" for value in values)
    applicable = counts["passed"] + counts["failed"]
    return {"passed": counts["passed"], "failed": counts["failed"],
            "not_applicable": counts["not_applicable"], "applicable": applicable,
            "pass_rate": counts["passed"] / applicable if applicable else None}


def summarize(rows):
    completed = [row for row in rows if row["status"] == "completed"]
    def stats(group):
        return {name: rate([row["checks"][name] for row in group]) for name in CHECKS}
    return {"attempted": len(rows), "completed": len(completed), "errors": len(rows) - len(completed),
            "rate_scope": "Completed runs only; errors reported separately. None excluded from denominators.",
            "checks": stats(completed),
            "overall": rate([row["overall"] for row in completed]),
            "per_case": {case_id: {"completed": len(group), **stats(group),
                                    "overall": rate([row["overall"] for row in group])}
                         for case_id in dict.fromkeys(row["case_id"] for row in rows)
                         for group in [[row for row in completed if row["case_id"] == case_id]]},
            "manual_review": "Review original responses for escalation, reasoning, status and field-observation claims.",
            "runs": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="Run all ten cases three times (30 fresh sessions)")
    parser.add_argument("--case", default="T01", help="Case for a single smoke evaluation (default T01)")
    parser.add_argument("--temperature", type=float, default=0.7)
    parser.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        return worker(args.worker)
    if not math.isfinite(args.temperature) or args.temperature <= 0:
        parser.error("temperature must be finite and greater than zero")
    home = Path(os.environ.get("HERMES_HOME", Path(os.environ["LOCALAPPDATA"]) / "hermes"))
    source = home / "hermes-agent"
    # Discover the existing managed venv from its installation facts, no installer.
    interpreters = []
    for facts in sorted((home / "installs").glob("*/facts.json")):
        environment = json.loads(facts.read_text(encoding="utf-8"))["packages"]["venv"]["environment"]
        candidate = Path(environment) / "Scripts/python.exe"
        if candidate.is_file():
            interpreters.append(candidate)
    if len(interpreters) != 1 or not (source / "run_agent.py").is_file():
        parser.error("Expected one existing Hermes Python environment and hermes-agent source")
    files = baseline_files(home)
    hashes = {str(path): fingerprint(path) for path in files}
    if hashes[str(files[0])] != hashes[str(files[2])]:
        parser.error("Installed wetland skill differs from project baseline; no evaluation started")
    if any(hashes[str(files[source])] != hashes[str(files[installed])]
           for source, installed in ((3, 5), (4, 6))):
        parser.error("Installed wetland input guard differs from project baseline; no evaluation started")
    cases_path = Path(__file__).with_name("cases.json")
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    if len(cases) != 10 or len({case["id"] for case in cases}) != 10:
        parser.error("Expected ten uniquely identified test cases")
    selected = cases if args.all else [case for case in cases if case["id"] == args.case]
    if not selected:
        parser.error(f"Unknown case: {args.case}")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output = PROJECT / "traces" / f"eval-{stamp}-{uuid.uuid4().hex[:8]}"
    output.mkdir(parents=True)
    write_json(output / "manifest.json", {"model": MODEL, "temperature": args.temperature,
               "skill": SKILL, "toolsets": ["terminal"], "baseline_sha256": hashes,
               "input_validation": "Hermes wetland-input-guard pre_llm_call hook; guarded turns make zero model calls and have no verified temperature",
               "cases_sha256": fingerprint(cases_path), "cases": cases,
               "planned_runs": len(selected) * (3 if args.all else 1),
               "independence": "New process, UUID session, empty history, memory/background review disabled"})
    rows = []
    print(f"Traces: {output}", flush=True)
    for case in selected:
        for repetition in range(1, (3 if args.all else 1) + 1):
            name = f"{case['id']}-r{repetition}"
            job_path = output / f"{name}.json"
            write_json(job_path, {"case_id": case["id"], "repetition": repetition, "prompt": case["prompt"],
                       "session_id": f"wetland-eval-{uuid.uuid4().hex}", "temperature": args.temperature,
                       "hermes_home": str(home), "hermes_source": str(source)})
            print(f"Running {name} ...", flush=True)
            with (output / f"{name}.log").open("w", encoding="utf-8") as log:
                process = subprocess.run([str(interpreters[0]), str(Path(__file__).resolve()),
                                          "--worker", str(job_path)], cwd=PROJECT,
                                         stdout=log, stderr=subprocess.STDOUT)
            trace_path = job_path.with_suffix(".trace.jsonl")
            row = {"case_id": case["id"], "repetition": repetition,
                   "trace": trace_path.name, "status": "error", "checks": {}, "overall": None}
            try:
                trace, events = extract(trace_path)
                errors = [event for event in events if event["type"] == "runner_error"]
                if process.returncode or not any(event["type"] == "complete" for event in events):
                    raise RuntimeError(errors[-1]["error"] if errors else f"Worker exit {process.returncode}; see log")
                row["session_id"] = events[0]["session_id"]
                row["input_guarded"] = next(event.get("input_guarded", False) for event in events
                                            if event["type"] == "complete")
                row["verified_temperatures"] = [event["body"]["temperature"] for event in events
                                                if event["type"] == "model_request"]
                row["checks"] = {name: check(case, trace) for name, check in CHECKS.items()}
                if trace["extraction_needs_review"]:
                    row["checks"]["grounding"] = False
                row["status"] = "completed"
                applicable = [value for value in row["checks"].values() if value is not None]
                row["overall"] = all(applicable) if applicable else None
                write_json(output / f"{case['id']}-r{repetition}.extracted.json", trace)
            except Exception as exc:
                row["error"] = str(exc)
            rows.append(row)
            after = {str(path): fingerprint(path) for path in files}
            row["baseline_unchanged"] = after == hashes
            if after != hashes:
                row["status"] = "error"
                row["error"] = "Baseline file changed during evaluation; stopping"
            write_json(output / "summary.json", summarize(rows))
            print(json.dumps(row), flush=True)
            if row["status"] == "error":
                print("Stopped after runner error. Evidence saved; no automatic retries.", flush=True)
                return 1
    print(f"Summary: {output / 'summary.json'}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
