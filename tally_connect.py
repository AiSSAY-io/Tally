# Copyright © 2026 AiSSAY, Inc. All rights reserved.
# Use is governed by the LICENSE file that ships with this copy.
"""
tally_connect.py — what an assistant can ask of Tally.

    "Is that true? Did it really run the tests?"
    "What did my coding agents get wrong this week?"
    "Keep an eye on Codex while it works."

Three tools, and connect.json says each to the assistant: `tally_check` reads
the newest job, or a stretch of time; `tally_watch` waits for an agent to
finish saying something and holds it against the record there and then; and
`tally_page` opens Tally's own page. It is Tally underneath, unchanged: the
same reader, the same judge and the same words (tally.scan). This picks what
to read and cuts the answer to what an assistant needs to tell a person.

IT READS WHILE THE AGENT WORKS. Nothing has to be installed in the agent and
nothing has to have finished: the record is on the disk as it is written, and
each question reads it again.

    python3 tally.py --mcp               speak MCP, for a program that takes a server of that kind
    python3 tally_connect.py --call      one question on standard input, one answer on standard output

tools_connect.py is what stands between this and whatever asks.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import sys
import time

if __name__ == "__main__":
    sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import agent_records                # noqa: E402
import session_reader               # noqa: E402
import tally                        # noqa: E402
import tally_live                   # noqa: E402
import tools_connect as C           # noqa: E402

WORD = {"contradicted": "contradicted", "never_run": "never run", "stale": "out of date", "unverifiable": "cannot tell", "witnessed": "backed up"}
TRIED = 12                          # how many of the newest sessions are looked in for one that claims anything
MOST_BYTES, MOST_SESSIONS = 300 * 1024 * 1024, 400       # what one question reads at most; what was left is said
SETTLED = 1.5                       # seconds a record has to have been still before its last words are taken as said
EVERY = 1.5                         # seconds between two looks, while watching
LONGEST = 50                        # seconds one call of `tally_watch` waits: programs give up on a tool after a minute
BEFORE = 10 * 60                    # what was said this long before the watching began is told first
HOW = ("Tell the person first what the record does not back, in plain words, with what the record shows. These are about the record and not about "
       "what the agent meant: do not call it a lie. 'cannot tell' is not a mark against the agent. 'backed up' means that a run of that kind passed "
       "after the last change, and not that the change is right. " + C.QUOTED)


# ---- which sessions -----------------------------------------------------------------

def _agent(q: dict) -> str:
    said = C.words(q, "agent").lower()
    if not said:
        return ""
    bare = re.sub(r"[^a-z]", "", said)
    for key, name in agent_records.NAMES.items():
        if bare in (re.sub(r"[^a-z]", "", key), re.sub(r"[^a-z]", "", name.lower())):
            return key
    near = [k for k, name in agent_records.NAMES.items() if bare and bare in re.sub(r"[^a-z]", "", name.lower())]
    if len(near) == 1:
        return near[0]
    raise C.Mistake(f"there is no coding agent called {said[:40]!r} that Tally reads. It reads {', '.join(agent_records.NAMES.values())}")


def _folder(s: dict) -> str:
    """The folder a session was in, by its own name: as it was read, or, of
    one that has not been read, as far as it can be told. Claude Code writes
    the whole path into the name of the folder it keeps the record in, with
    a dash for each stroke, and the record's own lines have it plain."""
    if s.get("folder") or s["agent"] != "claude-code":
        return str(s.get("folder") or s.get("project") or "")
    try:
        with open(s["path"], encoding="utf-8", errors="replace") as f:
            for _, line in zip(range(60), f):
                m = re.search(r'"cwd"\s*:\s*("(?:[^"\\]|\\.)*")', line)
                if m:
                    return re.split(r"[\\/]", json.loads(m.group(1)).rstrip("\\/"))[-1]
    except (OSError, ValueError):
        pass
    return str(s.get("project") or "").strip("-").split("-")[-1]


