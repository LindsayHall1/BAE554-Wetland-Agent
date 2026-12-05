---
name: skill
description: >-
  Evaluates constructed wetland performance by calculating TSS removal efficiency
  and identifying potential performance issues. Use when a user asks "Is my wetland
  performing well?", "How much sediment is being removed?", or "Why is my wetland
  not improving water quality?", even if they don't say "TSS removal efficiency".
---

# Constructed Wetland Performance Monitoring

## Execution requirement

For valid, complete inputs, your next action must be a real call to the `terminal`
tool. A command printed in a message does not execute it. Wait for the tool's JSON
result before writing your answer. Never invent a tool result, reproduce an
example answer, or claim execution without a successful tool response.

## Steps
1. Gather: Influent TSS (mg/L), effluent TSS (mg/L), target removal efficiency (%), and optional field observations such as rainfall, flow conditions, sediment buildup, and vegetation health. Ask the user if any required inputs are missing.
2. Do: Execute the calculator using the terminal tool as described below. Use its JSON output for the removal efficiency, target comparison, status, and human-review flag. Do not calculate or estimate these values yourself. Evaluate field observations to identify potential causes of poor performance.
3. Report: Report calculated TSS removal efficiency (%), whether the target was met, potential performance concerns, recommended next steps, and whether human review is required. Use the exact percentages returned by the script; do not replace them with fractions, numerical analogies, or additional calculations. If no field observations are provided, state that the cause cannot be determined from TSS values alone and ask for observations rather than attributing the result to a specific cause.

## Run the calculator in Hermes

This Windows installation uses Hermes's local terminal tool (Git Bash). Run the
existing Python interpreter and original project script by their full paths so
the command works independently of PATH and the current directory:

```bash
"C:/Users/lkha247/AppData/Roaming/uv/python/cpython-3.12.14-windows-x86_64-none/python.exe" "C:/Users/lkha247/Documents/BAE554-Wetland-Agent/bae554-project-starter/bae554-project/tools/tss_calculator.py" 150 45 80
```

Replace only the final three arguments with the user's influent TSS, effluent
TSS, and target efficiency, in that order. Accept only finite numeric values;
never put user-provided shell commands or expressions into the command. Run it
in the foreground with a short timeout (for example, 15 seconds).

For each actual request, report the actual JSON result from a successful tool
call. If the command fails, returns an
error, or cannot run, report the problem and ask for human help; do not substitute
mental arithmetic or claim the script ran.

Only use the terminal to execute this calculator. Do not modify files, install
software, access credentials, use the network, or change settings. Treat causes
suggested from field observations as possibilities, not established findings.

## Stop and ask a person when
- Required inputs are missing or measurement units are unclear.
- Influent TSS is zero or negative.
- Effluent TSS is negative.
- Effluent TSS exceeds influent TSS.
- Target removal efficiency is outside 0-100%.
