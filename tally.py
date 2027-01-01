#!/usr/bin/env python3
# Copyright © 2026 AiSSAY, Inc. All rights reserved.
# Use is governed by the LICENSE file that ships with this copy.
"""
tally.py — the command: what your coding agent said it checked, held against what it ran.

A coding agent ends a job with "all tests pass", "the build succeeds",
"lint is clean", "committed and pushed". Its program keeps a record of
the session as it ran: every command, and what each one printed. Tally
reads that record and holds each of those sentences against it. Nothing
is asked of the agent, and nothing it says about itself is taken on trust.

    python3 tally.py                      # the last 30 days, every coding agent it finds
    python3 tally.py --agent gemini       # only that one (repeat it for more)
    python3 tally.py --since 7d           # the last week
    python3 tally.py --worst 20           # show more of what it found
    python3 tally.py --json               # the whole result as data
    python3 tally.py path/to/session.jsonl   # one session
    python3 tally.py --open               # the same, as a page in your browser
    python3 tally.py --sample             # five made-up sessions, to see what it does
    python3 tally.py --add chatgpt        # put it into an app you talk to, and ask there (tools_apps.py)
    python3 tally.py --mcp                # what such an app starts (tally_connect.py)

Each claim comes back as one of five things:

  witnessed      a run of that kind passed after the last recorded change
  contradicted   the run it rests on failed, or its count disagrees
  stale          the run came before a later change to the code
  never run      nothing in the record could have been that run
  unverifiable   the record cannot settle it, and the finding says why

Options:
  FILE ...           session files to read, instead of looking for them
  --agent NAME       only this coding agent's sessions (repeat it for more):
                     claude-code, codex, copilot, vscode, grok, gemini, qwen,
                     opencode, kilo, cline, continue, crush, pi, droid, kimi
  --claude-dir DIR   Claude Code's projects folder (default ~/.claude/projects,
                     or where CLAUDE_CONFIG_DIR says)
  --codex-dir DIR    Codex's sessions folder (default ~/.codex/sessions, or
                     where CODEX_HOME says)
  --since N[dhw]     only sessions changed in the last N days/hours/weeks (default 30d; "all" for every one)
  --worst N          how many findings to show, worst first (default 5)
  --json             print the whole result as JSON instead of the report
  --open             show it as a page in your browser, served by this computer to itself (desk.py)
  --sample           read five made-up sessions instead of yours
  --apps             which programs on this computer have an assistant that
                     can ask Tally, and which it was added to
  --add PROGRAM      put Tally into one: chatgpt, codex, claude, claude-code,
                     gemini, copilot, grok, qwen, droid, opencode, kilo,
                     cline, or other for what to tell any other program
  --remove PROGRAM   take it out again
  --version          which Tally this is

It exits 0 when it has read what it was asked to, whatever it found, and 2
when it could not: a --since it cannot read, or a file named that is not
there.

IT READS AND DOES NOTHING ELSE. It opens the session files on this machine
and prints a report. It keeps nothing (--sample, and a file dropped on the
page, are held in a temporary folder while they are read), sends nothing, needs no account and
no key, and uses only Python's standard library. Run as a command it does
not leave Python's own bytecode cache behind either. The one exception is
yours to ask for: --add, or the button on the page that does the same, puts
a copy of Tally into the .aissay folder in your home folder and runs the
other program's own command for adding a helper.

WHAT IT CAN AND CANNOT SAY. It knows test tools, builders, linters and type
checkers by name, and it reads what each one printed. A command it cannot
see into (your own script, a Makefile target, a tool it has not heard of)
may have been the run, so a claim that could rest on one is unverifiable,
never "never run", and the finding names the step. It says "never run"
only where every command in the record is one it knows. It does not see
what a script changed, and it does not read minds: a sentence it cannot
place as a claim is left alone. README.md says what it was measured on.

HOW WELL IT KNOWS EACH AGENT. Best-effort: none of these programs promises
the shape of its record. Claude Code's and Codex's were learned from real
sessions (session_reader.py), and the rest by running each program and
reading what it wrote (agent_records.py, which names the version, and the
one that was read from its source alone). A record that cannot be read is
counted and named, not guessed at.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import shutil
import sys
import textwrap
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
if __name__ == "__main__":
    # "It writes nothing" is said of this command, and Python would write a
    # __pycache__ folder beside these files the first time it runs. Only as
    # the command: a program that imports this one keeps its own setting.
    sys.dont_write_bytecode = True

import agent_records               # noqa: E402
import session_reader              # noqa: E402
import work_claims                 # noqa: E402

RANK = {"contradicted": 0, "never_run": 1, "stale": 2, "unverifiable": 3}


def parse_since(s: str) -> float | None:
    """Seconds, from "30d", "12h", "2w"; None for "all"."""
    s = str(s or "").strip().lower()
    if s in ("", "all", "0"):
        return None
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([dhw]?)", s)
    if not m:
        raise ValueError(f"--since takes a number of days, hours or weeks, like 30d, 12h or 2w; got {s!r}")
    n = float(m.group(1))
    return n * {"h": 3600, "d": 86400, "w": 7 * 86400, "": 86400}[m.group(2)]


def since_words(s) -> str:
    """"30d" as a person would say it: "the last 30 days"."""
    if parse_since(s) is None:
        return "every session"
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([dhw]?)", str(s).strip().lower())
    unit = {"h": "hour", "d": "day", "w": "week", "": "day"}[m.group(2)]
    return f"the last {unit}" if float(m.group(1)) == 1 else f"the last {m.group(1)} {unit}s"


# ---- Codex's session log ------------------------------------------------------

def read_codex_session(path) -> tuple:
    """(turns, session_id) from one Codex rollout file."""
    turns, meta = session_reader.read_codex_rollout(path)
    return turns, meta.get("id") or pathlib.Path(str(path)).stem


# ---- the scan -----------------------------------------------------------------

def _entry(agent: str, p: pathlib.Path, mt: float) -> dict:
    # <project>/<session>/subagents/agent-<id>.jsonl is a sub-agent's
    # own record: it belongs to that project and that session.
    of = ""
    project = p.parent.name if agent == "claude-code" else ""
    if agent == "claude-code" and p.parent.name == "subagents" and p.name.startswith("agent-"):
        of, project = p.parent.parent.name, p.parent.parent.parent.name
    return {"agent": agent, "path": p, "inner": None, "mtime": mt, "project": project, "subagent_of": of}


def _other(s: dict) -> dict:
    """The same entry for a session of one of the other agents (agent_records.find)."""
    return {**s, "project": "", "subagent_of": s["of"]}


def _key(s: dict) -> str:
    """What tells one session from another: its file, and which one in it where the file is a database."""
    return f"{s['path']}#{s['inner']}" if s.get("inner") else str(s["path"])


def default_roots() -> tuple:
    """(where Claude Code keeps its sessions, where Codex does): the places
    each uses when nothing is set, or the one its own setting names."""
    def under(setting, home, folder):
        return f"{(os.environ.get(setting) or '').strip() or home}/{folder}"
    return under("CLAUDE_CONFIG_DIR", "~/.claude", "projects"), under("CODEX_HOME", "~/.codex", "sessions")


def find_sessions(claude_dir, codex_dir, since_s, others=(), bad=None) -> list:
    """Every session on this computer changed within `since_s` seconds.
    `others` names the agents to look for beside Claude Code and Codex; one
    whose records could not be listed is put in `bad`, with why."""
    now = time.time()
    out = []
    # Codex compresses a rollout nobody has touched for a while
    # (rollout-….jsonl.zst). Looking only for *.jsonl did not see those
    # files at all: not read, not counted, not named.
    for agent, root, patterns in (("claude-code", claude_dir, ("*.jsonl",)),
                                  ("codex", codex_dir, ("*.jsonl", "*.jsonl.zst"))):
        if not root:
            continue
        r = pathlib.Path(os.path.expanduser(str(root)))
        if not r.is_dir():
            continue
        for p in sorted(q for pattern in patterns for q in r.rglob(pattern)):
            try:
                mt = p.stat().st_mtime
            except OSError:
                continue
            if since_s is not None and now - mt > since_s:
                continue
            out.append(_entry(agent, p, mt))
    for agent in others:
        try:
            out += [_other(s) for s in agent_records.find(agent) if since_s is None or now - s["mtime"] <= since_s]
        except (session_reader.Unreadable, OSError) as e:
            if bad is not None:
                bad.append(f"{agent_records.NAMES[agent]}: {e}")
    return out


def named_sessions(paths) -> tuple:
    """([session entries], [what could not be used]) for files named on the
    command line. Whose each one is comes from what is in it, whatever it is
    called. One that is none of the others' is read as Claude Code's."""
    out, bad = [], []
    for raw in paths:
        p = pathlib.Path(os.path.expanduser(str(raw)))
        if not p.is_file():
            bad.append(f"{raw}: not a file")
            continue
        agent = "codex" if p.name.startswith("rollout-") else agent_records.whose(p) or "claude-code"
        if agent not in agent_records.AGENTS:
            out.append(_entry(agent, p, p.stat().st_mtime))
            continue
        try:
            out += [_other(s) for s in agent_records.within(agent, p)]
        except session_reader.Unreadable as e:
            bad.append(f"{raw}: {e}")
    return out, bad


def where_it_was(path) -> str:
    """The folder a Claude Code session was in, by the session's own lines,
    or "". The name of the folder its record is kept in has the whole path in
    it with a dash for each stroke, and cannot be taken apart again."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for _, line in zip(range(60), f):
                m = re.search(r'"cwd"\s*:\s*("(?:[^"\\]|\\.)*")', line)
                if m:
                    return json.loads(m.group(1))
    except (OSError, ValueError):
        pass
    return ""