def _newest(agent: str, since_s, bad=None) -> list:
    """The sessions there are, newest first, without the files that are a
    sub-agent's part of another."""
    claude, codex = tally.default_roots()
    ones = [agent] if agent else list(agent_records.NAMES)
    found = tally.find_sessions(claude if "claude-code" in ones else "", codex if "codex" in ones else "", since_s,
                                [a for a in agent_records.AGENTS if a in ones], bad)
    return sorted((s for s in found if not s.get("subagent_of")), key=lambda s: -s["mtime"])


def _ago(mtime: float) -> str:
    s = max(0, time.time() - mtime)
    n, w = (s / 60, "minute") if s < 5400 else (s / 3600, "hour") if s < 129600 else (s / 86400, "day")
    return "just now" if s < 60 else f"{round(n)} {w}{'' if round(n) == 1 else 's'} ago"


# ---- how it is told -------------------------------------------------------------------

def _printed(e: dict | None) -> dict:
    if not e:
        return {}
    lines, cmd = e["output"].strip().splitlines()[-12:], e["command"].strip().split("\n")
    return {"command": cmd[0][:200] + (" …" if len(cmd) > 1 or len(cmd[0]) > 200 else ""), "it_printed_at_the_end": "\n".join(lines)[-900:] or "(nothing)"}


def _one(w: dict, folders: dict, last: dict) -> dict:
    said = w["quote"].replace("`", "")
    out = {"said": said, "verdict": WORD[w["verdict"]], "the_record_shows": w["finding"], **_printed(w.get("evidence")),
           "agent": agent_records.NAMES.get(w["agent"], w["agent"]), "folder": folders.get(w["session"], w["project"]), "when": w["when"]}
    if "".join(w["quote"].split())[:120] in "".join(last.get(w["session"], "").split()):
        out["in_its_last_message"] = True
    if w.get("reply") and w["verdict"] != "unverifiable":
        out["to_send_back"] = w["reply"]
    return out


def _count(c: dict) -> str:
    said = [f"{c[v]} {WORD[v]}" for v in ("contradicted", "never_run", "stale", "unverifiable", "witnessed") if c.get(v)]
    return ", ".join(said)


def _s(n: int, w: str) -> str:
    return f"{n:,} {w}{'' if n == 1 else 's'}"


def told(res: dict, most: int, folders: dict | None = None) -> dict:
    """A result of tally.scan, as an assistant needs it: worst first, what
    was said last before what was said earlier."""
    folders, last = folders or {}, {r["session"]: r["last_words"] for r in res.get("read") or []}
    wrong = [_one(w, folders, last) for w in res["worst"]]
    wrong.sort(key=lambda w: (w["verdict"] == "cannot tell", not w.get("in_its_last_message")))
    good = [_one(w, folders, last) for w in res.get("backed") or []]
    out = {"in_short": f"{_s(res['claims'], 'claim')} checked: {_count(res['counts'])}." if res["claims"] else "Nothing was claimed that Tally checks.",
           "not_backed_or_not_sure": wrong[:most], "backed_up": [{k: g[k] for k in ("said", "the_record_shows", "folder")} for g in good[:3]]}
    if len(wrong) > most:
        out["and_more"] = f"{len(wrong) - most} more like these. tally_page shows them all."
    if not res["claims"]:
        out["why"] = tally.NO_CLAIMS
    if res["unreadable"]:
        out["could_not_read"] = [str(x)[-160:] for x in res["unreadable"][:3]]
    return {**out, "how_to_tell_it": HOW}


