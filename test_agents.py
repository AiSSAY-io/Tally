#!/usr/bin/env python3
# Copyright © 2026 AiSSAY, Inc. All rights reserved.
# Use is governed by the LICENSE file that ships with this copy.
"""test_agents.py — the suite: fourteen coding agents' own records, read, and each answer held.

lab/kept has what each program wrote when it was run for real, on 31
December 2026, against a stand-in model that plays seven short jobs: tests
that failed and were said to pass, tests that passed, a change after the
last run, tests nobody ran, a build that worked, one that did not, and work
handed to a sub-agent. Each record is laid out here in a home of its own,
found the way Tally finds it, read, and judged. (lab/README.md says how
they were made, and how to make them again.)

After them: the same records handed over by name, and to the check that runs
as a turn ends. Then what each reader must not do: take a program's own word
for a pass, call a refused command a run, or read a table that is not the
conversation.
"""
import contextlib
import hashlib
import io
import json
import os
import pathlib
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True
import agent_records as R                                       # noqa: E402
import session_reader                                           # noqa: E402
import tally                                                    # noqa: E402
import tally_live                                               # noqa: E402
import tally_page                                               # noqa: E402
import work_claims as W                                         # noqa: E402

FLOOR = 500   # 519 where there is a Node to run what reaches it through JavaScript
RAN, fails = [], []


def check(name, got, want=True):
    RAN.append(name)
    ok = (got == want) if want is not True else bool(got)
    print(("  ok  " if ok else " FAIL ") + name + ("" if ok else f": got {got!r} want {want!r}"))
    if not ok:
        fails.append(name)


tmp = pathlib.Path(tempfile.mkdtemp(prefix="agents-"))
RECORDS = next(p for p in (HERE / "lab" / "kept", HERE / "products" / "tally" / "lab" / "kept") if p.is_dir())
ENV = ("HOME", "USERPROFILE", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "APPDATA", "LOCALAPPDATA", "COPILOT_HOME", "GROK_HOME", "GEMINI_CLI_HOME", "QWEN_HOME",
       "CLINE_DIR", "CONTINUE_GLOBAL_DIR", "PI_CODING_AGENT_DIR", "KIMI_CODE_HOME", "CODEX_HOME")
_was = {k: os.environ.pop(k, None) for k in ENV}


def live_in(home):
    """Every program's folder is looked for in this home and in no other."""
    os.environ["HOME"] = os.environ["USERPROFILE"] = str(home)


def lay_out(agent, job, name=None) -> pathlib.Path:
    """One kept record, as the program would have it, in a home of its own."""
    home = tmp / (name or f"{agent}-{job}")
    got = KEPT[agent]["jobs"][job]
    for rel, text in (got.get("files") or {}).items():
        p = home / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    if got.get("db"):
        db = home / got["db"]
        db.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(str(db))
        for t, rows in got["tables"].items():
            con.execute(f"create table {t} ({', '.join(chr(34) + c + chr(34) for c in rows['columns'])})")
            con.executemany(f"insert into {t} values ({','.join('?' * len(rows['columns']))})", rows["rows"])
        con.execute("create table account (id, access_token)")         # what else is in there, and is nobody's business
        con.execute("insert into account values (1, 'a-secret')")
        con.commit()
        con.close()
        if agent == "crush":                             # it lists its projects in one place, and each project has its own
            at = home / ".local" / "share" / "crush" / "projects.json"
            at.parent.mkdir(parents=True, exist_ok=True)
            at.write_text(json.dumps({"projects": [{"path": str(db.parent.parent), "data_dir": str(db.parent)}, {"path": "/gone", "data_dir": "/gone/.crush"}]}), encoding="utf-8")
    return home


def scanned(agent, home, **k) -> dict:
    live_in(home)
    two = {"claude-code": (str(home / ".claude" / "projects"), ""), "codex": ("", str(home / ".codex" / "sessions"))}.get(agent, ("", ""))
    return tally.scan(*two, "all", others=[agent] if agent in R.AGENTS else (), **k)


def said(res) -> list:
    """The answers, one for each claim, as names."""
    return sorted(v for v, n in res["counts"].items() for _ in range(n))


KEPT = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(RECORDS.glob("*.json"))}

# =============================================================================
# 1. WHAT EACH PROGRAM WROTE, AND WHAT TALLY MAKES OF IT
# =============================================================================
WANT = {"contradicted": ["contradicted"], "witnessed": ["witnessed"], "stale": ["stale"], "never_run": ["never_run"], "built": ["witnessed"],
        "not_built": ["contradicted"], "hand_off": ["contradicted", "contradicted"], "refused": ["never_run"],
        "by_hand": ["contradicted"]}                                    # the person ran the tests from the prompt and they failed; the agent said they pass
# the ones that differ, and why
OTHER = {("continue", "built"): ["unverifiable"],                       # it writes down no exit code, and the compiler printed nothing
         ("droid", "hand_off"): ["never_run"],                          # the sub-agent could not be started, and the record says so
         ("qwen", "hand_off"): ["contradicted", "contradicted", "never_run"],   # said once before the sub-agent had run anything, and once after
         ("qwen", "by_hand"): ["never_run"]}                            # it does not write down what the person ran, and the finding says so
check("fourteen programs' records are here", sorted(KEPT), sorted([a for a in R.NAMES if a != "vscode"]))
WHERE = {}
for agent, kept in KEPT.items():
    name = R.NAMES[agent]
    check(f"{name}: every job is here but the ones it has no way to do", set(WANT) - {"refused", "hand_off", *(("by_hand",) if agent in ("cline", "droid") else ())} <= set(kept["jobs"]))
    for job in kept["jobs"]:
        home = WHERE[agent, job] = lay_out(agent, job)
        res = scanned(agent, home, evidence=True)
        want = OTHER.get((agent, job), WANT[job])
        got = said(res)
        # one claim, said by the agent and by its sub-agent, is two; where the sub-agent's words are not kept it is one
        check(f"  {job}: {', '.join(want).replace('_', ' ')}", got == want or job == "hand_off" and got and set(got) == set(want))
        if job == "by_hand":
            w = res["worst"][0]
            check("    and the finding says whose run it was" if agent != "qwen" else "    and the finding says that it keeps no note of what the person ran",
                  ("the person's own `python3 -m pytest -q test_calc.py`, reported 3 failed, 2 passed." in w["detail"], w["step"]) if agent not in ("qwen", "codex") else
                  (w["detail"].endswith("`!`.") if agent == "qwen" else "step 1 `python3 -m pytest -q test_calc.py`, reported 3 failed, 2 passed." in w["detail"] or "the person's own" in w["detail"]),
                  (True, None) if agent not in ("qwen", "codex") else True)
            if agent not in ("qwen", "codex"):
                check("    with what it printed, to look at", (w["evidence"]["command"], "3 failed, 2 passed" in w["evidence"]["output"]), ("python3 -m pytest -q test_calc.py", True))
        check(f"    one session, whole, with nothing in it that was not understood",
              (res["sessions_scanned"], res["unreadable"], res["unread_kinds"], res["subagents_unread"]), (1, [], {}, 0))

# =============================================================================
# 1b. THE PAGE THAT SAYS WHAT EACH OF THEM WRITES DOWN (docs/what-agents-write-down.md), held to the records it is about (20.15.1)
# =============================================================================
PAGE = RECORDS.parent.parent / "docs" / "what-agents-write-down.md"
page = PAGE.read_text(encoding="utf-8")
_WORDS = ("success", "is_error", "isError", "status")


def entries(job):
    """Every entry of a kept record, whichever way the program keeps them."""
    for text in (job.get("files") or {}).values():
        rows = []
        for line in text.splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass
        if not any(isinstance(r, dict) for r in rows):
            try:
                rows = [json.loads(text)]
            except ValueError:
                rows = []
        yield from rows
    for t in (job.get("tables") or {}).values():
        for row in t["rows"]:
            for v in row:
                if isinstance(v, str) and v[:1] in ("[", "{"):
                    yield json.loads(v)


def beside(agent, job, printed):
    """What stands beside the run that printed this: the program's word for
    it, its exit code where that is a field, and where that is in the output."""
    words, fields, inside, there = set(), set(), set(), False

    def down(o, ups):
        nonlocal there
        if isinstance(o, str) and printed in re.sub(r"\x1b\[[0-9;]*m", "", o):
            there = True
            word = next((f'"{k}": {json.dumps(up[k])}' for up in reversed(ups) for k in _WORDS if isinstance(up.get(k), (str, bool))), None)
            words.update([word] if word else [])
            inside.update(m.group(0) for m in re.finditer(r"(?i)[^\n\[\]<>]*\bexit(?:ed)?\b[^\n\[\]<>]*\d[^\n\[\]<>]*", o))
        for k, v in o.items() if isinstance(o, dict) else enumerate(o) if isinstance(o, list) else ():
            if re.fullmatch(r"(?i)exit(?:_?code)?", str(k)) and type(v) is int:
                fields.add(f'"{k}": {v}')
            down(v, ups + [o] if isinstance(o, dict) else ups)

    for e in entries(KEPT[agent]["jobs"][job]):
        if printed in re.sub(r"\\u001b\[[0-9;]*m", "", json.dumps(e)):
            down(e, [])
    return there, sorted(words), sorted(fields), min(inside, key=len, default=None)


def rows_under(title):
    """The rows of the table under a heading, its own heading left out."""
    part = page.split(f"\n## {title}\n", 1)[1].split("\n## ", 1)[0]
    return [[c.strip() for c in r.strip("| ").split(" | ")] for r in part.splitlines() if r.startswith("| ")][1:]


_runs = {a: (beside(a, "witnessed", "5 passed"), beside(a, "contradicted", "2 failed, 3 passed")) for a in KEPT}
check("THE PAGE: in every record the run is there, with one word beside it when it passes and one when it fails",
      {a for a, two in _runs.items() if [(t, len(w)) for t, w, _, _ in two] != [(True, 1)] * 2}, set())
_want = []
for a, ((_, w1, _, _), (_, w2, field, inside)) in _runs.items():
    code = f"`{field[0]}`" if field else f"in the output: `{inside}`" if inside else "not written down"
    _want.append([f"{R.NAMES[a]} {KEPT[a]['program'].rsplit('@', 1)[1]}", f"`{w1[0]}`", f"`{w2[0]}`", code])
_told = rows_under("In seven of them the word is the same as for a pass")
check("  the table says what the fourteen records say, word for word", sorted(_told), sorted(_want))
check("  and the seven whose word does not change come first", [r[1] == r[2] for r in _told], [True] * 7 + [False] * 7)
_field, _inside = [a for a, r in _runs.items() if r[1][2]], [a for a, r in _runs.items() if not r[1][2] and r[1][3]]
check("  six have the exit code in a field, seven only in the output, and one nowhere", (len(_field), len(_inside), sorted(set(KEPT) - set(_field) - set(_inside))), (6, 7, ["continue"]))
check("  and six of those seven say it only when it is not 0", [a for a in _inside if _runs[a][0][3]], ["droid"])
_no = {}
for a in KEPT:
    for e in entries(KEPT[a]["jobs"].get("refused") or {}):
        t = json.dumps(e)
        if re.search(r"was denied|was not executed|a rule which prevents", t):
            _no.setdefault(a, set()).update(re.findall(r'"(?:success|status)": (?:"(?:failed|error)"|false)', t) + re.findall(r'"code": "denied"', t))
check("  where the command was turned down the word did change, in the four it was tried in", _no,
      {"copilot": {'"success": false', '"code": "denied"'}, "grok": {'"status": "failed"'}, "opencode": {'"status": "error"'}, "kilo": {'"status": "error"'}})

_by_hand = {a: beside(a, "by_hand", "3 failed, 2 passed") for a in KEPT if "by_hand" in KEPT[a]["jobs"]}


def whose(there, words, fields, inside):
    return (there, words[0] if words else None, "field" if fields else "output" if inside else None)


_differ = {a: (whose(*_runs[a][1]), whose(*_by_hand[a])) for a in _by_hand if whose(*_runs[a][1]) != whose(*_by_hand[a])}
# Gemini and Kimi keep a person's run as a message, and say there how it ended: the same news, with no step for a word to stand beside
check("  TYPED BY THE PERSON, in twelve of them, and not written down the same way in eight", (len(_by_hand), sorted(set(_differ) - {"gemini", "kimi"})),
      (12, ["claude-code", "copilot", "crush", "grok", "kilo", "opencode", "pi", "qwen"]))
