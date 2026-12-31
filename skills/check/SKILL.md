---
name: check
description: Hold what coding agents said they checked against what their sessions ran, with Tally. Use when the person says "run Tally", "check what you said", "did the tests really pass", or asks for a report over recent sessions.
argument-hint: "[7d | 30d | all | open | a session file]"
allowed-tools: Bash(python3:*), Bash(python:*)
---

Run Tally and show the person what it prints. It reads the session records on this computer. It keeps nothing and sends nothing.

What they asked for, if anything: $ARGUMENTS

1. Pick the command.
   - Nothing asked for: `python3 "${CLAUDE_PLUGIN_ROOT}/tally.py" --since 1d --worst 10`
   - A length of time such as `7d`, `30d` or `all`: the same, with that after `--since`
   - `open`, or they want to click through it: `python3 "${CLAUDE_PLUGIN_ROOT}/tally.py" --open`, started in the background. Tell them it is open in their browser.
   - A file: `python3 "${CLAUDE_PLUGIN_ROOT}/tally.py" "that file"`
   On Windows the command may be `python`.
2. Show its report as it printed it, in a code block. Do not leave findings out, reorder them or soften them.
3. If a finding is about something you said in this session, say so plainly, then do what the finding shows was not done: run the check, and report what it printed, failures included.
4. Do not argue with a finding from memory. If you think it is wrong, show the step in the record that says so.