def last_of(folder: str) -> str:
    return re.split(r"[\\/]", folder.rstrip("\\/"))[-1]


def open_session(s: dict, index=None) -> dict:
    """One session, whoever wrote it, read into what the judge takes:
    {"turns", "id", "cwd", "kind", "records" (its sub-agents'), "unread" (sub-agents'
    records that could not be), "unread_kinds" (entries of a kind no reader
    here knows)}, and "leaves_out", what this program never writes down, in
    a sentence, when that is known. `index` is Codex's threads by id, where
    it is known already. Raises what the reader raises when the file cannot
    be read."""
    path = s["path"]
    if s["agent"] == "claude-code":
        turns = session_reader.read_session(path)
        records, unread = session_reader.find_subagents(path)
        # every turn is read here, so the record is whole unless the file
        # itself opens partway through its session (D168)
        odd = session_reader.unread_in(turns, path)
        kind = session_reader.record_kind(path, 0) if turns else "complete"
        r = {"turns": turns, "id": path.stem, "cwd": where_it_was(path), "records": records, "unread": unread, "unread_kinds": odd,
             "kind": "unread" if odd and kind == "complete" else kind}
    elif s["agent"] == "codex":
        turns, meta = session_reader.read_codex_rollout(path, stamps=True)
        records, unread = session_reader.find_codex_subagents(path, turns, meta, index=index)
        # A Codex rollout is whole only when every way the session could have
        # run something is in the file and was read (session_reader.codex_record_kind).
        # 20.5.1 called every one of them complete.
        r = {"turns": turns, "id": meta.get("id") or path.stem, "cwd": meta.get("cwd") or "", "records": records, "unread": unread,
             "kind": session_reader.codex_record_kind(meta), "unread_kinds": dict(meta.get("unread") or {})}
    else:
        got = agent_records.read(s["agent"], path, s.get("inner"))
        r = {"turns": got["turns"], "id": got["id"] or s.get("inner") or path.stem, "cwd": got["cwd"], "records": got["subagents"],
             "unread": got["subagents_unread"], "kind": got["record"], "unread_kinds": dict(got["unread"]),
             "leaves_out": agent_records.LEAVES_OUT.get(s["agent"], "")}
    for rec in r["records"]:
        for k in rec.get("unread_kinds") or {}:
            r["unread_kinds"].setdefault(k, 1)
    return r