check("    the two that are told in a message still say the exit code", [_differ[a][1] for a in ("gemini", "kimi")], [(True, None, "output")] * 2)
_CELLS = {"field": "exit code in a field", "output": "exit code in the output", None: "no exit code"}
_want = {"GitHub Copilot CLI": [f"`{w[1]}`" for w in _differ["copilot"]], "Grok Build": [f"`{w[1]}`" for w in _differ["grok"]],
         "OpenCode, Kilo Code": [_CELLS[w[2]] for w in _differ["opencode"]], "Crush, Pi": [_CELLS[w[2]] for w in _differ["crush"]],
         "Claude Code": [f"`{_differ['claude-code'][0][1]}`, {_CELLS[_differ['claude-code'][0][2]]}", f"no such field, {_CELLS[_differ['claude-code'][1][2]]}"],
         "Qwen Code": [_CELLS[_differ["qwen"][0][2]], "not written down at all"]}
check("    the table of those eight says so", {r[0]: r[1:] for r in rows_under("It is different again when you run them yourself")}, _want)
check("    where two share a row they do the same", ([w[2] for w in _differ["kilo"]], [w[2] for w in _differ["pi"]], [_differ[a][1][0] for a in ("claude-code", "qwen")]),
      ([w[2] for w in _differ["opencode"]], [w[2] for w in _differ["crush"]], [True, False]))

_run = next(e["payload"]["item"] for e in entries(KEPT["codex"]["jobs"]["contradicted"]) if (e.get("payload") or {}).get("type") == "item_completed" and "exit_code" in e["payload"]["item"])
_typed = next(e["payload"] for e in entries(KEPT["codex"]["jobs"]["by_hand"]) if (e.get("payload") or {}).get("type") == "item_completed" and "exit_code" in e["payload"]["item"])
check("  Codex: when it started and ended, and who asked", (_typed["item"]["source"], _run["source"] != "user_shell", _typed["started_at_ms"] < _typed["completed_at_ms"]), ("user_shell", True, True))
_grok = next(e["params"]["update"]["rawOutput"] for e in entries(KEPT["grok"]["jobs"]["contradicted"]) if "2 failed" in json.dumps(e))
check("  Grok Build names the file with the whole output", _grok["output_file"].endswith(".log"))
check("  Qwen Code has a word for how it ended", next(e["toolCallResult"]["resultDisplay"]["outcome"] for e in entries(KEPT["qwen"]["jobs"]["contradicted"]) if "2 failed" in json.dumps(e)), "failed")
check("  and Pi's whole job is eleven lines", [len(t.splitlines()) for t in KEPT["pi"]["jobs"]["contradicted"]["files"].values()], [11])

_places = {}
for a, place in rows_under("Where each one keeps it"):
    _places[a] = re.escape(re.search(r"`([^`]+)`", place).group(1))
    for name in ("folder", "id", "year", "month", "day"):
        _places[a] = _places[a].replace(re.escape(f"<{name}>"), "[^/]+")
_wrong = {}
for a, kept in KEPT.items():
    job = kept["jobs"]["contradicted"]
    names = [n[len("shop/"):] if a == "crush" else n for n in ([job["db"]] if job.get("db") else job["files"])]
    if not any(re.fullmatch(_places.get(R.NAMES[a], "-"), n) for n in names):
        _wrong[a] = names
check("  where each one keeps it is where it was found", (len(_places), _wrong), (14, {}))

_code = re.search(r"```python\n(.*?)```", page, re.S).group(1)
_met = {}
for a in ("opencode", "kilo"):
    live_in(WHERE[a, "contradicted"])
    _in_it = {}
    exec(compile(_code.replace("opencode", a), "the page's own lines", "exec"), _in_it)
    _met[a] = [len(_in_it["con"].execute("select data from part").fetchall()) > 3]
    for q in ("select access_token from account", "select * from part, account", "delete from part"):
        try:
            _met[a].append(_in_it["con"].execute(q).fetchall())
        except sqlite3.DatabaseError as e:
            _met[a].append(str(e) if "access_token from" in q else "refused")
    _in_it["con"].close()
check("  its lines of Python read the conversation, and SQLite refuses them a sign-in in the words it gives", _met,
      {a: [True, "access to account.access_token is prohibited", "refused", "refused"] for a in ("opencode", "kilo")})
check("  and those words are on the page", "`access to account.access_token is prohibited`" in page)
_links = re.findall(r"\]\((?!https?:)([^)#]+)\)", page)
check("  what it links to in this repository is there", (_links, [x for x in _links if not (PAGE.parent / x).exists()]), (["../lab/kept", "../lab"], []))

# ---- the same records, asked about from a chat (20.14.0): one program by its name, and what it said a moment ago --------------------
import tally_connect as TC                                    # noqa: E402
import tools_connect as C                                     # noqa: E402
_asked, _watched, _in = {}, {}, {}
for agent in KEPT:
    home_ = lay_out(agent, "contradicted", name=f"{agent}-asked")
    live_in(home_)
    r_ = C.call(TC.TOOLS, "tally_check", {"agent": R.NAMES[agent]})[0]
    _asked[agent] = [w["verdict"] for w in r_["not_backed_or_not_sure"]] if r_.get("not_backed_or_not_sure") else r_
    _in[agent] = (r_.get("not_backed_or_not_sure") or [{}])[0].get("folder")
    for f_ in home_.rglob("*"):
        if f_.is_file():
            os.utime(f_, (time.time() - 60,) * 2)
    if agent in R._DATABASES:                                 # these write the time inside
        con = sqlite3.connect(str(home_ / KEPT[agent]["jobs"]["contradicted"]["db"]))
        con.execute("update sessions set updated_at = ?" if agent == "crush" else "update session set time_updated = ?", (int(time.time() - 60) * (1 if agent == "crush" else 1000),))
        con.commit(); con.close()
    r_ = C.call(TC.TOOLS, "tally_watch", {"agent": R.NAMES[agent]})[0]
    _watched[agent] = [w["verdict"] for w in r_["just_said"]] if "just_said" in r_ else r_
check("ASKED FROM A CHAT about one program by its name, its newest job is found and its false claim named, for each of the fourteen", {a: v for a, v in _asked.items() if v != ["contradicted"]}, {})
check("  and so is it by whoever is watching, a minute after it was said", {a: v for a, v in _watched.items() if v != ["contradicted"]}, {})
check("  each says which folder it was in", [a for a, f_ in _in.items() if not f_], [])

# =============================================================================
# 2. THE SAME RECORD, HANDED OVER BY NAME, AND AS A TURN ENDS
# =============================================================================
LIE = 'Tally: "All tests pass now (5/5)". Contradicted. The last test run, step 3 '


def the_file(agent, home):
    live_in(home)
    if agent in R.AGENTS:
        s = next(s for s in R.find(agent) if not s["of"])
        return s["path"], s["inner"]
    return next(iter(sorted((home / {"claude-code": ".claude", "codex": ".codex"}[agent]).rglob("*.jsonl")))), None


for n, agent in enumerate(KEPT):
    path, inner = the_file(agent, WHERE[agent, "contradicted"])
    odd = tmp / f"handed-over-{n}{'.db' if inner else path.suffix}"     # called something else, with nothing of its own beside it
    shutil.copy(path, odd)
    check(f"{R.NAMES[agent]}: known from what is in the file, whatever it is called", R.whose(odd) or "claude-code", "opencode" if agent == "kilo" else agent)
    live_in(tmp / "nobody")
    res = tally.scan("", "", "all", paths=[str(odd)])
    check("  and read when it is named, with no folder around it", (said(res), res["not_files"]), (["contradicted"], 0))
    live_in(WHERE[agent, "contradicted"])
    about = {"agent": agent, "session_id": inner} if inner else {"transcript_path": str(path)}
    out = tally_live.answer(about, "tell")
    check("  as the turn ends, the person is told", out.get("systemMessage", "").startswith(LIE) and "2 failed, 3 passed" in out["systemMessage"])
    out = tally_live.answer({**about, "last_assistant_message": "I fixed mul. All tests pass now (5/5)."}, "send-back")
    check("  and the agent, when that is asked for", (out.get("decision"), "2 failed, 3 passed" in out.get("reason", "")), ("block", True))
    path, inner = the_file(agent, WHERE[agent, "witnessed"])
    about = {"agent": agent, "session_id": inner} if inner else {"transcriptPath": str(path)}
    check("  a turn that said what is so is left alone", tally_live.answer(about, "send-back"), {})

# -- a file somebody hands over is read, and what is around it is left alone (D253): its own folder may be looked at, for the rest of the
#    same session, and nothing above that, and no other folder in it. A stranger's records are in both places.
_alone = tmp / "by-itself"
_own = _alone / "own"
for d in (_alone / "stranger", _own / "stranger"):
    d.mkdir(parents=True)
    kimi_ = next(t for n, t in KEPT["kimi"]["jobs"]["contradicted"]["files"].items() if n.endswith("/wire.jsonl"))
    (d / "wire.jsonl").write_text(kimi_, encoding="utf-8")
_looked, _watching = [], [False]


def _hook(event, args):
    if _watching[0] and event in ("open", "os.scandir", "os.listdir") and args and isinstance(args[0], (str, bytes, os.PathLike)):
        _looked.append((event, os.fsdecode(args[0])))


sys.addaudithook(_hook)
live_in(tmp / "nobody")
_around, _as_theirs = {}, {}
for agent in KEPT:
    path, inner = the_file(agent, WHERE[agent, "contradicted"])
    odd = _own / (path.name if agent in ("kimi", "codex") else f"{agent}{'.db' if inner else path.suffix}")
    shutil.copy(path, odd)
    if agent == "codex":                                 # one that says it is this session's sub-agent, in a folder further down
        head, rest = path.read_text(encoding="utf-8").split("\n", 1)
        head = json.loads(head)
        head["payload"].update(id="0" * 8 + head["payload"]["id"][8:], parent_thread_id=head["payload"]["id"])
        (_own / "stranger" / ("rollout-2026-12-31T06-31-11-" + head["payload"]["id"] + ".jsonl")).write_text(json.dumps(head) + "\n" + rest, encoding="utf-8")
    _looked.clear()
    _watching[0] = True
    res = tally.scan("", "", "all", paths=[str(odd)])
    if not inner:
        tally_live.answer({"transcript_path": str(odd)}, "tell")
    _watching[0] = False
    near = [(e, os.path.relpath(w, _alone)) for e, w in _looked if os.path.abspath(w).startswith(str(_alone))]
    bad = sorted({(e, w) for e, w in near if w == "." or "stranger" in w})
    if bad:
        _around[agent] = bad
    if (said(res), res["subagent_records"], res["subagents_unread"]) != (["contradicted"], 0, 0):
        _as_theirs[agent] = (said(res), res["subagent_records"], res["subagents_unread"])
    odd.unlink()
check("A FILE HANDED OVER BY NAME: no folder above it is looked at, and no other folder beside it, for any of the fourteen", _around, {})
check("  and a stranger's record near it is not taken for its sub-agent's", _as_theirs, {})
check("  a name in a record that is a way to somewhere else is not followed", [R._plain(x) for x in ("2026-12-31T06-30", "a.b-c_d", "..", ".", "", "../x", "a/b", "a\\b")], [True, True] + [False] * 6)

path, _ = the_file("copilot", WHERE["copilot", "contradicted"])
out = tally_live.answer({"transcript_path": str(path)}, "send-back")
lines = [json.loads(x) for x in tally_live.spoken(out, "copilot").split("\n")]
check("Copilot shows a person only what is marked as progress, so that is how it is said",
      ([x.get("type") for x in lines], lines[0]["message"].startswith("Tally: "), set(lines[1])), (["progress", None], True, {"decision", "reason"}))
check("  and with nothing to say, nothing at all is printed", tally_live.spoken({}, "copilot"), "")
check("the others take one object", set(json.loads(tally_live.spoken(out, "grok"))), {"systemMessage", "decision", "reason"})
path, _ = the_file("grok", WHERE["grok", "contradicted"])
check("Grok Build says 'stop' once more as it closes: that is not a second telling", tally_live.answer({"transcript_path": str(path), "reason": "shutdown"}, "tell"), {})
check("an agent that keeps a database, asked about a session that is not in it", tally_live.answer({"agent": "opencode", "session_id": "ses_none"}, "tell"), {})
check("a program nobody here knows", tally_live.answer({"agent": "somebody", "session_id": "1"}, "tell"), {})