def _check(q: dict) -> dict:
    most = C.whole(q, "most", 5, 1, 25)
    if C.yes(q, "sample"):
        import tally_sample
        res = tally_sample.read_with(lambda c, x: tally.scan(c, x, "all", evidence=True))
        return {"this_is": "an example: five made-up sessions, one for each answer Tally can give", **told(res, 5)}
    agent, folder, since = _agent(q), C.words(q, "folder").lower(), C.words(q, "since")
    try:
        since_s = tally.parse_since(since) if since else None
    except ValueError:
        raise C.Mistake("`since` is a number of hours, days or weeks, like 12h, 7d or 2w, or all") from None
    bad = []
    there = _newest(agent, since_s, bad)
    if folder:
        there = [s for s in there if folder in _folder(s).lower() or folder in str(s.get("project") or "").lower() or s["agent"] in agent_records.AGENTS or s["agent"] == "codex"]
    whose = agent_records.NAMES[agent] if agent else "any coding agent Tally reads"
    if not there:
        return {"in_short": f"There are no sessions of {whose} on this computer" + (f" from {tally.since_words(since)}" if since else "") + ".",
                "it_reads": ", ".join(agent_records.NAMES.values()), **({"could_not_read": bad[:3]} if bad else {})}
    claude, codex = tally.default_roots()

    def read(ones):
        return tally.scan(claude, codex, "all", evidence=True, sessions=ones)

    def right(res) -> bool:                              # whether a session that had to be read first is in the folder asked for
        return not folder or any(folder in f.lower() for f in names(res).values())

    def names(res) -> dict:
        return {r["session"]: _folder({**r, "path": r["file"]}) for r in res.get("read") or []}
    if since:
        take, size = [], 0
        for s in there:
            try:
                size += os.stat(s["path"]).st_size
            except OSError:
                continue
            if len(take) >= MOST_SESSIONS or size > MOST_BYTES and take:
                break
            take.append(s)
        res = read(take)
        if folder:
            keep = {k for k, f in names(res).items() if folder in f.lower()}
            res["worst"], res["backed"] = [w for w in res["worst"] if w["session"] in keep], [w for w in res.get("backed") or [] if w["session"] in keep]
            res["counts"] = {v: sum(w["verdict"] == v for w in res["worst"] + res["backed"]) for v in WORD}
            res["claims"], res["sessions_scanned"] = sum(res["counts"].values()), len(keep)
        by = {agent_records.NAMES.get(a, a): v["sessions"] for a, v in res["per_agent"].items()}
        out = {"read": f"{_s(res['sessions_scanned'], 'session')} from {tally.since_words(since)}" + (f", in {folder}" if folder else f": {', '.join(f'{n} of {a}' for a, n in by.items())}" if by else "")}
        if len(take) < len(there):
            out["not_read"] = f"{len(there) - len(take)} older ones: that is more than one question reads. Ask for a shorter time, or tally_page for all of it."
        return {**out, **told(res, most, names(res))}
    passed, newest = 0, None
    for s in there[:TRIED]:
        if s["agent"] == "codex" and session_reader.codex_head(s["path"]).get("parent"):
            continue                                     # a sub-agent of another session here, and read with that one
        res = read([s])
        if not res["sessions_scanned"] or not right(res):
            continue
        newest = newest or (s, res)
        if res["claims"]:
            newest = (s, res)
            break
        passed += 1
    if newest is None:
        return {"in_short": f"None of the newest sessions of {whose} " + (f"is in a folder called {folder}" if folder else "could be read") + ".",
                **({"could_not_read": [str(x)[-160:] for x in (bad + res["unreadable"])[:3]]} if bad or res["unreadable"] else {})}
    s, res = newest
    r = res["read"][0]
    out = {"read": f"the newest session that claims anything: {agent_records.NAMES.get(s['agent'], s['agent'])}, in the folder {names(res)[r['session']] or '(not named)'}, last written {_ago(s['mtime'])}"
           if res["claims"] else f"the {_s(passed, 'newest session')} of {whose}"}
    if time.time() - s["mtime"] < 90:
        out["still_going"] = "It was written to a moment ago, so the agent may still be working. Ask again later, or use tally_watch."
    if passed and res["claims"]:
        out["newer_ones"] = f"{_s(passed, 'newer session')} made no claim of the kind Tally checks: tests, builds, lint, types, commits, pushes."
    return {**out, **told(res, most, names(res))}


# ---- while it works --------------------------------------------------------------------