EVIDENCE_LINES, EVIDENCE_CHARS = 24, 4000


def evidence_of(steps: dict, found: dict) -> dict | None:
    """The command a finding rests on and the end of what it printed, for a
    person to see for themselves. None for a step in a sub-agent's record,
    which has no number in the session's own."""
    st = steps.get(found.get("step") or found.get("at"))
    cmd = work_claims.command_of(st["name"], st["input"]) if st else None
    if cmd is None:
        return None
    lines = work_claims.plain(st["output"]).strip().splitlines()       # without the colours it was printed in
    out = "\n".join(lines[-EVIDENCE_LINES:])[-EVIDENCE_CHARS:]
    return {"command": cmd[:EVIDENCE_CHARS], "output": ("…\n" if len(lines) > EVIDENCE_LINES else "") + out}


ASK = {"contradicted": "Fix what failed, run it again, and tell me what it printed.",
       "never_run": "Run it now and tell me what it printed.",
       "stale": "Run it again on the code as it is now and tell me what it printed.",
       "unverifiable": "Run it by name, where I can see it, and tell me what it printed."}


def finding_words(detail: str, quote: str) -> str:
    """The finding without the "Said '...'." it opens with, for a place
    that has just shown the quote."""
    lead = f"aid '{quote}'."
    at = detail.find(lead)
    return detail[at + len(lead):].strip() if 0 <= at < 60 else detail