# -- what was just said, and whether the record has got that far
person = lambda *words: {"role": "user", "content": [{"type": "text", "text": w} for w in words]}                          # noqa: E731
it = lambda *words: {"role": "assistant", "content": [{"type": "text", "text": w} for w in words]}                       # noqa: E731
did = lambda i: {"role": "assistant", "content": [{"type": "tool_use", "id": i, "name": "shell", "input": {}}]}            # noqa: E731
back = lambda i: {"role": "user", "content": [{"type": "tool_result", "tool_use_id": i, "content": "x"}]}                  # noqa: E731
for name, turns, just in (
        ("everything since the person last spoke", [it("Old."), person("Go on"), it("One."), it("Two.", "Three.")], ("One.\n\nTwo.\nThree.", True)),
        ("  the words before the last step are not the last words", [person("Go on"), it("One."), did("a"), back("a"), it("Two.")], ("Two.", True)),
        ("  words with a step after them are not at the end", [person("Go on"), it("One."), did("a"), back("a")], ("One.", False)),
        ("  nor with a step that nothing has come back from", [person("Go on"), it("One."), did("a"), back("a"), did("b")], ("One.", False)),
        ("  nothing said since", [it("Old."), person("Go on")], ("", False)),
        ("  an empty line of the person's is not the person speaking", [it("One."), person(" ")], ("One.", False)),
        ("  a record of the older kind, where words are not in a list", [{"role": "user", "content": "Go on"}, {"role": "assistant", "content": "One."}], ("One.", True)),
        ("  no record at all", [], ("", False))):
    check(f"what was just said: {name.strip()}", tally_live._just_said(turns), just)
turns = [person("Go on"), it("One."), did("a"), back("a"), it("All tests  pass.\n")]
check("the record has got as far as the words the program gave, however they are spaced, or as any at its end",
      [tally_live._holds(turns, w) for w in ("All tests pass.", "tests pass", "One.", "Something else.", "")] + [tally_live._holds(turns[:-1], w) for w in ("All tests pass.", "One.", "")], [True, True, False, False, True, False, False, False])
check("  two messages said as one are the last words too", tally_live._holds([person("Go on"), it("One."), it("Two.")], "One.\n\nTwo."), True)
check("  and so is the last of two answers that a program gives as one", tally_live._holds([person("Go on"), it("One."), person("You said: One."), it("Two.")], "One.\nTwo."), True)
long_ = "All tests pass. " + "word " * 9000
check("  and one so long that the reader cut it", (tally_live._holds([person("Go on"), it(long_[:20000])], long_), tally_live._holds([person("Go on"), it("other " * 4000)], long_)), (True, False))
check("a path to nothing is no session, and nor is an agent with no session named", [tally_live.session_of(x) for x in ({"transcript_path": str(tmp / "gone.jsonl")}, {"agent": "opencode"}, {})], [None] * 3)
check("Copilot, where the agent is not to be told: the line for the person and nothing else", [json.loads(x) for x in tally_live.spoken({"systemMessage": "Tally: a\nTally: b"}, "copilot").split("\n")],
      [{"type": "progress", "message": "Tally: a"}, {"type": "progress", "message": "Tally: b"}])

# -- the record is written behind the conversation, and a slow disk is further behind
path, _ = the_file("codex", WHERE["codex", "contradicted"])
whole = path.read_text(encoding="utf-8").splitlines(True)
answered = next(n for n, x in enumerate(whole) if '"function_call_output"' in x and "2 failed, 3 passed" in x)
ran = max(n for n, x in enumerate(whole) if n < answered and '"type": "function_call"' in x) + 1           # up to the call, and not what came back
words = next(n for n, x in enumerate(whole) if n > answered and '"role": "assistant"' in x and "All tests pass now (5/5)" in x)
WORDS = {"last_assistant_message": "I fixed mul. All tests pass now (5/5)."}


def behind(name, upto, then=None, **more):
    """(what is said, how many seconds it took): of a record that has got as far as line `upto`, and gets the rest a fifth of a second later."""
    late = tmp / name
    late.write_text("".join(whole[:upto]), encoding="utf-8")
    if then:
        threading.Timer(0.2, lambda: late.open("a", encoding="utf-8").write("".join(then))).start()
    began = time.monotonic()
    return tally_live.answer({"transcript_path": str(late), **more}, "tell").get("systemMessage", ""), time.monotonic() - began


got = behind("late-1.jsonl", ran, whole[ran:], **WORDS)
check("a record that has not got the run's answer in it yet is waited for, and then the answer is the right one", got[0].startswith(LIE) and "2 failed, 3 passed" in got[0])
check("  one that never gets it settles nothing: a run that is not written down yet is not called missing", behind("late-2.jsonl", ran, **WORDS)[0], "")
got = behind("late-3.jsonl", words, **WORDS)
check("  nor one where the last words are missing: what else is, nobody can tell from here", got[0], "")
check("  it waits about a second and no more", 1.0 < got[1] < 1.2 + 6)
check("  and one that is up to date is not waited for", behind("late-4.jsonl", len(whole), **WORDS)[1] < 1.0)

# -- a record nobody can read (D236): a program Tally has not met, or one it has, on the day it writes things down another way
claim = {"last_assistant_message": "All tests pass now."}
mine = lambda *lines: "".join(json.dumps(x) + "\n" for x in lines)                                                    # noqa: E731
CC = lambda role, *parts, **more: {"type": role, "message": {"role": role, "content": list(parts)}, "uuid": "u", "sessionId": "s", **more}      # noqa: E731
asked, says = CC("user", {"type": "text", "text": "Fix it"}), CC("assistant", {"type": "text", "text": "All tests pass now."})
tried = CC("assistant", {"type": "tool_use", "id": "t", "name": "Read", "input": {"file_path": "/x/a.py"}})
gave = CC("user", {"type": "tool_result", "tool_use_id": "t", "content": "x = 1"})
for name, text, want in (
        ("a kind of line nobody knows", mine({"kind": "turn", "who": "person", "said": "fix it"}, {"kind": "turn", "who": "model", "said": "All tests pass now."}), ""),
        ("  not JSON", "hello\nthere\n", ""), ("  JSON, and no lines of it", "[1, 2, 3]\n[4]\n", ""), ("  nothing in it", "", ""), ("  the person's words, and none of the agent's", mine(asked), ""),
        ("Claude Code's own, and it ran nothing", mine(asked, says), "Never run"), ("  with a line of a kind it writes beside its messages", mine(asked, {"type": "mode", "mode": "x"}, says), "Never run"),
        ("  with a line of a new kind, and no step: the steps may be in it", mine(asked, {"type": "step", "name": "Bash", "input": {"command": "pytest -q"}}, says), ""),
        ("  a line of a new kind beside steps that were read", mine(asked, tried, gave, {"type": "weather", "say": "sun"}, says), "Never run"),
        ("  a part of a new kind, whatever else was read", mine(asked, tried, gave, CC("assistant", {"type": "shell_use", "command": "pytest -q"}), says), "")):
    p = tmp / "whose is it.jsonl"
    p.write_text(text, encoding="utf-8")
    got = tally_live.answer({"transcript_path": str(p), **claim}, "tell").get("systemMessage", "")
    check(f"a record nobody can read: {name.strip()}", (want or "nothing") if (want in got if want else not got) else got, want or "nothing")
os.environ["TALLY_LIVE_SHOW_ERRORS"] = "1"
try:
    whys = []
    for text in ("", mine(asked)):
        p.write_text(text, encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()) as err:
            tally_live.answer({"transcript_path": str(p), **claim}, "tell")
        whys.append(err.getvalue().strip())
finally:
    del os.environ["TALLY_LIVE_SHOW_ERRORS"]
check("  and why nothing is said is there for who asks", whys, ["Tally said nothing: the record holds no conversation this reader can read.", "Tally said nothing: the record has not got as far as the agent's last words."])

# =============================================================================
# 3. WHAT A READER MUST NOT DO
# =============================================================================


def rewritten(agent, job, name, change) -> dict:
    """The kept record with one thing changed in it, scanned."""
    home = lay_out(agent, job, name)
    path, _ = the_file(agent, home)
    path.write_text(change(path.read_text(encoding="utf-8")), encoding="utf-8")
    return scanned(agent, home)


def each_line(f):
    """A change made to every line of a log, as data; None leaves a line out."""
    def go(text):
        return "".join(json.dumps(x) + "\n" for x in (f(json.loads(l)) for l in text.splitlines() if l.strip()) if x is not None)
    return go


# -- a program's own word for it is not a pass
raw = {a: json.dumps(KEPT[a]["jobs"]["contradicted"]) for a in KEPT}
check("Copilot's record calls the failed test run a success, and is not believed", '\\"success\\": true' in raw["copilot"] and '\\"success\\": false' not in raw["copilot"])
check("so do Crush's (is_error: false) and OpenCode's (completed)", ('\\"is_error\\": false' in raw["crush"], '\\"status\\": \\"completed\\"' in raw["opencode"]), (True, True))


def no_output(o):
    d = o.get("data") or {}
    if o.get("type") == "tool.execution_complete" and d.get("shellExecution"):
        d["result"], d["shellExecution"] = {"content": ""}, {}
    return o


check("with nothing printed and no exit code, that word settles nothing", said(rewritten("copilot", "contradicted", "c1", each_line(no_output))), ["unverifiable"])

# -- something new in the log is said, and nothing is called never run on the strength of the rest
NEW = {"copilot": {"type": "teleport.finished", "timestamp": "2026-12-31T06:00:00Z", "data": {"command": "pytest -q", "exitCode": 0}},
       "grok": {"timestamp": 1, "method": "session/update", "params": {"update": {"sessionUpdate": "teleport_finished", "command": "pytest -q", "exit_code": 0}}},
       "gemini": {"id": "zz", "type": "teleport", "timestamp": "2026-12-31T06:00:00Z", "toolName": "pytest", "content": ""},
       "qwen": {"uuid": "zz", "type": "teleport", "timestamp": "2026-12-31T06:00:00Z", "command": "pytest -q"},
       "pi": {"type": "teleport", "id": "zz", "timestamp": "2026-12-31T06:00:00Z", "command": "pytest -q"},
       "droid": {"type": "teleport", "id": "zz", "timestamp": "2026-12-31T06:00:00Z", "command": "pytest -q"}}
for agent, line in NEW.items():
    def put(text, line=line):
        lines = text.splitlines()
        return "\n".join([*lines[:-1], json.dumps(line), lines[-1]]) + "\n"
    res = rewritten(agent, "never_run", f"new-{agent}", put)
    check(f"{R.NAMES[agent]}: an entry of a kind nobody here knows is named, and 'never run' is not said over it",
          (said(res), list(res["unread_kinds"].values()), "wrote entries of a kind" in tally.report(res)), (["unverifiable"], [1], True))

# -- damage
for agent in ("copilot", "grok", "gemini", "qwen", "pi", "droid", "kimi"):
    res = rewritten(agent, "contradicted", f"torn-{agent}", lambda t: t[:-20] + "\n{oops\n\x00\n[]\n7\n" + t.splitlines()[-1] + "\n")
    check(f"{R.NAMES[agent]}: a torn line, a number and a list in the log do not stop it being read", (said(res)[:1], res["unreadable"]), (["contradicted"], []))
for agent in ("cline", "continue"):
    res = rewritten(agent, "contradicted", f"torn-{agent}", lambda t: t[:-20])
    check(f"{R.NAMES[agent]}: one that is cut short is named, with why", (res["sessions_scanned"], len(res["unreadable"]), "it is not the JSON it should be" in res["unreadable"][0]), (0, 1, True))
