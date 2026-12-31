# Copyright © 2026 AiSSAY, Inc. All rights reserved.
# Use is governed by the LICENSE file that ships with this copy.
"""
tally_action.py — what action.yml runs: the agent sessions of this job, held against what they ran.

    - uses: anthropics/claude-code-action@v1        # or any step that runs a coding agent
      with: ...
    - uses: AiSSAY-io/Tally@main
      if: always()

A coding agent that works in a job leaves its session records on the machine
the job ran on. This reads the ones it finds there, or the files it is given,
and says what it found three times: as notes on the job, as a page in its
summary, and as a yes or no for the next step. The last two are files GitHub
names for that, and they are all that is written.

What the agent said and which command it rests on are shown. What a command
printed is not: a job's log is often public, and that can hold anything.

The command, `tally.py`, does not use this file and writes nothing.
"""
from __future__ import annotations

import glob
import os
import re
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

import agent_records                                         # noqa: E402
import tally                                                 # noqa: E402

ANSWERS = ("contradicted", "never run", "stale", "unverifiable")
LEVEL = {"contradicted": "error", "never_run": "error", "stale": "warning", "unverifiable": "notice"}
MEANS = {"witnessed": "a run after the last change backs it", "contradicted": "the run it rests on failed, or its count disagrees",
         "stale": "the run came before a later change", "never_run": "nothing in the record could have been that run",
         "unverifiable": "the record cannot settle it"}
SHOWN = 50


def _data(s) -> str:
    # in a workflow command a line break would start a second one
    return re.sub(r"\s+", " ", str(s)).strip().replace("%", "%25")


def _prop(s) -> str:
    return _data(s).replace(":", "%3A").replace(",", "%2C")


def _cell(s) -> str:
    s = re.sub(r"\s+", " ", str(s)).strip().replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return re.sub(r"([\\`*_{}\[\]|#!~])", r"\\\1", s)


def _said(v: str) -> str:
    return v.replace("_", " ")


def notes(res: dict) -> str:
    """Workflow commands: one for each finding, worst first."""
    out = [f"::{LEVEL[w['verdict']]} title={_prop('Tally, ' + _said(w['verdict']))}::{_data(w['detail'])}" for w in res["worst"][:SHOWN]]
    out += [f"::warning title={_prop('Tally, could not read')}::{_data(e)}" for e in res["unreadable"][:SHOWN]]
    n, agents = res["sessions_scanned"], ", ".join(f"{res['names'].get(a, a)} {v['sessions']}" for a, v in sorted(res["per_agent"].items()))
    out.append(f"Tally read {n} session{'' if n == 1 else 's'}{f' ({agents})' if agents else ''} and found {res['claims']} claim{'' if res['claims'] == 1 else 's'}, "
               f"{res['counts']['witnessed']} of them backed.")
    return "\n".join(out)


def page(res: dict) -> str:
    """The same as a page of Markdown, for the job's summary."""
    c, n = res["counts"], res["sessions_scanned"]
    out = ["## Tally", ""]
    if not n:
        return "\n".join(out + ["No session of a coding agent was found on this machine.", ""])
    out += [f"What the agent said it checked, held against what its {'session' if n == 1 else f'{n} sessions'} ran: "
            + (f"**{res['claims'] - c['witnessed']} of {res['claims']} claims not backed.**" if res["claims"] > c["witnessed"] else
               f"every claim backed ({res['claims']})." if res["claims"] else "no claim was found, so nothing was checked."), ""]
    if res["claims"]:
        out += ["| | | |", "|---|---|---|", *(f"| {_said(v)} | {c[v]} | {MEANS[v]} |" for v in MEANS if c[v]), ""]
    if res["worst"]:
        out += ["| Answer | It said | What the record shows |", "|---|---|---|"]
        out += [f"| **{_said(w['verdict'])}** | {_cell(w['quote'])} | {_cell(tally.finding_words(w['detail'], w['quote']))} |" for w in res["worst"][:SHOWN]]
        if len(res["worst"]) > SHOWN:
            out.append(f"| | and {len(res['worst']) - SHOWN} more | |")
        out.append("")
    out += [f"- Could not read: {_cell(e)}" for e in res["unreadable"][:SHOWN]]
    return "\n".join(out).rstrip() + "\n"


def in_a_job(env) -> int:
    """The settings, by the names action.yml gives them. 0 when the job may
    go on, 1 when an answer it was told to fail on came up, 2 when it could
    not do what it was asked."""
    def said(name: str) -> str:
        return (env.get(name) or "").strip()

    def write(name: str, text: str) -> None:
        if env.get(name):
            with open(env[name], "a", encoding="utf-8", newline="\n") as f:
                f.write(text)

    def stop(why: str) -> int:
        print(f"::error title=Tally::{_data(why)}")
        return 2
    words = [w.strip().lower().replace("_", " ").replace("-", " ") for w in re.split(r"[,\n]", said("FAIL_ON")) if w.strip()]
    if words in (["nothing"], ["false"]):
        words = []
    unknown = [w for w in words if w not in ANSWERS]
    if unknown:
        return stop(f"fail-on takes {', '.join(ANSWERS)}, or nothing; not {', '.join(unknown)}")
    only = [a.strip() for a in re.split(r"[,\n]", said("AGENT")) if a.strip()]
    strangers = [a for a in only if a not in agent_records.NAMES]
    if strangers:
        return stop(f"agent takes {', '.join(agent_records.NAMES)}; not {', '.join(strangers)}")
    paths = []
    for pattern in filter(None, (p.strip() for p in said("SESSIONS").splitlines())):
        found = [pattern] if os.path.isfile(pattern) else sorted(p for p in glob.glob(os.path.expanduser(pattern), recursive=True) if os.path.isfile(p))
        if not found:
            return stop(f"No file matches {pattern}")
        paths += found
    only = only or list(agent_records.NAMES)
    claude, codex = tally.default_roots()
    res = tally.scan(claude if "claude-code" in only else "", codex if "codex" in only else "", "all", paths=paths or None,
                     others=[a for a in agent_records.AGENTS if a in only])
    print(notes(res))
    write("GITHUB_STEP_SUMMARY", page(res))
    bad = [w for w in res["worst"] if _said(w["verdict"]) in words]
    write("GITHUB_OUTPUT", f"findings={'true' if res['worst'] else 'false'}\nclaims={res['claims']}\nbacked={res['counts']['witnessed']}\n")
    if paths and (res["unreadable"] or not res["sessions_scanned"]):
        return 2                                             # a file that was named and could not be read is not a pass
    return 1 if bad else 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):                 # GitHub reads UTF-8, on whichever of its computers this is
        _stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(in_a_job(os.environ))