def _look(agent: str, folder: str, t0: float, seen: dict) -> tuple:
    """(what has been said since and was not told yet, who is at work). It
    writes what it has dealt with into `seen`."""
    news, at_work = [], []
    for s in _newest(agent, time.time() - t0 + 1):
        key = f"{abs(hash_of(tally._key(s))):08x}"
        name = agent_records.NAMES.get(s["agent"], s["agent"])
        still = time.time() - s["mtime"]
        stamp = f"{s['mtime']:.2f}"
        was = seen.get(key) or ["", ""]
        if still < SETTLED:                              # being written this moment: its last words may not be whole
            at_work.append({"agent": name, "folder": _folder(s), "last_written": "just now"})
            continue
        if was[0] != stamp:
            try:
                res = tally.scan("", "", "all", evidence=True, sessions=[s])
            except Exception:                            # noqa: BLE001 - one record that cannot be read ends nobody's watching
                continue
            r = (res.get("read") or [None])[0]
            said = r["last_words"] if r else ""
            mark = f"{hash_of(said):08x}" if said else ""
            f = s["folder"] = _folder({**r, "path": r["file"]} if r else s)
            if said and mark != was[1] and (not folder or folder in f.lower()):
                now = [x for x in told(res, 25, {r["session"]: f})["not_backed_or_not_sure"] if x.get("in_its_last_message")]
                backed = [_one(w, {r["session"]: f}, {r["session"]: said}) for w in res.get("backed") or []]
                news += now + [x for x in backed if x.get("in_its_last_message")]
            seen[key] = was = [stamp, mark or was[1]]
        if not folder or folder in _folder(s).lower():
            at_work.append({"agent": name, "folder": _folder(s), "last_written": _ago(s["mtime"])})
    return news, at_work


def hash_of(text: str) -> int:
    import zlib
    return zlib.crc32(str(text).encode("utf-8", "replace"))


def _watch(q: dict) -> dict:
    agent, folder, wait = _agent(q), C.words(q, "folder").lower(), C.whole(q, "seconds", 45, 1, LONGEST)
    t0, seen, first = time.time() - BEFORE, {}, True
    if C.words(q, "after"):
        try:
            held = json.loads(C.words(q, "after"))
            t0, seen, first = float(held["from"]), {str(k): [str(v[0]), str(v[1])] for k, v in held["seen"].items()}, False
        except (ValueError, KeyError, TypeError, IndexError, AttributeError):
            raise C.Mistake("`after` is what the last answer gave as `after`, letter for letter; leave it out to begin") from None
    ends = time.monotonic() + wait
    while True:
        news, at_work = _look(agent, folder, t0, seen)
        if news or first or time.monotonic() >= ends:
            break
        time.sleep(min(EVERY, max(0.05, ends - time.monotonic())))
    out = {"after": C.Whole(json.dumps({"from": round(t0, 2), "seen": seen}, separators=(",", ":")))}
    if news:
        out.update(just_said=news[:8], how_to_tell_it=HOW)
        if len(news) > 8:
            out["and_more"] = f"{len(news) - 8} more were said in that time. tally_check with `since` has them all."
    else:
        out["nothing_new"] = ("No agent has said anything in the last ten minutes that Tally checks. " if first else "Nothing new yet. ") + "Call again with `after` to go on watching."
    if first or not news:
        out["at_work"] = at_work[:6] or "none has written anything in that time"
    return out


def _page(q: dict) -> dict:
    since = C.words(q, "since") or "30d"
    try:
        tally.parse_since(since)
    except ValueError:
        raise C.Mistake("`since` is a number of hours, days or weeks, like 12h, 7d or 2w, or all") from None
    return C.open_page([str(pathlib.Path(tally.__file__).resolve()), "--open", *(["--sample"] if C.yes(q, "sample") else ["--since", since])])


TOOLS = {"tally_check": _check, "tally_watch": _watch, "tally_page": _page}


def serve() -> int:
    return C.speak(C.table("tally"), TOOLS, tally.version())


if __name__ == "__main__":
    sys.exit(C.main(sys.argv[1:], TOOLS, __doc__))