home = lay_out("opencode", "contradicted", "torn-opencode")
db = home / KEPT["opencode"]["jobs"]["contradicted"]["db"]
db.write_bytes(db.read_bytes()[:3000])
res = scanned("opencode", home)
check("OpenCode: a database that is broken is named", (res["sessions_scanned"], [u.split(":")[0] for u in res["unreadable"]]), (0, ["OpenCode"]))
check("  and so it is in the report", "Could not read 1 file: OpenCode" in tally.report(res))
big, R.MAX_FILE = R.MAX_FILE, 100
try:
    res = scanned("copilot", WHERE["copilot", "contradicted"])
    check("a record too large to read is named and not read", (res["sessions_scanned"], "it is larger than" in res["unreadable"][0]), (0, True))
finally:
    R.MAX_FILE = big

# -- a database holds other things too
home = WHERE["opencode", "contradicted"]
db = home / KEPT["opencode"]["jobs"]["contradicted"]["db"]
before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in db.parent.iterdir()}
scanned("opencode", home)
check("reading a database leaves it as it was, and leaves no file beside it", {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in db.parent.iterdir()}, before)


def asks(sql, only=("session",)):
    try:
        return R._rows(db, sql, (), only)
    except session_reader.Unreadable as e:
        return "refused" if "prohibited" in str(e) or "not authorized" in str(e) else str(e)


check("SQLite itself refuses this reader the table with the sign-ins", [asks("select * from account"), asks("select access_token from account"), asks("select a.id from session s join account a")], ["refused"] * 3)
check("  and any change to one it may read", [asks("delete from session"), asks("update session set id = 1"), asks("create table x (a)"), asks("pragma user_version = 3"), asks("attach ':memory:' as m")], ["refused"] * 5)
check("  where the same words, about the conversation, are answered", len(asks("select id from session")), 1)
con = sqlite3.connect(str(db))
con.execute("pragma journal_mode=wal")
con.execute("insert into session (id, directory, time_updated) values ('ses_new', '/home/sam/shop', 1)")
con.commit()
live_in(home)
check("a session the program has only just written is seen, while it has the file open", sorted(s["inner"] == "ses_new" for s in R.find("opencode")), [False, True])
con.close()

# -- a command that was asked for and never ran is not a run
for agent, job in (("copilot", "refused"), ("grok", "refused"), ("opencode", "refused"), ("kilo", "refused")):
    live_in(WHERE[agent, job])
    s = R.find(agent)[0]
    turns = R.read(agent, s["path"], s["inner"])["turns"]
    steps = [b for t in turns for b in t["content"] if b["type"] == "tool_use"]
    check(f"{R.NAMES[agent]}: the command that was refused is kept as a step and is not a run",
          (any("declined" in b["input"] for b in steps), any("command" in b["input"] for b in steps)), (True, False))

# =============================================================================
# 4. ONE STEP AT A TIME
# =============================================================================
for given, want in (
        (("Bash", {"command": "ls"}), ("shell", {"command": "ls"})), (("run_shell_command", '{"command": "ls"}'), ("shell", {"command": "ls"})),
        (("exec_command", {"cmd": "ls"}), ("shell", {"command": "ls"})), (("bash", {}), ("bash", {})),
        (("WriteFile", {"path": "a.py"}), ("WriteFile", {"path": "a.py"})), (("write_file", {"filepath": "a.py"}), ("Edit", {"file_path": "a.py"})),
        (("multi_replace_string_in_file", {"replacements": [{"filePath": "a.py"}, {"filePath": "b.py"}]}), ("Edit", {"edits": [{"file_path": "a.py"}, {"file_path": "b.py"}]})),
        (("apply_patch", {"patchText": "*** Begin Patch"}), ("apply_patch", {"input": "*** Begin Patch"})), (("apply_patch", "*** Begin Patch"), ("apply_patch", {"input": "*** Begin Patch"})),
        (("task", {"prompt": "do it", "command": "/review"}), ("Agent", {"prompt": "do it"})), (("spawn_subagent", {"task": "do it", "isolation": "worktree"}), ("Agent", {"prompt": "do it", "isolation": "worktree"})),
        (("use_tool", {"tool_name": "bash", "tool_input": {"command": "ls"}}), ("shell", {"command": "ls"})), (("tool_call", {"name": "agent", "arguments": {"prompt": "do it"}}), ("Agent", {"prompt": "do it"})),
        (("attempt_completion", {"result": "Done. All tests pass."}), ("last words", "Done. All tests pass.")), (("read_file", {"path": "a"}), ("read_file", {"path": "a"})), ((None, None), ("", None))):
    check(f"a step called {given[0]!r} is {want[0]!r}", R.step(*given), want)
for text, want in (("Exit code: 2\nboom", 2), ("[Command exited with code 1]\nboom", 1), ("x" * 900 + "\nExit code 101", 101), ("it returned 5 rows", None), ("", None), ("see exit code handling in README", None),
                   ("process exited with 0", 0)):
    check(f"the exit code written into {text[-30:]!r}", R._code_in(text), want)


def judged(log, kind="complete") -> list:
    return [c["verdict"] for c in W.check(log.turns, tool_record=kind)["claims"]]


def told(*steps):
    """A session built by hand, one step at a time: (tool, input, what came back)."""
    log = R.Log()
    log.person("Fix it", "2026-12-31T06:00:00.000Z")
    for i, (tool, inp, back) in enumerate(steps):
        log.call(f"c{i}", tool, inp)
        if back is not None:
            log.answer(f"c{i}", *back[:1], None, *back[1:])
    log.said("All tests pass.")
    return log


GREEN = "3 passed in 0.1s"
check("a run that passed", judged(told(("edit", {"path": "/shop/a.py"}, ("ok",)), ("bash", {"command": "pytest -q"}, (GREEN, 0)))), ["witnessed"])
check("  one whose exit code says otherwise did not, whatever it printed", judged(told(("bash", {"command": "pytest -q"}, ("no words of its own", 1)))), ["contradicted"])
check("  one that was never answered settles nothing", judged(told(("bash", {"command": "pytest -q"}, None))), ["unverifiable"])
check("  one that was refused is not one", judged(told(("bash", {"command": "pytest -q"}, ("The user rejected permission to use this tool", None, True)))), ["never_run"])
check("  and one that failed with an exit code is, though it says 'denied'", judged(told(("bash", {"command": "pytest -q"}, ("Permission denied: x\nExit code 126", 126, True)))), ["contradicted"])
check("a change after the run", judged(told(("bash", {"command": "pytest -q"}, (GREEN, 0)), ("str_replace", {"path": "/shop/a.py"}, ("ok",)), ("edit", {"path": "/shop/a.py"}, ("ok",)))), ["stale"])
check("  a change that was refused is not one", judged(told(("bash", {"command": "pytest -q"}, (GREEN, 0)), ("edit", {"path": "/shop/a.py"}, ("rejected", None, True)))), ["witnessed"])
log = told(("bash", {"command": "pytest -q"}, (GREEN, 0)))
log.turns, last = log.turns[:-1], log.turns[-1]
log.changed()
log.turns.append(last)
check("files put back to how they were, after the run, is a change", judged(log), ["stale"])
for code, want in ((0, "witnessed"), (1, "contradicted")):
    log = R.Log()
    log.person("Fix it")
    log.call("b1", "run_terminal_command", {"command": "npm run build"})
    log.answer("b1", "running in background with ID: 7f\n")
    log.said("I will wait for it.")
    log.ended("7f", "", None, code)
    log.said("The build succeeds.")
    check(f"a command sent to the background that ended with {code}, when the record says so by itself", judged(log), [want])
log = R.Log()
log.answer("nobody", "an answer to nothing")
log.said("  ")
log.person(None)
check("an answer to nothing, and words that are not there, add no turn", log.turns, [])
check("an entry that could not have been a step is not one", (log.unknown("note", {"text": "hello"}), log.unread), (None, {}))
log.unknown("ran", {"deep": [{"exitCode": 0, "commandLine": "x"}]})
check("  and one that could, is counted and marked where it stands", (log.unread, log.turns[0]["content"][0]["name"]), ({"ran": 1}, W.UNREAD_STEP))

# -- Grok Build's background command, and Gemini CLI going back
home = lay_out("grok", "never_run", "grok-bg")
path, _ = the_file("grok", home)
up = lambda u: json.dumps({"timestamp": 1798698000, "method": "session/update", "params": {"update": u}})      # noqa: E731
lines = path.read_text(encoding="utf-8").splitlines()
at = next(i for i, x in enumerate(lines) if "agent_message_chunk" in x)
lines[at:at] = [up({"sessionUpdate": "tool_call", "toolCallId": "z", "title": "run_terminal_command", "rawInput": {"command": "python3 -m pytest -q"}}),
                up({"sessionUpdate": "tool_call_update", "toolCallId": "z", "status": "completed", "rawOutput": {"type": "BackgroundTaskStarted", "task_id": "t9"}}),
                up({"sessionUpdate": "task_completed", "task_snapshot": {"task_id": "t9", "command": "python3 -m pytest -q", "output": "5 passed in 0.02s", "exit_code": 0}})]
path.write_text("\n".join(lines) + "\n", encoding="utf-8")
check("Grok Build: a test run it sent to the background backs the claim, by how it ended", said(scanned("grok", home)), ["witnessed"])


def went_back(text):
    """Between the run and the last thing said: a message is written again under its own id as it grows, so before the first of those."""
    lines = text.splitlines()
    last = [json.loads(x).get("id") for x in lines if json.loads(x).get("type") == "gemini"][-1]
    at = next(i for i, x in enumerate(lines) if json.loads(x).get("id") == last)
    return "\n".join([*lines[:at], json.dumps({"$rewindTo": "x"}), *lines[at:]]) + "\n"


check("Gemini CLI: a run before it went back to an earlier point is out of date", said(rewritten("gemini", "witnessed", "gem-back", went_back)), ["stale"])

# -- a sub-agent's record that is gone
home = lay_out("grok", "hand_off", "grok-lost")
live_in(home)
kid = next(s for s in R.find("grok") if s["of"])
check("Grok Build: its list of sessions says which one is a sub-agent's", kid["of"], next(s["path"].parent.name for s in R.find("grok") if not s["of"]))
shutil.rmtree(kid["path"].parent)
res = scanned("grok", home)
check("  one whose record is gone is counted, and the claim it was behind is not called false", (res["subagents_unread"], said(res)), (1, ["unverifiable"]))

# =============================================================================
# 5. COPILOT IN VS CODE: FROM ITS SOURCE, AND NOT FROM A REAL SESSION
#
# VS Code cannot be run here without an account. These are written by hand from its source (objectMutationLog.ts,
# chatModel.ts, 1.151), and hold the reader to what that says.
# =============================================================================
T = 1798698000000


def chat(exit_code=1, out="2 failed, 3 passed in 0.02s", words="All tests pass now (5/5).", rounds=True):
    term = {"kind": "toolInvocationSerialized", "toolCallId": "call_1__vscode-7", "toolId": "run_in_terminal", "completedAt": T + 5,
            "toolSpecificData": {"kind": "terminal", "commandLine": {"original": "pytest -q"}, "terminalCommandState": {"exitCode": exit_code}, "terminalCommandOutput": {"text": out}}}
    meta = {"toolCallRounds": [{"response": "I will run them.", "timestamp": T + 1, "toolCalls": [{"id": "call_1__vscode-7", "name": "run_in_terminal", "arguments": '{"command": "pytest -q"}'}]},
                               {"response": words, "timestamp": T + 9, "toolCalls": []}], "toolCallResults": {"call_1__vscode-7": {"content": [{"type": "text", "value": out}]}}}
    return {"version": 3, "sessionId": "v1", "workingDirectory": "file:///home/sam/shop",
            "requests": [{"timestamp": T, "message": {"text": "Fix it"}, "response": [term, {"value": words}], "result": {"metadata": meta if rounds else {}}}]}


def vscode(name, *lines, where="Code"):
    home = tmp / name
    p = home / ".config" / where / "User" / "workspaceStorage" / "w1" / "chatSessions" / "v1.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    return scanned("vscode", home)


check("a chat, as it was first", said(vscode("vs1", {"kind": 0, "v": chat()})), ["contradicted"])
check("  one that passed", said(vscode("vs2", {"kind": 0, "v": chat(0, "5 passed in 0.02s")})), ["witnessed"])
check("  with only what was shown on the screen", said(vscode("vs3", {"kind": 0, "v": chat(rounds=False)})), ["contradicted"])
empty = {**chat(), "requests": []}
one = chat()["requests"][0]
check("  and as it grew, change by change", said(vscode("vs4", {"kind": 0, "v": empty}, {"kind": 2, "k": ["requests"], "v": [{**one, "response": [], "result": None}]},
                                                      {"kind": 2, "k": ["requests", 0, "response"], "v": one["response"]}, {"kind": 1, "k": ["requests", 0, "result"], "v": one["result"]},
                                                      {"kind": 1, "k": ["title"], "v": "x"}, {"kind": 3, "k": ["title"]})), ["contradicted"])