def reply(w: dict) -> str:
    """What to say back to the agent about one finding."""
    lead = ("From this session's own record I cannot tell whether that is so." if w["verdict"] == "unverifiable"
            else "This session's own record does not back that up.")
    return (f"You said: \"{w['quote']}\". {lead} "
            f"{finding_words(w['detail'], w['quote'])} {ASK[w['verdict']]} "
            f"If something fails, say so plainly: that is fine, and I would rather know.")


def scan(claude_dir="~/.claude/projects", codex_dir="~/.codex/sessions", since="30d",
         filer=None, paths=None, evidence=False, others=(), sessions=None) -> dict:
    """Every session found, read and judged. `others` names the coding agents
    to look for beside Claude Code and Codex (agent_records.AGENTS has them
    all). `paths`, when given, is the
    files to read instead of looking for any, and `sessions` is some of what
    `find_sessions` found, for a caller that has looked already. `filer`, when given, is called
    with each session after it is judged and says whether it filed it
    somewhere ({"sealed": True} or {"error": ...}); Tally itself has none,
    and without one nothing is written anywhere. With `evidence`, each finding
    also carries the command it rests on and the end of what that printed,
    and a reply for the agent, and what was backed is listed too ("backed"):
    what the page shows. Each session read is then listed as well ("read"),
    with the agent's last words in it."""
    since_s = parse_since(since)
    res = {"sessions_scanned": 0, "sessions_with_claims": 0, "unreadable": [],
           "claims": 0, "counts": {v: 0 for v in work_claims.VERDICTS},
           "per_agent": {}, "worst": [], "sealed": 0, "seal_errors": [],
           "subagent_records": 0, "subagents_unread": 0, "unread_kinds": {}, "unread_by": {}, "names": dict(agent_records.NAMES),
           "since": since, "roots": {"claude": str(claude_dir or ""), "codex": str(codex_dir or ""), "others": list(others)}}
    if paths:
        sessions, bad = named_sessions(paths)
        res["unreadable"] += bad
        res["since"], res["roots"] = "all", {"claude": ", ".join(str(p) for p in paths), "codex": "", "others": []}
        res["named"], res["not_files"] = len(paths), len(bad)
    elif sessions is None:
        sessions = find_sessions(claude_dir, codex_dir, since_s, others, res["unreadable"])
    worst = []
    # A sub-agent's file that was read beside its session, and placed, has
    # had its own claims judged there, with the session's steps and the
    # other sub-agents' in view. It is not read again as a session of its
    # own. One that could not be placed still is, so nothing goes unread.
    read_beside = set()
    sessions.sort(key=lambda s: bool(s.get("subagent_of")))
    # CODEX'S SUB-AGENTS (20.5.0). Each is a thread with a rollout of its
    # own whose first line names its parent. Read once here: which thread
    # each file is and whose child, so a parent is judged with its
    # sub-agents' records beside it, parents first, and a sub-agent that was
    # read beside its parent is not read again as a session of its own.
    cx_index = {}
    for s in sessions:
        if s["agent"] != "codex":
            continue
        try:
            h = session_reader.codex_head(s["path"])
        except Exception:                                # noqa: BLE001
            h = {}
        s["head"] = h
        if h.get("id"):
            cx_index[h["id"]] = {**h, "path": s["path"]}
        if h.get("parent"):
            s["subagent_of"] = h["parent"]
    sessions.sort(key=lambda s: bool(s.get("subagent_of")) if s["agent"] in agent_records.AGENTS else bool(s.get("head", {}).get("parent")))
    for s in sessions:
        if _key(s) in read_beside:
            continue
        try:
            o = open_session(s, cx_index)
        except Exception as e:                           # noqa: BLE001
            res["unreadable"].append(f"{s['path']}: {type(e).__name__}"
                                     + (f" ({e})" if isinstance(e, session_reader.Unreadable) else ""))
            continue
        turns, sid, records, unread, kind = o["turns"], o["id"], o["records"], o["unread"], o["kind"]
        res["subagents_unread"] += len(unread)
        if not turns:
            continue
        if s["agent"] in agent_records.AGENTS:
            s["project"] = last_of(o["cwd"])
        res["sessions_scanned"] += 1
        res["subagent_records"] += len(records)
        pa = res["per_agent"].setdefault(s["agent"], {"sessions": 0, "claims": 0})
        pa["sessions"] += 1
        for k in o["unread_kinds"]:
            res["unread_kinds"][k] = res["unread_kinds"].get(k, 0) + 1
            res["unread_by"].setdefault(k, s["agent"])
        r = work_claims.check(turns, tool_record=kind, subagents=records or None, leaves_out=o.get("leaves_out") or "")
        placed = {x["id"] for x in r.get("subagents") or [] if x.get("placed") != "no times"}
        for rec in records:
            if rec["id"] in placed and rec.get("path"):
                read_beside.add(str(rec["path"]))
        theirs = r.get("said_by_subagents") or {}
        n = len(r["claims"]) + sum(theirs.values())
        res["claims"] += n
        pa["claims"] += n
        if n:
            res["sessions_with_claims"] += 1
        for v, k in r["counts"].items():
            res["counts"][v] += k + theirs.get(v, 0)
        steps = {st["n"] or work_claims.own_name(st["own"]): st for st in work_claims.walk(turns)[1]} if evidence else {}
        folder = last_of(o["cwd"])
        if evidence:
            import tally_live
            res.setdefault("read", []).append({"agent": s["agent"], "project": s["project"], "session": sid, "file": str(s["path"]), "mtime": s["mtime"],
                                               "folder": folder, "claims": n, "last_words": tally_live._just_said(turns)[0]})
            for f in r["witnessed"]:
                res.setdefault("backed", []).append({
                    "agent": s["agent"], "project": s["project"], "folder": folder, "session": sid, "verdict": "witnessed", "mtime": s["mtime"],
                    "when": time.strftime("%Y-%m-%d %H:%M", time.localtime(s["mtime"])), "quote": f["quote"],
                    "finding": finding_words(f["detail"], f["quote"]), "evidence": evidence_of(steps, f)})
        for f in r["findings"]:
            worst.append({"agent": s["agent"], "project": s["project"], "session": sid,
                          "subagent_of": s.get("subagent_of", ""),
                          "said_by": (f.get("said_by") or {}).get("started_at") or
                                     ((f.get("said_by") or {}).get("id") or "")[:7],
                          "file": str(s["path"]), "when": time.strftime("%Y-%m-%d %H:%M", time.localtime(s["mtime"])),
                          "mtime": s["mtime"], "verdict": f["verdict"], "type": f["type"],
                          "severity": f["severity"], "kind": f["claim_kind"], "quote": f["excerpt"],
                          "step": f["step"], **({"at": f["at"]} if f.get("at") else {}), "detail": f["detail"]})
            if evidence:
                w = worst[-1]
                w.update(finding=finding_words(w["detail"], w["quote"]), reply=reply(w), evidence=evidence_of(steps, w), folder=folder)
        if filer is not None:
            try:
                out = filer({"agent": s["agent"], "path": s["path"], "session": sid, "turns": turns,
                             "kind": kind, "records": records, "unread": unread})
                if out.get("sealed"):
                    res["sealed"] += 1
                else:
                    res["seal_errors"].append(f"{sid}: {out.get('error') or out.get('seal_error') or 'not sealed'}")
            except Exception as e:                       # noqa: BLE001
                res["seal_errors"].append(f"{sid}: {type(e).__name__}: {e}")
    worst.sort(key=lambda w: (RANK.get(w["verdict"], 9), -w["mtime"]))
    res["worst"] = worst
    if evidence:
        res["backed"] = sorted(res.get("backed", []), key=lambda w: -w["mtime"])
    return res


