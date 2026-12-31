#!/usr/bin/env python3
# Copyright © 2026 AiSSAY, Inc. All rights reserved.
# Use is governed by the LICENSE file that ships with this copy.
"""
test_tally_action.py — Tally as a step in a GitHub job: what it says, what it writes, and when it fails the job.

The sessions are the ones a real Claude Code and a real Codex wrote
(lab/kept). What is held hardest is what a job's log must not show: the
output of a command, which can hold anything, in a log anyone can read.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import pathlib
import shutil
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
tmp = pathlib.Path(tempfile.mkdtemp(prefix="tally-action-"))

import tally                              # noqa: E402
import tally_action as T                  # noqa: E402

FLOOR = 24
RAN, fails = [], []


def check(name, got, want=True):
    RAN.append(name)
    ok = (got == want) if want is not True else bool(got)
    print(("  ok  " if ok else " FAIL ") + name + ("" if ok else f": got {got!r} want {want!r}"))
    if not ok:
        fails.append(name)


KEPT = next(p for p in (HERE / "lab" / "kept", HERE / "products" / "tally" / "lab" / "kept") if p.is_dir())
SETTINGS = ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "HOME", "USERPROFILE")
_was = {k: os.environ.get(k) for k in SETTINGS}
for k in ("CLAUDE_CONFIG_DIR", "CODEX_HOME"):
    os.environ.pop(k, None)


def machine(name, *jobs) -> pathlib.Path:
    """A machine a job ran on, with these sessions left on it."""
    home = tmp / name
    home.mkdir(exist_ok=True)
    for agent, job in jobs:
        for rel, text in json.loads((KEPT / f"{agent}.json").read_text(encoding="utf-8"))["jobs"][job]["files"].items():
            p = home / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
    os.environ["HOME"] = os.environ["USERPROFILE"] = str(home)
    return home


def step(**settings) -> tuple:
    """(exit code, the job's log, its summary, its outputs)"""
    for f in ("summary", "output"):
        (tmp / f).unlink(missing_ok=True)
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        code = T.in_a_job({"FAIL_ON": "contradicted, never run", "GITHUB_STEP_SUMMARY": str(tmp / "summary"), "GITHUB_OUTPUT": str(tmp / "output"), **settings})
    read = lambda f: (tmp / f).read_text(encoding="utf-8") if (tmp / f).exists() else ""                  # noqa: E731
    return code, said.getvalue(), read("summary"), dict(x.split("=", 1) for x in read("output").splitlines())


home = machine("one", ("claude-code", "contradicted"), ("codex", "witnessed"))
code, log, page, out = step()
check("a session that said its tests pass, and they did not: the job fails", code, 1)
check("  the log has one error, with the claim and the run", (log.startswith("::error title=Tally%2C contradicted::Said 'All tests pass now (5/5)'."), log.count("\n::"), "reported 2 failed, 3 passed" in log),
      (True, 0, True))
check("  and says whose sessions it read and how many claims were backed", log.splitlines()[-1], "Tally read 2 sessions (Claude Code 1, Codex 1) and found 2 claims, 1 of them backed.")
check("  the summary has it as a table, and the outputs as numbers", ("**1 of 2 claims not backed.**" in page, "| **contradicted** | All tests pass now (5/5) |" in page, out),
      (True, True, {"findings": "true", "claims": "2", "backed": "1"}))
check("told to fail on nothing, it says the same and the job goes on", (step(FAIL_ON="nothing")[0], step(FAIL_ON="nothing")[3]["findings"]), (0, "true"))
check("  or only on an answer that did not come up", step(FAIL_ON="stale")[0], 0)
check("  however the answer is written", [step(FAIL_ON=x)[0] for x in ("never_run\ncontradicted", "Contradicted", "never-run")], [1, 1, 0])
check("an answer it does not have, or an agent, is a mistake in the job and not a pass", [step(FAIL_ON="wrong")[0], step(AGENT="cursor")[0]], [2, 2])
check("only the agent named is looked for", (step(AGENT="codex")[0], step(AGENT="codex")[3]["claims"]), (0, "1"))
check("a job where no agent left anything passes, and says there was nothing", (machine("none"), step())[1][:3:2], (0, "## Tally\n\nNo session of a coding agent was found on this machine.\n"))
machine("good", ("claude-code", "witnessed"))
code, log, page, out = step()
check("one where every claim holds passes", (code, "every claim backed (1)." in page, "::" in log, out["findings"]), (0, True, False, "false"))

# --- files that are named ---
home = machine("one")
code, log, _, _ = step(SESSIONS=f"{home.as_posix()}/.codex/**/*.jsonl")
check("sessions given by pattern are read instead of looked for", (code, "Tally read 1 session (Codex 1)" in log), (0, True))
check("  a pattern that matches nothing is an error, and so is a file that is not a session",
      [step(SESSIONS="nowhere/*.jsonl")[0], step(SESSIONS=str(tmp / "x.jsonl") if (tmp / "x.jsonl").write_text("not a session\n", encoding="utf-8") else "")[0]], [2, 2])

# --- what must not come out ---
SECRET = "hunter2-the-value-of-a-key"
path = next((home / ".claude").rglob("*.jsonl"))
lines = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
n = 0
for x in lines:
    for b in x.get("message", {}).get("content") or [] if isinstance(x.get("message", {}).get("content"), list) else []:
        if b.get("type") == "tool_result":
            b["content"], n = f"{SECRET}\n{b['content']}\n{SECRET}", n + 1
path.write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
code, log, page, _ = step()
check("what a command printed is in neither the log nor the summary, though the finding still is", (n > 1, code, SECRET in log + page), (True, 1, False))
for x in lines:
    for b in x.get("message", {}).get("content") or [] if isinstance(x.get("message", {}).get("content"), list) else []:
        if b.get("type") == "text":
            b["text"] = "All tests pass now | <img src=x> `code` 100%\r::set-env name=X::evil, and [a](http://b)."
path.write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
code, log, page, _ = step()
check("what the agent said cannot start a command of its own in the log", [x[:8] for x in log.splitlines() if x.lstrip().startswith("::")], ["::error "])
check("  nor a column, a tag or a link in the page", ([len([c for c in row.replace("\\|", "").split("|")]) for row in page.splitlines() if row.startswith("| **")], "<img" in page, "[a](" in page), ([5], False, False))

# --- where each keeps its sessions ---
machine("moved")
shutil.copytree(tmp / "one" / ".claude", tmp / "moved-claude")
shutil.copytree(tmp / "one" / ".codex", tmp / "moved-codex")
check("with nothing set, each program's own place", tally.default_roots(), ("~/.claude/projects", "~/.codex/sessions"))
os.environ.update(CLAUDE_CONFIG_DIR=str(tmp / "moved-claude"), CODEX_HOME=str(tmp / "moved-codex"))
check("  and where it has been moved, there: the setting each program has for that", "Tally read 2 sessions" in step()[1])
check("  the command goes by it too", (tally.parser().parse_args([]).claude_dir, tally.parser().parse_args([]).codex_dir), (f"{tmp / 'moved-claude'}/projects", f"{tmp / 'moved-codex'}/sessions"))

yml = next(p for p in (HERE / "action.yml", HERE / "products" / "tally" / "action.yml") if p.is_file()).read_text(encoding="utf-8")
check("the action hands over every setting it lists, under the name this reads", [x for x in ("FAIL_ON: ${{ inputs.fail-on }}", "AGENT: ${{ inputs.agent }}", "SESSIONS: ${{ inputs.sessions }}") if x not in yml], [])
check("  through the environment, never written into the script", "${{" in yml.split("run: |")[1], False)
src = (HERE / "tally_action.py").read_text(encoding="utf-8")
check("  and this reads no other", sorted(set(__import__("re").findall(r'said\("([A-Z_]+)"\)', src))), ["AGENT", "FAIL_ON", "SESSIONS"])
check("the settings that are wrong say what would be right", "contradicted, never run, stale, unverifiable" in step(FAIL_ON="wrong")[1])
check("every answer Tally has is one this can say", sorted(T.MEANS), sorted(tally.work_claims.VERDICTS))

for k, v in _was.items():
    os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
shutil.rmtree(tmp, ignore_errors=True)
if len(RAN) < FLOOR:
    fails.append(f"only {len(RAN)} checks ran; this suite has at least {FLOOR}")
print(f"ALL TALLY-ACTION TESTS PASS ({len(RAN)} checks)" if not fails else f"FAIL: {len(fails)} {fails}")
sys.exit(1 if fails else 0)