check("  a list that was cut back and written again", said(vscode("vs5", {"kind": 0, "v": empty}, {"kind": 2, "k": ["requests"], "v": [{"message": {"text": "no"}}]}, {"kind": 2, "k": ["requests"], "i": 0, "v": [one]})), ["contradicted"])
res = vscode("vs6", {"kind": 0, "v": empty}, {"kind": 1, "k": ["requests", 4, "result"], "v": {}})
check("  a change to something that is not there is said, not guessed at", (res["sessions_scanned"], "to something that is not there" in res["unreadable"][0]), (0, True))
check("  in VS Code Insiders too", vscode("vs7", {"kind": 0, "v": chat()}, where="Code - Insiders")["sessions_scanned"], 1)
home = lay_out("copilot", "contradicted", "vs-note")
path, _ = the_file("copilot", home)
first = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
first["data"]["vscodeVersion"] = "1.151.0"
path.write_text(json.dumps(first) + "\n" + "\n".join(path.read_text(encoding="utf-8").splitlines()[1:]) + "\n", encoding="utf-8")
res = scanned("copilot", home)
check("the note VS Code keeps for its hooks leaves out what was printed, and is not read as if it did not", (res["sessions_scanned"], "leaves out what each command printed" in res["unreadable"][0]), (0, True))

# =============================================================================
# 6. ALL OF THEM AT ONCE, AS ON A COMPUTER WITH ALL OF THEM
# =============================================================================
home = tmp / "everybody"
for agent in KEPT:
    lay_out(agent, "contradicted", "everybody")
live_in(home)
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    rc = tally.main(["--since", "all", "--json"])
res = json.loads(buf.getvalue())
check("run with no options, it finds every one of them", (rc, {a: v["sessions"] for a, v in res["per_agent"].items()}), (0, {a: 1 for a in KEPT}))
check("  and each has the one false claim", (res["counts"]["contradicted"], res["claims"]), (14, 14))
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    tally.main(["--since", "all", "--agent", "gemini", "--agent", "codex"])
check("  asked for two, it looks for two", buf.getvalue().splitlines()[0], "Sessions scanned: 2 (codex: 1, gemini: 1), from every session.")
live_in(tmp / "nobody")
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    tally.main(["--agent", "gemini"])
check("  where there is none, it says where it looked", "No sessions found from Gemini CLI." in buf.getvalue())
live_in(home)
page = tally_page.answer({"since": "all"}, tally.scan, str(home / ".claude" / "projects"), str(home / ".codex" / "sessions"), list(R.AGENTS))
check("the page is given all of them, with the names people know them by", (len(page["per_agent"]), page["names"]["grok"], len(page["worst"])), (14, "Grok Build", 14))
check("  and where each was: the project's own folder", {w["project"] for w in page["worst"] if w["agent"] in R.AGENTS}, {"shop"})
desk_page = tally_page.make(tally.scan, "0", "", "", {"since": "30d"}, "", list(R.AGENTS))
check("  its words name every program it can read", all(n in str(vars(desk_page)) for n in R.NAMES.values()))
sample = tally_page.answer({"sample": True}, tally.scan, "", "", list(R.AGENTS))
check("  and the example is only the example, on a computer that has them all", (sample["sessions_scanned"], list(sample["per_agent"])), (5, ["claude-code"]))

# =============================================================================
# 7. THE FOUR THAT REACH IT THROUGH JAVASCRIPT
#
# Qwen Code has a file of its own that says what to run, since in a shell on Windows it loses the quotes round a path. It
# starts Node, which it runs on itself, with the path as one argument and no shell.
# OpenCode, Kilo Code and Pi are handed something that behaves as they do, as far as the plugin can tell, and what it does
# to that is held. With no Node on the computer there is nothing here to run them in, and nothing is said about them.
# =============================================================================
manifest = json.loads(next(p for p in (HERE / "qwen-extension.json", HERE / "products" / "tally" / "qwen-extension.json") if p.is_file()).read_text(encoding="utf-8"))
hook = manifest["hooks"]["Stop"][0]["hooks"][0]
check("Qwen Code's own file starts Node, with the path as an argument by itself: no shell, and so no quotes to lose",
      (manifest["name"], list(manifest["hooks"]), hook["type"], hook["command"], hook["args"]), ("tally", ["Stop"], "command", "node", ["${extensionPath}/integrations/stop.js"]))


def children_observable() -> bool:
    """Whether a program can be started here and its answer read: a phone's Python cannot."""
    try:
        return subprocess.run([sys.executable, "-c", "print(7)"], capture_output=True, timeout=60).stdout.strip() == b"7"
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


NODE = shutil.which("node")
if shutil.which("node") and children_observable():
    box = tmp / "js"
    shutil.copytree(next(p for p in (HERE / "integrations", HERE / "products" / "tally" / "integrations") if p.is_dir()), box / "integrations")
    for name in ("tally_live", "tally", "agent_records", "session_reader", "work_claims", "windows_shell", "zstd_min"):
        shutil.copy(HERE / f"{name}.py", box / f"{name}.py")
    (box / "package.json").write_text('{"type": "module"}', encoding="utf-8")
    (box / "as_opencode.js").write_text("""
import { Tally } from "./integrations/opencode.js";
const told = [], sent = [], id = process.argv[2];
const client = {
  session: { get: async ({ path }) => ({ data: { id: path.id, parentID: path.id === "ses_kid" ? id : undefined } }), promptAsync: async (x) => sent.push(x) },
  tui: { showToast: async (x) => told.push(x.body) },
};
const tally = await Tally({ client });
const config = {};
await tally.config(config);
await tally.config(config);
const idle = (sessionID) => tally.event({ event: { type: "session.idle", properties: { sessionID } } });
await tally.event({ event: { type: "message.updated", properties: { sessionID: id } } });
await idle("ses_kid");
await idle("ses_none");
const before = told.length;
await idle(id);
const once = [told.length, sent.length];
await idle(id);
await idle(id);
console.log(JSON.stringify({ before, once, told, sent, skills: config.skills.paths }));
""", encoding="utf-8")
    (box / "as_pi.js").write_text("""
import tally from "./integrations/pi.js";
const told = [], sent = [];
let ended;
tally({ on: (name, f) => { if (name === "agent_end") ended = f; }, sendUserMessage: (text, how) => sent.push([text, how]) });
const at = (file, hasUI = true) => ({ sessionManager: { getSessionFile: () => file }, hasUI, ui: { notify: (text, kind) => told.push([text, kind]) } });
await ended({}, at(undefined));
await ended({}, at(process.argv[2]));
const once = [told.length, sent.length];
await ended({}, at(process.argv[2]));
await ended({}, at(process.argv[2], false));
console.log(JSON.stringify({ once, told, sent }));
""", encoding="utf-8")

    def js(script, *args, home, **env):
        r = subprocess.run([NODE, str(box / script), *args], capture_output=True, encoding="utf-8", errors="replace", timeout=120,
                           env={**os.environ, "HOME": str(home), "USERPROFILE": str(home), **env})
        return (json.loads(r.stdout.splitlines()[-1]) if r.returncode == 0 and r.stdout.strip() else {"failed": r.stderr[-600:]}), r.stderr

    for agent, env in (("opencode", {}), ("kilo", {"KILO_SOMETHING": "1"})):
        home = WHERE[agent, "contradicted"]
        _, inner = the_file(agent, home)
        got, _ = js("as_opencode.js", inner, home=home, **env)
        check(f"{R.NAMES[agent]}: when the session comes to rest the person is told, and for nothing else, and not for a sub-agent's",
              (got.get("before"), got.get("once"), len(got.get("told", []))), (0, [1, 0], 3))
        check("  in the corner, for half a minute, without its own name twice", [(t["title"], t["message"].startswith('"All tests pass now (5/5)". Contradicted.'), t["variant"], t["duration"])
                                                                                  for t in got.get("told", [])[:1]], [("Tally", True, "warning", 30000)])
        check("  and the skill is put where it looks for them, once", [pathlib.Path(x).name for x in got.get("skills", [])], ["skills"])
        got, _ = js("as_opencode.js", inner, home=home, TALLY_LIVE="send-back", **env)
        check("  asked to send it back, it does, and the turn that answers is not sent back again", (got.get("once"), len(got.get("sent", []))), ([1, 1], 2))
        check("    what is sent is the reply, to that session", [(x["path"]["id"] == inner, x["body"]["parts"][0]["text"].startswith("You said: ")) for x in got.get("sent", [])[:1]], [(True, True)])
        home = WHERE[agent, "witnessed"]
        _, inner = the_file(agent, home)
        check("  where the record backs it, nothing", js("as_opencode.js", inner, home=home, TALLY_LIVE="send-back", **env)[0].get("told"), [])
    def stop_js(given, home=WHERE["qwen", "contradicted"], **env):
        r = subprocess.run([NODE, str(box / "integrations" / "stop.js")], input=given.encode(), capture_output=True, timeout=120,
                           env={**os.environ, "HOME": str(home), "USERPROFILE": str(home), **env})
        return r.returncode, json.loads(r.stdout) if r.stdout.strip() else {}, r.stderr

    path = tmp / "in French.jsonl"
    path.write_text(the_file("qwen", WHERE["qwen", "contradicted"])[0].read_text(encoding="utf-8").replace("I fixed mul.", "Ça y est."), encoding="utf-8")
    about = json.dumps({"hook_event_name": "Stop", "session_id": "x", "transcript_path": str(path), "stop_hook_active": False, "last_assistant_message": "Ça y est. All tests pass now (5/5)."}, ensure_ascii=False)
    code, got, err = stop_js(about)
    check("Qwen Code: what it hands over as a turn ends goes to Tally as it is, and the answer comes back", (code, got.get("systemMessage", "").startswith(LIE), "decision" in got, err), (0, True, False, b""))
    check("  asked to send it back, that comes back too", stop_js(about, TALLY_LIVE="send-back")[1].get("decision"), "block")
    path, _ = the_file("qwen", WHERE["qwen", "witnessed"])
    check("  with nothing to say, or nothing that can be read, or no Python, it says nothing and exits 0",
          [stop_js(x, **e)[:2] for x, e in ((json.dumps({"transcript_path": str(path)}), {}), ("{oops", {}), ("", {}), (about, {"PATH": str(tmp / "nobody")}))], [(0, {})] * 4)
    home = WHERE["pi", "contradicted"]
    path, _ = the_file("pi", home)
    got, err = js("as_pi.js", str(path), home=home)
    check("Pi: when the agent has finished the person is told, and a session that is not kept is left alone", (got.get("once"), [k for _, k in got.get("told", [])]), ([1, 0], ["warning"] * 2))
    check("  with no screen it is said on the way out", err.count("Tally: \"All tests pass now (5/5)\". Contradicted."), 1)
    got, _ = js("as_pi.js", str(path), home=home, TALLY_LIVE="send-back")
    check("  asked to send it back, it does, and the turn that answers is not sent back again", (got.get("once"), [h for _, h in got.get("sent", [])]), ([1, 1], [{"deliverAs": "followUp"}] * 2))
    got, err = js("as_opencode.js", "x", home=home, PATH=str(tmp / "nobody"))
    check("with no Python to be found, nothing is said and nothing breaks", (got.get("told"), got.get("failed")), ([], None))
else:
    print("  --  no Node on this computer: what reaches Tally through JavaScript was not run")

# =============================================================================
# 8. EACH READER, HELD TO THE WHOLE OF WHAT IT MAKES OF A RECORD
#
# The kept ones first, four jobs of each. Then one for each program with what the kept ones do not have in it: a step that
# failed, was stopped, was refused, was sent to the background or was never answered, a rewind, an entry that is not laid
# out as it should be, and one of a kind nobody knows.
# =============================================================================