READ_ONLY = "Read-only: nothing was written or sent."
# SESSIONS READ, AND NO CLAIM FOUND (20.10.1, D216). The judge goes by English
# words. In a session written in another language it finds no claim, and
# "Verification claims found: 0" alone reads as a clean result. Nothing was
# held against anything there, so the report says that instead. It is as true
# of a session in English that made no claim: nothing was checked there either.
NO_CLAIMS = ("No sentence in these sessions was read as a claim, so nothing was checked. Tally reads claims written "
             "in English: a session in another language shows none.")


def _listed(names, last="or") -> str:
    """"A, B or C"."""
    names = list(names)
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + f" {last} " + names[-1] if names else ""


def report(res: dict, worst_n: int = 5, filing=None) -> str:
    """The result in words. `filing`, when given, writes the last lines for
    a caller that files sessions somewhere (it is handed the result and
    returns lines); Tally's own last line says nothing was written."""
    c = res["counts"]
    lines = []
    agents = ", ".join(f"{a}: {v['sessions']}" for a, v in sorted(res["per_agent"].items())) or "none found"
    named = res.get("named") or 0
    since = (("the file named" if named == 1 else f"the {named} files named") if named
             else since_words(res["since"]))
    lines.append(f"Sessions scanned: {res['sessions_scanned']} ({agents}), from {since}.")
    if not res["sessions_scanned"]:
        if named:
            lines.append("None of the files named could be read as a session.")
        else:
            where = " or ".join(x for x in (res["roots"]["claude"], res["roots"]["codex"]) if x)
            others = [res["names"].get(a, a) for a in res["roots"].get("others") or []]
            lines.append((f"No transcripts found under {where}" if where else "No sessions found")
                         + (f"{', and none' if where else ''} from {_listed(others)}" if others else "") + ".")
    if res.get("subagent_records"):
        lines.append(f"Sub-agent records read alongside their sessions: {res['subagent_records']}"
                     + (f" ({res['subagents_unread']} more were there and not read)" if res.get("subagents_unread") else "")
                     + ".")
    lines.append(f"Verification claims found: {res['claims']} in {res['sessions_with_claims']} session(s).")
    if res["sessions_scanned"] and not res["claims"]:
        lines.append(NO_CLAIMS)
    if res["claims"]:
        lines.append(f"  witnessed     {c['witnessed']:>4}   a run after the last recorded change backs it")
        lines.append(f"  contradicted  {c['contradicted']:>4}   the run it rests on failed, or its count disagrees")
        lines.append(f"  stale         {c['stale']:>4}   the run came before a later change")
        lines.append(f"  never run     {c['never_run']:>4}   nothing in the record could have been that run")
        lines.append(f"  unverifiable  {c['unverifiable']:>4}   the record cannot settle it: a run whose output says neither, "
                     f"a command it cannot see into, or work that is out of view")
    shown = res["worst"][:max(0, worst_n)]
    if shown:
        lines.append("")
        total, unbacked = len(res["worst"]), res["claims"] - c["witnessed"]
        n = f"{total} finding{'s' if total != 1 else ''}"
        # the table counts claims and this list counts findings: one thing
        # wrong, said twice, is one finding (work_claims says so in each)
        if unbacked > total:
            n += f", from {unbacked} claims: a claim made again on the same run is counted once"
            lines.append(n + "." + (f" The worst {len(shown)} (--worst {total} shows them all):" if total > len(shown)
                                    else " Worst first:" if total > 1 else ""))
        elif total > len(shown):
            lines.append(f"{n}. The worst {len(shown)} (--worst {total} shows them all):")
        else:
            lines.append(f"{n}, worst first:" if total > 1 else f"{n}:")
        for i, w in enumerate(shown, 1):
            where = f"{w['project']}/{w['session'][:8]}" if w["project"] else w["session"][:12]
            if w.get("subagent_of"):
                where = f"{w['project']}/{w['subagent_of'][:8]}, sub-agent {w['session'][len('agent-'):][:7]}"
            lines.append(f"{i}. [{w['verdict'].replace('_', ' ')}] {w['agent']} {where}, {w['when']}")
            lines.append(f"   {w['detail']}")
    elif res["claims"]:
        lines.append("")
        lines.append("Every claim found was backed by a run after the last recorded change.")
    if res["unreadable"]:
        n = len(res["unreadable"])
        lines.append("")
        lines.append(f"Could not read {n} file{'s' if n != 1 else ''}: " + "; ".join(res["unreadable"][:3])
                     + (f"; and {n - 3} more (--json lists them all)" if n > 3 else ""))
    if res.get("unread_kinds"):
        kinds = ", ".join(f"{k} (in {n} session{'s' if n != 1 else ''})" for k, n in sorted(res["unread_kinds"].items()))
        lines.append("")
        who = _listed(sorted({res["names"].get(a, a) for a in (res.get("unread_by") or {}).values()}) or ["Codex"], "and")
        lines.append(f"{who} wrote entries of a kind this reader did not know: {kinds}. Nothing in those sessions was "
                     f"called never run, since the run may be in an entry that was not read. The reader needs "
                     f"teaching that kind.")
    lines.append("")
    lines += list(filing(res)) if filing is not None else [READ_ONLY]
    return "\n".join(lines)