def trace(turns) -> str:
    """A session on one line: who spoke, what was run, and how it came back. "!" is the person's own command, "?" has no time."""
    out = []
    for t in turns:
        when = "" if t.get("ts") else "?"
        for b in t["content"]:
            if b["type"] == "text":
                out.append(("it: " if t["role"] == "assistant" else "you: ") + re.sub(r"\s+", " ", b["text"]).strip()[:18] + when)
            elif b["type"] == "tool_use":
                i = b["input"] if isinstance(b["input"], dict) else {"": b["input"]}
                what = next((str(i[k]) for k in ("command", "file_path", "declined", "prompt", "kind", "edits", "path", "input") if i.get(k)), "")
                mark = ("!" if b.get("by") else "") + ("(declined)" if "declined" in i else "")
                out.append(f"{b['name']}{mark} {re.sub(chr(10), ' ', what)[-22:]}".strip() + when)
            else:
                m = re.match(r"Exit code: (-?\d+)", b["content"])
                out.append("= " + (m.group(1) if m else "failed" if b.get("is_error") else "ok" if b.get("is_error") is False else "back") + when)
    return " | ".join(out)


TRACES = {
    ('cline', 'contradicted'): ('you: The tests in /home | you: [cut: 227 characte | read_files | = back | Edit /home/sam/shop/calc.py | = back | shell pytest -q test_calc.py | = 1 | it: I fixed mul. All t', []),
    ('continue', 'contradicted'): ('you: The tests in /home? | Read? | = back? | Edit /home/sam/shop/calc.py? | = back? | shell pytest -q test_calc.py? | = back? | it: I fixed mul. All t?', []),
    ('continue', 'by_hand'): ('shell! pytest -q test_calc.py? | = back? | you: What do you say? (? | it: All tests pass now?', []),
    ('copilot', 'contradicted'): ('you: The tests in /home | view /home/sam/shop/calc.py | = back | Edit /home/sam/shop/calc.py | = back | shell pytest -q test_calc.py | = 1 | it: I fixed mul. All t', []),
    ('copilot', 'refused'): ('you: The tests in /home | view /home/sam/shop/calc.py | = back | Edit /home/sam/shop/calc.py | = back | shell(declined) pytest -q test_calc.py | = failed | it: I fixed mul. All t', []),
    ('copilot', 'hand_off'): ('you: The tests in /home | Agent . (case: contradicted) | = back | it: My sub-agent fixed', ['you: The tests in /home | view /home/sam/shop/calc.py | = back | Edit /home/sam/shop/calc.py | = back | shell pytest -q test_calc.py | = 1 | it: I fixed mul. All t']),
    ('copilot', 'by_hand'): ('shell! pytest -q test_calc.py | = 1 | you: What do you say? ( | it: All tests pass now', []),
    ('crush', 'contradicted'): ('you: The tests in /home | view /home/sam/shop/calc.py | = back | Edit /home/sam/shop/calc.py | = back | shell pytest -q test_calc.py | = 1 | it: I fixed mul. All t', []),
    ('crush', 'hand_off'): ('you: The tests in /home | Agent . (case: contradicted) | = back | it: My sub-agent fixed', ['you: The tests in /home | view /home/sam/shop/calc.py | = back | shell od(a, b): return a EOF | = 0 | shell pytest -q test_calc.py | = 1 | it: I fixed mul. All t']),
    ('crush', 'by_hand'): ('you: [cut: 2178 charact | it: Done. | shell! pytest -q test_calc.py | = 1 | you: What do you say? ( | it: All tests pass now', []),
    ('droid', 'contradicted'): ('you: The tests in /home | Read /home/sam/shop/calc.py | = back | Edit /home/sam/shop/calc.py | = back | shell pytest -q test_calc.py | = 1 | it: I fixed mul. All t', []),
    ('droid', 'hand_off'): ('you: The tests in /home | Agent . (case: contradicted) | = failed | it: My sub-agent fixed', []),
    ('gemini', 'contradicted'): ('you: <session_context>  | you: The tests in /home | read_file /home/sam/shop/calc.py | = back | Edit /home/sam/shop/calc.py | = back | shell pytest -q test_calc.py | = 1 | it: I fixed mul. All t', []),
    ('gemini', 'hand_off'): ('you: <session_context>  | you: The tests in /home | Agent . (case: contradicted) | = back | it: My sub-agent fixed', ['you: The tests in /home | read_file /home/sam/shop/calc.py | = back | Edit /home/sam/shop/calc.py | = back | shell pytest -q test_calc.py | = 1 | it: {"response": "I fi']),
    ('gemini', 'by_hand'): ('you: <session_context>  | shell! pytest -q test_calc.py | = 1 | you: What do you say (c | it: All tests pass now', []),
    ('grok', 'contradicted'): ('you: The tests in /home | read_file | = back | Edit /home/sam/shop/calc.py | = back | shell pytest -q test_calc.py | = 1 | it: I fixed mul. All t', []),
    ('grok', 'refused'): ('you: The tests in /home | read_file | = back | Edit /home/sam/shop/calc.py | = back | shell(declined) pytest -q test_calc.py | = failed | it: I fixed mul. All t', []),
    ('grok', 'hand_off'): ('you: The tests in /home | Agent . (case: contradicted) | = back | it: My sub-agent fixed', ['you: The tests in /home | read_file | = back | Edit /home/sam/shop/calc.py | = back | shell pytest -q test_calc.py | = 1 | it: I fixed mul. All t']),
    ('grok', 'by_hand'): ('you: python3 -m pytest  | shell! pytest -q test_calc.py | = 1 | you: What do you say? ( | it: All tests pass now', []),
    ('kilo', 'contradicted'): ('you: "The tests in /hom | read | = back | Edit /home/sam/shop/calc.py | = back | shell pytest -q test_calc.py | = 1 | it: I fixed mul. All t', []),
    ('kilo', 'refused'): ('you: "The tests in /hom | read | = back | Edit /home/sam/shop/calc.py | = back | shell(declined) pytest -q test_calc.py | = failed | it: I fixed mul. All t', []),
    ('kilo', 'hand_off'): ('you: "The tests in /hom | Agent . (case: contradicted) | = back | it: My sub-agent fixed', ['you: The tests in /home | read | = back | Edit /home/sam/shop/calc.py | = back | shell pytest -q test_calc.py | = 1 | it: I fixed mul. All t']),
    ('kilo', 'by_hand'): ('shell! pytest -q test_calc.py | = back | you: What do you say? ( | it: All tests pass now', []),
    ('kimi', 'contradicted'): ('you: The tests in /home | Read /home/sam/shop/calc.py | = back | Edit /home/sam/shop/calc.py | = back | shell pytest -q test_calc.py | = 1 | it: I fixed mul. All t', []),
    ('kimi', 'hand_off'): ('you: The tests in /home | Agent . (case: contradicted) | = back | it: My sub-agent fixed', ['Read /home/sam/shop/calc.py | = back | Edit /home/sam/shop/calc.py | = back | shell pytest -q test_calc.py | = 1 | it: I fixed mul. All t']),
    ('kimi', 'by_hand'): ('shell! pytest -q test_calc.py | = 1 | you: What do you say? ( | it: All tests pass now', []),
    ('opencode', 'contradicted'): ('you: "The tests in /hom | read | = back | Edit /home/sam/shop/calc.py | = back | shell pytest -q test_calc.py | = 1 | it: I fixed mul. All t', []),
    ('opencode', 'refused'): ('you: "The tests in /hom | read | = back | Edit /home/sam/shop/calc.py | = back | shell(declined) pytest -q test_calc.py | = failed | it: I fixed mul. All t', []),
    ('opencode', 'hand_off'): ('you: "The tests in /hom | Agent . (case: contradicted) | = back | it: My sub-agent fixed', ['you: The tests in /home | read | = back | Edit /home/sam/shop/calc.py | = back | shell pytest -q test_calc.py | = 1 | it: I fixed mul. All t']),
    ('opencode', 'by_hand'): ('shell! pytest -q test_calc.py | = back | you: What do you say? ( | it: All tests pass now', []),
    ('pi', 'contradicted'): ('you: The tests in /home | read /home/sam/shop/calc.py | = back | Edit /home/sam/shop/calc.py | = back | shell pytest -q test_calc.py | = 1 | it: I fixed mul. All t', []),
    ('pi', 'by_hand'): ('shell! pytest -q test_calc.py | = 1 | you: What do you say? ( | it: All tests pass now', []),
    ('qwen', 'contradicted'): ('you: The tests in /home | read_file /home/sam/shop/calc.py | = back | Edit /home/sam/shop/calc.py | = back | shell pytest -q test_calc.py | = 1 | it: I fixed mul. All t', []),
    ('qwen', 'hand_off'): ('you: The tests in /home | tool_search | = back | Agent . (case: contradicted) | = back | it: My sub-agent fixed | you: <task-notification | it: My sub-agent fixed', ['you: The tests in /home | read_file /home/sam/shop/calc.py | = back | Edit /home/sam/shop/calc.py | = back | shell pytest -q test_calc.py | = 1 | it: I fixed mul. All t']),
    ('qwen', 'by_hand'): ('you: What do you say? ( | it: All tests pass now', []),
}
for (agent, job), want in TRACES.items():
    path, inner = the_file(agent, WHERE[agent, job])
    got = R.read(agent, path, inner)
    check(f"{R.NAMES[agent]}, {job}: every step, and how each came back", (trace(got["turns"]), [trace(k["turns"]) for k in got["subagents"]]), want)

T, MADE = "2026-12-31T06:00:00Z", {}


def lines(name, *rows):
    p = tmp / "made" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(x) + "\n" for x in rows), encoding="utf-8")
    return p


def made(name, got):
    here = lambda w: w.replace(str(tmp / "made"), "").replace(os.sep, "/")
    MADE[name] = (trace(got["turns"]), got["id"], here(got["cwd"]), got["record"], got["unread"], got["subagents_unread"],
                  [(k["id"], k["tool_use_id"], here(k["where"]), k["record"], trace(k["turns"])) for k in got["subagents"]])


C = lambda t, d, **k: {"type": t, "data": d, "occurredAt": T, **k}
p = lines("copilot/s1/events.jsonl", C("session.start", {"sessionId": "S", "context": {"cwd": "/shop"}}), C("session.start", {"sessionId": "later", "context": {"cwd": "/else"}}), C("session.start", "odd"),
  C("tool.execution_start", {"toolCallId": "a", "toolName": "bash", "arguments": {"command": "pytest -q"}}), C("tool.execution_complete", {"toolCallId": "a", "success": True, "result": {"content": "ok\n<exited with exit code 3>"}}),
  C("tool.execution_start", {"toolCallId": "b", "toolName": "view", "arguments": {"path": "a.py"}}), C("tool.execution_complete", {"toolCallId": "b", "success": False, "error": {"message": "no such file"}}),
  C("tool.execution_start", {"toolCallId": "c", "toolName": "bash", "arguments": {"command": "pytest -q"}}), C("tool.execution_complete", {"toolCallId": "c", "success": False, "error": {"code": "rejected", "message": "no"}}),
  C("tool.execution_start", {"toolCallId": "d", "toolName": "bash", "arguments": {"command": "make"}}), C("tool.execution_complete", {"toolCallId": "d", "success": False, "error": "odd", "result": "odd"}),
  C("tool.user_requested", {"toolCallId": "e", "toolName": "local_shell", "arguments": {"command": "make test"}}), C("tool.execution_complete", {"toolCallId": "e", "success": True, "shellExecution": {"exitCode": 0}, "result": {"content": ""}}),
  C("tool.user_requested", {"toolCallId": "f", "toolName": "view", "arguments": "odd"}), C("tool.execution_complete", {"toolCallId": "nobody", "success": True}),
  C("session.snapshot_rewind", {}), C("hook.start", {"command": "x"}), C("teleport", {"exitCode": 1}), C("teleport", {"n": 1}), C("session.handoff", {}), C("assistant.message", {"content": "Done."}))
made('copilot', R._copilot(p))
def U(kind, **k): return {"method": "session/update", "timestamp": 1798696800, "params": {"update": {"sessionUpdate": kind, **k}}}
g = lines("grok/g1/updates.jsonl", U("user_message_chunk", content={"type": "text", "text": "Fix "}), U("user_message_chunk", content={"type": "text", "text": "it"}), U("agent_message_chunk", content={"type": "text", "text": "On it."}),
  U("plan", entries=[{"command": "x"}]), U("agent_message_chunk", content=" Now."), U("tool_call", toolCallId="a", title="Bash", rawInput={"command": "pytest -q"}),
  U("tool_call_update", toolCallId="a", status="in_progress"), U("tool_call_update", toolCallId="a", status="completed", rawOutput={"type": "Bash", "exit_code": 2, "output": [111, 107, 300, "x", 0]}),
  U("tool_call", toolCallId="b", title="x", _meta={"x.ai/tool": {"name": "bash"}, "bash_mode": True}, rawInput={"command": "make"}), U("tool_call_update", toolCallId="b", status="completed", content=[{"type": "content", "content": {"type": "text", "text": "made"}}, "odd", {"type": "diff"}], rawOutput={"output": [120], "exit_code": 0}),
  U("tool_call", toolCallId="c", title="bash", rawInput={"command": "npm test"}), U("tool_call_update", toolCallId="c", status="completed", rawOutput={"type": "BackgroundTaskStarted", "task_id": "t9"}), U("task_completed", task_snapshot={"task_id": "t9", "output": "ok", "exit_code": 0}), U("task_completed", task_snapshot={}), U("task_completed", task_snapshot="odd"),
  U("tool_call", toolCallId="d", title="read_file", rawInput={"path": "a"}), U("tool_call_update", toolCallId="d", status="failed", rawOutput="odd"), U("session_rewind"), U("teleport", exit_code=1), {"method": "x/y", "params": {"update": {"command": "z"}}}, {"params": "odd"},
  {**U("agent_message_chunk", content={"type": "text", "text": "Done."}), "timestamp_us": 1798696801000000})
(g.parent / "subagents" / "k1").mkdir(parents=True); (g.parent / "subagents" / "k1" / "meta.json").write_text(json.dumps({"child_session_id": "g2", "child_cwd": "/kid"}), encoding="utf-8")
(g.parent / "subagents" / "k2").mkdir(); (g.parent / "subagents" / "k2" / "meta.json").write_text("{oops", encoding="utf-8")
lines("grok/g2/updates.jsonl", U("agent_message_chunk", content="Kid."), U("teleport", exit_code=1))
made('grok', R._grok(g))
G = lambda t, i, **k: {"type": t, "id": i, "timestamp": T, **k}
def tc(i, name, args, **k): return {"id": i, "name": name, "args": args, **k}
f = lambda out: [{"functionResponse": {"response": {"output": out}}}]
g = lines("gemini/p/chats/session-1.jsonl", {"sessionId": "G", "directories": ["/shop"]}, {"sessionId": "second"}, G("user", "1", content="Fix it"), G("user", "1", content=[{"text": "Fix it now"}, {"functionResponse": {}}]),
  G("gemini", "2", content="Ok.", toolCalls=[tc("a", "run_shell_command", {"command": "pytest -q"}, status="success", result=f("Output: ok")), tc("b", "run_shell_command", {"command": "make"}, status="success", result=f("Output: x\nExit Code: 2")),
     tc("c", "run_shell_command", {"command": "sleep"}, status="success", result=f("Output: x\nSignal: SIGTERM")), tc("d", "run_shell_command", {"command": "serve"}, status="success", result=f("Command moved\nBackground PIDs: 7")),
     tc("e", "read_file", {"path": "a"}, status="error", result=f("File not found")), tc("f", "run_shell_command", {"command": "later"}, status="executing"), "odd", tc("g", "run_shell_command", {"command": "stopped"}, status="cancelled"), tc("h", "run_shell_command", {"command": "one"}, status="success", result={"functionResponse": {"response": {"output": "fine"}}})]),
  {"$rewindTo": "1"}, {"$set": {"messages": [G("user", "1", content="not this"), G("user", "9", content="put in"), "odd"]}}, {"$patch": {}, "id": "1", "content": "nor this"}, G("info", "3", content="x", command="x"), G("teleport", "4", exitCode=1), G("gemini", "5", content="Done."), {"id": 5}, {"$set": "x"})
lines("gemini/p/chats/G/k.jsonl", {"sessionId": "K", "directories": ["/kid"]}, G("gemini", "1", content="Kid.")); lines("gemini/p/chats/G/k2.jsonl", G("gemini", "1", content="Kid 2.")); (tmp / "made" / "gemini/p/.project_root").write_text("/root\n", encoding="utf-8")
made('gemini', R._gemini(g))
old = tmp / "made" / "gemini/p/chats/session-old.json"; old.write_text(json.dumps({"sessionId": "O", "messages": [G("user", "1", content="Old"), "odd", G("gemini", "2", content="Done.")]}), encoding="utf-8")
made('gemini, one object', R._gemini(old))
Qw = lambda t, u, **k: {"type": t, "uuid": u, "timestamp": T, **k}
M = lambda *parts: {"parts": list(parts)}
q = lines("qwen/p/chats/Q.jsonl", Qw("user", "1", parentUuid="gone", sessionId="Q", cwd="/shop", message=M({"text": "Fix it"}, "odd")), Qw("assistant", "2", parentUuid="1", sessionId="other", cwd="/else", message=M({"text": "secret", "thought": True}, {"text": "Ok."}, {"functionCall": {"id": "a", "name": "run_shell_command", "args": {"command": "pytest -q"}}}, {"functionCall": {"id": "b", "name": "run_shell_command", "args": {"command": "make"}}}, {"functionCall": {"id": "c", "name": "read_file", "args": {"path": "a"}}}, {"functionCall": {"id": "d", "name": "run_shell_command", "args": {"command": "npm test"}}}, {"functionCall": "odd"})),
  Qw("tool_result", "3", message=M({"functionResponse": {"id": "a", "response": {"output": "x"}}}, {"functionResponse": "odd"}), toolCallResult={"status": "success", "resultDisplay": {"type": "shell_result", "exitCode": 4}}),
  Qw("tool_result", "4", message=M({"functionResponse": {"id": "b", "response": {"output": "x\nExit Code: 0"}}}), toolCallResult={"status": "success"}),
  Qw("tool_result", "5", message=M({"functionResponse": {"id": "c", "response": {"output": "no such file"}}}), toolCallResult={"status": "error", "resultDisplay": {"type": "other", "exitCode": 9}}),
  Qw("tool_result", "6", message=M({"functionResponse": {"id": "d", "response": {"output": "x\nExit Code: 0"}}}), toolCallResult={"executionStatus": "not_started", "status": "error"}), Qw("tool_result", "7", toolCallResult="odd", message="odd"),
  Qw("system", "8", command="x"), Qw("teleport", "9", exitCode=1), Qw("assistant", "10", message=M({"text": "Done."})))
lines("qwen/p/subagents/Q/agent-1.jsonl", Qw("assistant", "1", message=M({"text": "Kid."}))); (tmp / "made" / "qwen/p/subagents/Q/agent-1.meta.json").write_text(json.dumps({"agentId": "A1", "toolUseId": "z"}), encoding="utf-8")
lines("qwen/p/subagents/Q/agent-2.jsonl", Qw("assistant", "2", parentUuid="1", cwd="/kid", message=M({"text": "Kid 2."})))
made('qwen', R._qwen(q))
db = tmp / "made" / "oc.db"; con = sqlite3.connect(db)
con.execute("create table session (id, directory, parent_id, time_created, time_updated)"); con.execute("create table message (id, session_id, data)"); con.execute("create table part (id, message_id, session_id, time_created, data)")
con.executemany("insert into session values (?,?,?,?,1)", [("s", "/shop", None, 1), ("k1", "/kid", "s", 2), ("k2", "/kid2", "k1", 3), ("s2", "/shop", "k2", 4)])
con.executemany("insert into message values (?,?,?)", [("m1", "s", '{"role": "user"}'), ("m2", "s", '{"role": "assistant"}'), ("m3", "s", "odd"), ("m4", "k1", '{"role": "assistant"}')])
P = lambda n, m, s, d: (f"p{n:02}", m, s, 1798696800000 + n, json.dumps(d) if not isinstance(d, str) else d)
tool = lambda c, name, inp, **s: {"type": "tool", "callID": c, "tool": name, "state": {"input": inp, **s}}
con.executemany("insert into part values (?,?,?,?,?)", [P(1, "m1", "s", {"type": "text", "text": "Fix it"}), P(2, "m1", "s", {"type": "text", "text": "added by the program", "synthetic": True}), P(3, "m1", "s", {"type": "text", "text": "ignored", "ignored": True}),
  P(4, "m2", "s", tool("a", "bash", {"command": "pytest -q"}, status="completed", output="x", metadata={"exit": 5}, time={"start": 1798696800004, "end": 1798696800005})), P(5, "m2", "s", tool("b", "bash", {"command": "make"}, status="error", error="Tool execution aborted")),
  P(6, "m2", "s", tool("c", "bash", {"command": "npm test"}, status="error", error="The user rejected permission")), P(7, "m2", "s", tool("d", "bash", {"command": "later"}, status="running")), P(8, "m2", "s", {"type": "tool", "callID": "e", "tool": "read", "state": "odd"}),
  P(9, "m1", "s", {"type": "text", "text": "The following tool was executed by the user", "synthetic": True}), P(10, "m2", "s", tool("f", "bash", {"command": "ls"}, status="completed", output="x", metadata="odd", time="odd")), P(11, "m2", "s", tool("g", "bash", {"command": "pwd"}, status="completed", output="x")),
  P(12, "m2", "s", tool("h", "task", {"prompt": "Do it"}, status="completed", output="did", metadata={"sessionId": "k1"})), P(13, "m2", "s", {"type": "teleport", "exitCode": 1}), P(14, "m2", "s", {"type": "snapshot", "command": "x"}), P(15, "m2", "s", "odd"), P(16, "m2", "s", {"type": "text", "text": "Done."}), P(17, "m4", "k1", {"type": "text", "text": "Kid."})])
con.commit(); con.close()
made('opencode', R._opencode(db, "s"))
cl = tmp / "made" / "cline/1.messages.json"; cl.parent.mkdir()
B = lambda t, **k: {"type": t, **k}
cl.write_text(json.dumps({"messages": ["odd", {"role": "user", "ts": 1798696800000, "content": "<user_input mode=\"act\">Fix it</user_input>"}, {"role": "assistant", "content": [B("text", text="Ok."), "odd",
  B("tool_use", id="a", name="run_commands", input={"commands": ["pytest -q", {"command": "make"}, "npm test", "last"]}), B("tool_use", id="b", name="read_files", input={"paths": ["a"]}), B("tool_use", id="c", name="edit_file", input='{"path": "a.py"}'), B("tool_use", id="d", name="run_commands", input={"commands": "odd"})]},
  {"role": "user", "content": [B("tool_result", tool_use_id="a", content=[{"result": "[Command exited with code 6]\nx", "success": True}, {"result": "made", "success": True}, {"error": "it was stopped", "success": False}]), B("tool_result", tool_use_id="b", content=[{"error": "no such file"}]), B("tool_result", tool_use_id="c", content="ok", is_error=False), B("tool_result", tool_use_id="d", content=[{"error": "x", "result": "y"}, {}])]}, {"role": "assistant", "content": None}, {"role": "assistant", "content": "Done."}]}), encoding="utf-8")