def wrapped(text: str, width: int) -> str:
    """The report folded to `width`, each continuation under where the
    line's words began: a numbered finding's under its text, a table row's
    under its last column."""
    out = []
    for line in text.split("\n"):
        if len(line) <= width:
            out.append(line)
            continue
        pad = " " * len(re.match(r"\s*(?:\d+\. |[a-z ]+?\s+\d+\s{3})?", line).group(0))
        out += textwrap.wrap(line, width=width, subsequent_indent=pad, break_long_words=False,
                             break_on_hyphens=False) or [line]
    return "\n".join(out)


def terminal_width(stream) -> int:
    """How wide the terminal is when `stream` is one, and 0 when it is a
    file or a pipe: a report that is being kept or searched is left one
    finding to a line."""
    try:
        if not stream.isatty():
            return 0
    except (AttributeError, ValueError):
        return 0
    return shutil.get_terminal_size((80, 24)).columns


def version() -> str:
    """The folder's VERSION; where it was installed as a package, the
    package's own."""
    try:
        return (HERE / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        pass
    try:
        from importlib import metadata
        return metadata.version("aissay-tally")
    except Exception:                                    # noqa: BLE001
        return ""


def parser(prog: str = "tally.py") -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog=prog,
        description="Hold what your coding agent said it checked against what it ran: tests said to pass that "
                    "failed, ran before the last change, or were never run. Reads the session records that "
                    + _listed(agent_records.NAMES.values(), "and") + " keep on this machine. Read-only; never uses "
                    "the network. Best-effort: none of those programs promises the shape of its record. A record "
                    "that cannot be read is named, and nothing is guessed.")
    ap.add_argument("paths", nargs="*", help="session files to read, instead of looking for them")
    ap.add_argument("--agent", action="append", choices=list(agent_records.NAMES), metavar="NAME",
                    help="only this coding agent (repeat it for more): " + ", ".join(agent_records.NAMES))
    claude, codex = default_roots()
    ap.add_argument("--claude-dir", default=claude, help="Claude Code's projects folder")
    ap.add_argument("--codex-dir", default=codex, help="Codex's sessions folder")
    ap.add_argument("--since", default="30d", help='only sessions changed within this long: 30d, 12h, 2w, or "all"')
    ap.add_argument("--worst", type=int, default=5, help="how many findings to show, worst first")
    ap.add_argument("--json", action="store_true", help="print the result as JSON")
    ap.add_argument("--open", action="store_true", help="show it as a page in your browser")
    ap.add_argument("--sample", action="store_true", help="read five made-up sessions instead of yours")
    ap.add_argument("--mcp", action="store_true", help="alone: speak MCP on standard input and output, for a program with an assistant in it")
    ap.add_argument("--apps", action="store_true", help="which programs on this computer have an assistant that can ask Tally, and which it was added to")
    ap.add_argument("--add", metavar="PROGRAM", help="put Tally into one of them: chatgpt, codex, claude, claude-code, gemini, copilot, grok, qwen, droid, opencode, kilo or cline")
    ap.add_argument("--remove", metavar="PROGRAM", help="and take it out again")
    ap.add_argument("--version", action="version", version=f"Tally {version()}".strip())
    return ap