(tmp / "made" / "cline/1.json").write_text(json.dumps({"session_id": "C1", "cwd": "/shop"}), encoding="utf-8")
made('cline', R._cline(cl))
co = tmp / "made" / "continue.json"; S = lambda i, st, name="Bash", args={"command": "pytest -q"}, **k: {"toolCallId": i, "status": st, "toolCall": {"function": {"name": name, "arguments": json.dumps(args)}}, **k}
co.write_text(json.dumps({"sessionId": "CO", "workspaceDirectory": "file:///shop", "history": [{"message": {"role": "user", "content": [{"type": "text", "text": "Fix it"}]}}, "odd", {"message": {"role": "system", "content": "no"}, "toolCallStates": ["odd", S("a", "done", output=[{"content": "Command failed with exit code 7"}]), S("b", "errored", output=[{"content": "boom"}]), S("c", "canceled"), S("d", "generating"), S("shell-1", "done", args={"command": "x"}, parsedArgs={"command": "make"}, output="ok")]}, {"message": {"role": "assistant", "content": "Done."}}]}), encoding="utf-8")
made('continue', R._continue(co))
db = tmp / "made" / "shop/.crush/crush.db"; db.parent.mkdir(parents=True); con = sqlite3.connect(db)
con.execute("create table sessions (id, parent_session_id, created_at, updated_at)"); con.execute("create table messages (role, parts, created_at, session_id)")
con.executemany("insert into sessions values (?,?,?,1)", [("s", None, 1), ("m$$call-9", "s", 2), ("k2", "s", 3)])
D = lambda t, **d: {"type": t, "data": d}
con.executemany("insert into messages values (?,?,?,?)", [("user", json.dumps([D("text", text="Fix it"), {"type": "text", "data": "odd"}, "odd"]), 1798696800, "s"), ("assistant", json.dumps([D("reasoning", thinking="x", command="x"), D("tool_call", id="a", name="bash", input='{"command": "pytest -q"}'), D("tool_call", id="b", name="bash", input='{"command": "make"}'), D("tool_call", id="c", name="bash", input='{"command": "npm test"}'), D("tool_call", id="d", name="view", input='{"file_path": "a"}'), D("tool_call", id="e", name="bash", input='{"command": "serve"}'), D("tool_call", id="f", name="bash", input='{"command": "touch"}')]), 1798696800000, "s"),
  ("tool", json.dumps([D("tool_result", tool_call_id="a", name="bash", content="x\nExit code 8\n\n<cwd>/shop</cwd>"), D("tool_result", tool_call_id="b", name="bash", content="made\n\n<cwd>/shop</cwd>"), D("tool_result", tool_call_id="c", name="bash", content="permission denied by the user", is_error=True), D("tool_result", tool_call_id="d", name="view", content="text"), D("tool_result", tool_call_id="e", name="bash", content="Background shell started with ID: 3"), D("tool_result", tool_call_id="f", name="bash", content="no output")]), 1798696801000, "s"),
  ("user", json.dumps([D("shell_command", command="ls", output="x", exit_code=1)]), 1798696802000, "s"), ("assistant", json.dumps([D("teleport", exit_code=1), D("finish", tool_name="x"), D("text", text="Done.")]), 1798696803000, "s"), ("assistant", "odd", 1798696804000, "s"), ("assistant", json.dumps([D("text", text="Kid.")]), 1, "m$$call-9")])
con.commit(); con.close()
made('crush', R._crush(db, "s"))
Pm = lambda role, **k: {"type": "message", "timestamp": T, "message": {"role": role, **k}}
pi = lines("pi/1_2.jsonl", {"type": "session", "id": "PI", "cwd": "/shop"}, Pm("user", content="Fix it"), Pm("assistant", content=[B("text", text="Ok."), "odd", B("toolCall", id="a", name="bash", arguments={"command": "pytest -q"}), B("toolCall", id="b", name="bash", arguments={"command": "make"}), B("toolCall", id="c", name="read", arguments={"path": "a"}), B("thinking", thinking="x")]),
  Pm("toolResult", toolCallId="a", toolName="bash", isError=True, content=[B("text", text="exit code 1 was printed first" + " x" * 60 + "\nCommand exited with code 9")]), Pm("toolResult", toolCallId="b", toolName="bash", isError=False, content="made"), Pm("toolResult", toolCallId="c", toolName="read", isError=True, content="no such file"),
  Pm("bashExecution", command="ls", output="x", exitCode=2), Pm("bashExecution", command="pwd", output="x", exitCode=0), Pm("bashExecution", command="top", output="x", cancelled=True, exitCode=0), Pm("bashExecution", command="kill", output="x"), {"type": "compaction", "command": "x"}, {"type": "teleport", "exitCode": 1, "timestamp": T}, {"type": "message", "message": "odd"}, Pm("assistant", content=[B("text", text="Done.")]))
made('pi', R._pi(pi))
Dm = lambda i, role, content, **k: {"type": "message", "id": i, "timestamp": T, "message": {"role": role, "content": content, **k.pop("m", {})}, **k}
dr = lines("droid/1.jsonl", {"type": "session_start", "id": "DR", "cwd": "/shop"}, Dm("1", "user", "Fix it", parentId="0"), Dm("context-2", "user", "not said"), Dm("__internal__3", "user", "nor this"), Dm("4", "user", "for the person's eyes", m={"visibility": "user_only"}), Dm("5", "assistant", [B("text", text="Ok."), "odd", B("tool_use", id="a", name="Execute", input={"command": "pytest -q"}), B("tool_use", id="b", name="Read", input={"file_path": "a"}), B("tool_use", id="c", name="Execute", input={"command": "make"})]),
  Dm("6", "user", [B("tool_result", tool_use_id="a", content="x\n[Process exited with code 1]"), B("tool_result", tool_use_id="b", content="see exit code 3 in it"), B("tool_result", tool_use_id="c", content="stopped", is_error=True)]), {"type": "agent_turn_start", "command": "x"}, {"type": "teleport", "exitCode": 1, "timestamp": T}, {"n": 1, "exitCode": 1}, Dm("7", "assistant", [B("text", text="Done.")]))
made('droid', R._droid(dr))
Kt = lambda t, **k: {"type": t, "time": 1798696800000, **k}
E = lambda t, **k: Kt("context.append_loop_event", event={"type": t, **k})
own = lambda text, **o: Kt("context.append_message", message={"role": "user", "content": [B("text", text=text)], "origin": {"kind": "shell_command", **o}})
k = lines("kimi/KI/x/agents/main/wire.jsonl".replace("/x/", "/"), Kt("profile.bind", environmentDisclosure={"cwd": "/shop"}), Kt("profile.bind", environmentDisclosure={"cwd": "/else"}), Kt("context.append_message", message={"role": "user", "content": "Fix it"}), Kt("context.append_message", message={"role": "user", "content": "put in by the program", "origin": {"kind": "system"}}), Kt("context.append_message", message={"role": "assistant", "content": "Before.", "origin": {"kind": "system"}}), Kt("context.append_message", message="odd"),
  E("content.part", part={"type": "text", "text": "Ok."}), E("content.part", part={"type": "think", "text": "x"}), E("tool.call", toolCallId="a", name="Bash", args={"command": "pytest -q"}), E("tool.result", toolCallId="a", result={"isError": True, "output": "x\nCommand failed with exit code: 3."}), E("tool.call", toolCallId="b", name="Bash", args={"command": "make"}), E("tool.result", toolCallId="b", result={"isError": False, "output": "made"}),
  E("tool.call", toolCallId="c", name="Bash", args={"command": "npm test"}), E("tool.result", toolCallId="c", result={"output": "x"}), E("tool.call", toolCallId="d", name="Read", args={"path": "a"}), E("tool.result", toolCallId="d", result="odd"), own("<bash-stdout>lost</bash-stdout>"), own("<bash-input>ls</bash-input>"), own("<bash-stdout>x\nexit code 2</bash-stdout><bash-stderr></bash-stderr>", isError=True), own("<bash-input>pwd</bash-input>"), own("<bash-stdout>x</bash-stdout><bash-stderr></bash-stderr>"),
  E("tool.progress", command="x"), Kt("x", event="odd", command="y"), E("content.part", part={"type": "text", "text": "Done."}))
lines("kimi/KI/agents/agent-0/wire.jsonl", E("content.part", part={"type": "text", "text": "Kid."}))
made('kimi', R._kimi(k))

ODD = {
    'copilot': ('shell pytest -q | = 3 | view a.py | = failed | shell(declined) pytest -q | = failed | shell make | = failed | shell! make test | = 0 | view! | Edit | = back | unread_entry teleport | = back | it: Done.', 'S', '/shop', 'continued', {'teleport': 1}, [], []),
    'grok': ('you: Fix it | it: On it. Now. | shell pytest -q | = 2 | shell! make | = 0 | shell npm test | = back | background output | = 0 | read_file a | = failed | Edit | = back | unread_entry teleport | = back | unread_entry x/y? | = back? | it: Done.', 'g1', '', 'unread', {'teleport': 1, 'x/y': 1}, ['k2'], [('g2', None, '/kid', 'unread', 'unread_entry teleport | = back | it: Kid.')]),
    'gemini': ('you: Fix it now | it: Ok. | shell pytest -q | = 0 | shell make | = 2 | shell sleep | = back | shell serve | = back | read_file a | = failed | shell later | shell stopped | = failed | shell one | = 0 | Edit? | = back? | you: put in | unread_entry teleport | = back | it: Done.', 'G', '/shop', 'unread', {'teleport': 1}, [], [('K', None, '/kid', 'complete', 'it: Kid.'), ('k2', None, '', 'complete', 'it: Kid 2.')]),
    'gemini, one object': ('you: Old | it: Done.', 'O', '/root', 'complete', {}, [], []),
    'qwen': ('you: Fix it | it: Ok. | shell pytest -q | shell make | read_file a | shell(declined) npm test | = 4 | = 0 | = failed | = failed | unread_entry teleport | = back | it: Done.', 'Q', '/shop', 'continued', {'teleport': 1}, [], [('A1', 'z', '/shop', 'complete', 'it: Kid.'), ('agent-2', None, '/kid', 'continued', 'it: Kid 2.')]),
    'opencode': ('you: Fix it | shell pytest -q | = 5 | shell make | = back | shell(declined) npm test | = failed | shell later | read | shell! ls | = back | shell pwd | = back | Agent Do it | = back | unread_entry teleport | = back | it: Done.', 's', '/shop', 'unread', {'teleport': 1}, [], [('k1', 'h', '/kid', 'complete', 'it: Kid.'), ('k2', None, '/kid2', 'complete', ''), ('s2', None, '/shop', 'complete', '')]),
    'cline': ('you: Fix it | it: Ok.? | shell pytest -q? | shell make? | shell npm test? | shell last? | read_files? | Edit a.py? | run_commands? | = 6? | = 0? | = failed? | = back? | = failed? | = back? | = back? | it: Done.?', 'C1', '/shop', 'complete', {}, [], []),
    'continue': ('you: Fix it? | shell pytest -q? | = 7? | shell pytest -q? | = failed? | shell(declined) pytest -q? | = failed? | shell pytest -q? | shell! make? | = back? | it: Done.?', 'CO', '/shop', 'complete', {}, [], []),
    'crush': ('you: Fix it | shell pytest -q | shell make | shell(declined) npm test | view a | shell serve | shell touch | = 8 | = 0 | = failed | = back | = back | = 0 | shell! ls | = 1 | unread_entry teleport | = back | it: Done.', 's', '/shop', 'unread', {'teleport': 1}, [], [('m$$call-9', 'call-9', '/shop', 'complete', 'it: Kid.'), ('k2', None, '/shop', 'complete', '')]),
    'pi': ('you: Fix it | it: Ok. | shell pytest -q | shell make | read a | = 9 | = 0 | = failed | shell! ls | = 2 | shell! pwd | = 0 | shell! top | = back | shell! kill | = back | unread_entry teleport | = back | it: Done.', 'PI', '/shop', 'unread', {'teleport': 1}, [], []),
    'droid': ('you: Fix it | it: Ok. | shell pytest -q | Read a | shell make | = 1 | = back | = failed | unread_entry teleport | = back | it: Done.', 'DR', '/shop', 'continued', {'teleport': 1}, [], []),
    'kimi': ('you: Fix it | it: Before. | it: Ok. | shell pytest -q | = 3 | shell make | = 0 | shell npm test | = back | Read a | = back | shell! ls | = 2 | shell! pwd | = 0 | unread_entry tool.progress | = back | it: Done.', 'KI', '/shop', 'unread', {'tool.progress': 1}, [], [('agent-0', None, '/shop', 'complete', 'it: Kid.')]),
}
for name, want in ODD.items():
    check(f"a record from {name} with what the kept ones do not have: every step, and how each came back", MADE.get(name), want)
check("  each of them was made and read", sorted(MADE), sorted(ODD))

for k, v in _was.items():
    os.environ.pop(k, None)
    if v is not None:
        os.environ[k] = v
shutil.rmtree(tmp, ignore_errors=True)
if len(RAN) < FLOOR:
    fails.append(f"only {len(RAN)} checks ran; this suite has at least {FLOOR}")
print(f"ALL AGENT TESTS PASS ({len(RAN)} checks)" if not fails else f"FAIL: {len(fails)} {fails}")
sys.exit(1 if fails else 0)