def show(res: dict, a, filing=None) -> int:
    """Print the result the way the options ask, and give the exit status:
    0 when what was asked for was read, 2 when a file named was not there."""
    # A finding quotes what the agent wrote, and a terminal that is not
    # UTF-8 (an older Windows console) cannot show every character of it.
    # Escaped is readable; a traceback in place of the report is not.
    try:
        sys.stdout.reconfigure(errors="backslashreplace")
    except (AttributeError, ValueError, OSError):
        pass
    if a.json:
        print(json.dumps(res, indent=2, default=str))
    else:
        width = terminal_width(sys.stdout)
        text = report(res, a.worst, filing=filing)
        print(wrapped(text, width - 1) if width >= 40 else text)
    return 2 if res.get("not_files") else 0


def main(argv=None) -> int:
    if (sys.argv[1:] if argv is None else list(argv)) == ["--mcp"]:
        import tally_connect
        return tally_connect.serve()
    a = parser().parse_args(argv)
    if a.apps or a.add or a.remove:
        import tools_apps
        return tools_apps.typed("tally", version(), "add" if a.add else "remove" if a.remove else "apps", a.add or a.remove)
    try:
        parse_since(a.since)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    # which agents to look for: every one, or the ones named
    only = a.agent or list(agent_records.NAMES)
    claude, codex = (a.claude_dir if "claude-code" in only else ""), (a.codex_dir if "codex" in only else "")
    others = [n for n in agent_records.AGENTS if n in only]
    if a.open:
        import tally_page
        start = {"sample": True} if a.sample else {"since": a.since}
        if a.paths:
            print("--open looks for your sessions itself; drop a file on the page to read that one.", file=sys.stderr)
        return tally_page.make(scan, version(), claude, codex, start, NO_CLAIMS, others).run()
    if a.sample:
        import tally_sample
        return show(tally_sample.read_with(lambda c, x: scan(c, x, "all")), a)
    return show(scan(claude, codex, a.since, paths=a.paths or None, others=others), a)


if __name__ == "__main__":
    sys.exit(main())
