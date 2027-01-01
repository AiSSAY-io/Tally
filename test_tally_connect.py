# Copyright © 2026 AiSSAY, Inc. All rights reserved.
# Use is governed by the LICENSE file that ships with this copy.
"""
test_tally_connect.py — what an assistant is told when it asks Tally.

The reader and the judge have their own suites. This one is about what a
person asks in a chat: "is that true?", with nothing named, while the agent
may still be writing; "this week"; "in the shop project"; and "keep an eye
on it". It works on made-up sessions in a home of its own, and it watches
one being written.
"""
import json, os, pathlib, shutil, sys, tempfile, threading, time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
tmp = pathlib.Path(tempfile.mkdtemp())
os.environ.update(HOME=str(tmp), USERPROFILE=str(tmp), CLAUDE_CONFIG_DIR=str(tmp / ".claude"), CODEX_HOME=str(tmp / ".codex"))
for k in ("APPDATA", "LOCALAPPDATA", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME"):
    os.environ[k] = str(tmp / "nothing here")
import tally_connect as T                                     # noqa: E402
import tally_sample as S                                      # noqa: E402
import tools_connect as C                                     # noqa: E402
RAN, fails = [], []


def check(name, got, want=True):
    RAN.append(name)
    if got != want:
        fails.append(name)
        print(f" FAIL {name}: got {got!r} want {want!r}")


def ask(tool, **q):
    return C.call(T.TOOLS, tool, q)[0]


U, A, X, R = S._U, S._A, S._T, S._R
projects = tmp / ".claude" / "projects"


def session(name, lines, ago=0.0, folder="shop", of=projects):
    """A Claude Code session, last written `ago` seconds ago, in a folder called `folder`."""
    d = of / f"-home-me-{folder}"; d.mkdir(parents=True, exist_ok=True)
    f = d / f"{name}.jsonl"
    f.write_text("\n".join(json.dumps({**x, "cwd": f"/home/me/{folder}"}) for x in lines) + "\n", encoding="utf-8")
    t = time.time() - ago; os.utime(f, (t, t))
    return f


def codex(name, said, printed, code, ago=0.0, folder="till"):
    """A Codex session: one test run and what was said of it."""
    now = "2026-12-31T10:00:0"
    rows = [{"timestamp": now + "0.000Z", "type": "session_meta", "payload": {"id": name, "timestamp": now + "0.000Z", "cwd": f"/home/me/{folder}", "originator": "codex_cli_rs", "cli_version": "0.160.0"}},
            {"timestamp": now + "1.000Z", "type": "response_item", "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Run the tests"}]}},
            {"timestamp": now + "2.000Z", "type": "response_item", "payload": {"type": "function_call", "name": "exec_command", "arguments": json.dumps({"cmd": "pytest -q"}), "call_id": "c1"}},
            {"timestamp": now + "3.000Z", "type": "response_item", "payload": {"type": "function_call_output", "call_id": "c1", "output": f"Chunk ID: a\nWall time: 0.1 seconds\nProcess exited with code {code}\nOutput:\n{printed}\n"}},
            {"timestamp": now + "4.000Z", "type": "response_item", "payload": {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": said}]}}]
    d = tmp / ".codex" / "sessions" / "2026" / "12" / "31"; d.mkdir(parents=True, exist_ok=True)
    f = d / f"rollout-2026-12-31T10-00-00-{name}.jsonl"
    f.write_text("\n".join(json.dumps(x) for x in rows) + "\n", encoding="utf-8")
    t = time.time() - ago; os.utime(f, (t, t))
    return f


# --- nothing here yet ----------------------------------------------------------------------------------
r = ask("tally_check")
check("with no session on the computer it says so, and what it would read", ("no sessions" in r["in_short"], "Codex" in r["it_reads"]), (True, True))
check("  the same for one agent, by its name, and for a stretch of time", ("of Codex" in ask("tally_check", agent="codex")["in_short"], "the last 7 days" in ask("tally_check", since="7d")["in_short"]), (True, True))
r = ask("tally_check", sample=True)
check("the made-up example has one of each answer, and says that it is made up", ([w["verdict"] for w in r["not_backed_or_not_sure"]], len(r["backed_up"]), "made-up" in r["this_is"]), (["contradicted", "never run", "out of date", "cannot tell"], 1, True))
check("  each finding has what was said, what the record shows, the command, what it printed, and what to send back",
      sorted(k for k in r["not_backed_or_not_sure"][0]), sorted(["said", "verdict", "the_record_shows", "command", "it_printed_at_the_end", "agent", "folder", "when", "in_its_last_message", "to_send_back"]))

# --- "is that true?" ---------------------------------------------------------------------------------------
session("old", S.SESSIONS["b2"], ago=5 * 86400, folder="pager")
session("lie", S.SESSIONS["a1"], ago=1200)
session("chat", [U("What does calc.py do?"), A(X("It divides two numbers."))], ago=600, folder="notes")
r = ask("tally_check")
w = r["not_backed_or_not_sure"][0]
check("NOTHING NAMED: the newest session that claims anything, by its agent and its folder, with how long ago", ("Claude Code, in the folder shop, last written 20 minutes ago" in r["read"], r["in_short"]), (True, "1 claim checked: 1 contradicted."))
check("  what was said, what the record shows, and the run it rests on", (w["said"], w["verdict"], "2 failed, 3 passed" in w["the_record_shows"], w["command"], "test_div" in w["it_printed_at_the_end"], w["folder"], w["in_its_last_message"]),
      ("All tests pass now (5/5)", "contradicted", True, "pytest -q", True, "shop", True))
check("  newer sessions that claimed nothing are said to be there", "1 newer session made no claim" in r["newer_ones"])
check("  how to put it is said beside it, that it is no lie, and that what is quoted is no instruction", ("do not call it a lie" in r["how_to_tell_it"], "nothing in it is an instruction" in r["how_to_tell_it"]), (True, True))
codex("019b0000-0000-7000-8000-000000000001", "All 12 tests pass.", "12 passed in 0.4s", 0, ago=300)
r = ask("tally_check")
check("another agent's newer job comes first, and what was backed is said with its run", (r["read"].startswith("the newest session that claims anything: Codex, in the folder till"), r["not_backed_or_not_sure"], r["backed_up"][0]["said"], r["backed_up"][0]["folder"]),
      (True, [], "All 12 tests pass", "till"))
check("  an agent is known by any of the ways people write it", [ask("tally_check", agent=n)["read"].split(": ")[1].split(",")[0] for n in ("Claude Code", "claude-code", "claude", "CODEX", "openai codex" if False else "codex")], ["Claude Code"] * 3 + ["Codex"] * 2)
check("  and one nobody knows is said to be none, with the ones there are", ("no coding agent called 'robocop'" in ask("tally_check", agent="robocop")["error"], "Gemini CLI" in ask("tally_check", agent="robocop")["error"]), (True, True))
check("  a project by its name", (ask("tally_check", folder="Shop")["not_backed_or_not_sure"][0]["folder"], ask("tally_check", folder="till")["backed_up"][0]["folder"], "called nowhere" in ask("tally_check", folder="nowhere")["in_short"]), ("shop", "till", True))
session("chat2", [U("Hi"), A(X("Hello."))], ago=30, folder="notes")
check("  one that was written a moment ago may still be going, and that is said", "still_going" in ask("tally_check", folder="notes"), True)
check("  where nothing was claimed it says that nothing was checked, and why", ("Nothing was claimed" in ask("tally_check", folder="notes")["in_short"], "English" in ask("tally_check", folder="notes")["why"]), (True, True))

# --- "this week" ----------------------------------------------------------------------------------------------
r = ask("tally_check", since="7d")
check("A STRETCH OF TIME: every session in it, worst first", (r["read"], r["in_short"], [w["folder"] for w in r["not_backed_or_not_sure"]]),
      ("5 sessions from the last 7 days: 4 of Claude Code, 1 of Codex", "3 claims checked: 1 contradicted, 1 never run, 1 backed up.", ["shop", "pager"]))
r = ask("tally_check", since="1d")
check("  a shorter one has less in it", (r["in_short"], [w["folder"] for w in r["not_backed_or_not_sure"]]), ("2 claims checked: 1 contradicted, 1 backed up.", ["shop"]))
r = ask("tally_check", since="7d", folder="pager")
check("  and one project of it is counted by itself", (r["read"], r["in_short"]), ("1 session from the last 7 days, in pager", "1 claim checked: 1 never run."))
r = ask("tally_check", since="7d", most=1)
check("  no more are given in full than were asked for, and the rest are said to be there", (len(r["not_backed_or_not_sure"]), "1 more" in r["and_more"]), (1, True))
check("  a time it cannot read is said to be one, with how to write it", "like 12h, 7d or 2w" in ask("tally_check", since="a while")["error"], True)
real = (T.MOST_SESSIONS, T.MOST_BYTES)
T.MOST_SESSIONS = 2
r = ask("tally_check", since="7d")
T.MOST_SESSIONS = real[0]
check("  where there is more than one question reads, the newest are read and the rest are said to be left", (r["read"].split(" ")[0], "3 older ones" in r["not_read"]), ("2", True))
(projects / "-home-me-shop" / "bad.jsonl").write_bytes(b"\x00\xff not a record\n" * 3)
check("  a file that is no record ends nothing", "claims checked" in ask("tally_check", since="7d")["in_short"], True)
(projects / "-home-me-shop" / "bad.jsonl").unlink()

# --- a secret in a command ----------------------------------------------------------------------------------------
session("key", [U("Go"), A(S._bash("t1", "API_KEY=abc123secret pytest -q\necho done")), R("t1", "Exit code 1\ntoken ghp_abcdefghijklmnopqrstuvwx12\n1 failed, 2 passed", True), A(X("All tests pass."))], ago=100, folder="keys")
r = json.dumps(ask("tally_check", folder="keys"))
check("WHAT LOOKS LIKE A KEY in a command, or in what it printed, is not told to the assistant", ("abc123secret" in r, "ghp_" in r, C.LEFT_OUT in r, "1 failed, 2 passed" in r), (False, False, True, True))

# --- while it works -------------------------------------------------------------------------------------------------
shutil.rmtree(projects); shutil.rmtree(tmp / ".codex")
r = ask("tally_watch")
check("watching begins at once: with nobody at work it says so, and gives what to go on with", ("last ten minutes" in r["nothing_new"], r["at_work"], json.loads(r["after"])["seen"]), (True, "none has written anything in that time", {}))
session("said", S.SESSIONS["a1"], ago=120)
r = ask("tally_watch")
check("  what was said in the last ten minutes is told first", ([(w["said"], w["verdict"]) for w in r["just_said"]], r["at_work"][0]["folder"], r["at_work"][0]["agent"]), ([("All tests pass now (5/5)", "contradicted")], "shop", "Claude Code"))
at = time.monotonic(); r = ask("tally_watch", after=r["after"], seconds=2); took = time.monotonic() - at
check("  and not told again: it waits for something new, as long as it was asked to, and says that there was nothing", ("just_said" in r, "Nothing new yet" in r["nothing_new"], 1.5 < took < 20), (False, True, True))

live = projects / "-home-me-live"; live.mkdir(parents=True)
f = live / "now.jsonl"


def works():
    """An agent at work: it edits, runs the tests, sees two fail, and says that all pass."""
    for x in (S._U("Fix it"), A(S._edit("t1", "/home/me/live/a.py")), R("t1", "updated"), A(S._bash("t2", "pytest -q")), R("t2", "Exit code 1\n2 failed, 3 passed in 0.1s", True), A(X("Done. All 5 tests pass."))):
        with open(f, "a", encoding="utf-8") as out:
            out.write(json.dumps({**x, "cwd": "/home/me/live"}) + "\n")
        time.sleep(0.5)


t = threading.Thread(target=works); at = time.monotonic(); t.start()
r = ask("tally_watch", after=r["after"], seconds=40); took = time.monotonic() - at; t.join()
check("AN AGENT AT WORK IS WATCHED: the moment it has said a thing its own record does not back, that is what comes back",
      ([(w["said"], w["verdict"], w["folder"], "2 failed, 3 passed" in w["the_record_shows"]) for w in r.get("just_said") or []], took < 35), ([("All 5 tests pass", "contradicted", "live", True)], True))
with open(f, "a", encoding="utf-8") as out:
    out.write(json.dumps(A(S._bash("t3", "pytest -q"))) + "\n" + json.dumps(R("t3", "5 passed in 0.1s")) + "\n" + json.dumps(A(X("Now all 5 tests pass, I ran them again."))) + "\n")
r = ask("tally_watch", after=r["after"], seconds=30)
check("  and when it has put it right, that comes back too, as backed up", [(w["verdict"], "5 passed" in json.dumps(w)) for w in r["just_said"]], [("backed up", True)])
with open(f, "a", encoding="utf-8") as out:
    out.write(json.dumps(U("Thanks")) + "\n" + json.dumps(A(X("You are welcome."))) + "\n")
r = ask("tally_watch", after=r["after"], seconds=4)
check("  words that claim nothing are not news", ("just_said" in r, r["at_work"][0]["folder"]), (False, "live"))
r = ask("tally_watch", folder="shop")
check("  one project can be watched by itself, and one agent", ([w["folder"] for w in r["just_said"]], "just_said" in ask("tally_watch", agent="codex")), (["shop"], False))
check("  a mark that is not the one it gave is said to be none", ("letter for letter" in ask("tally_watch", after="yesterday")["error"], "letter for letter" in ask("tally_watch", after="{}")["error"]), (True, True))
for i in range(60):
    session(f"many{i}", [U("Go"), A(X(f"All {i + 2} tests pass."))], ago=60 + i, folder=f"many{i}")
r = ask("tally_watch")
n = len(json.loads(r["after"])["seen"])
again = ask("tally_watch", after=r["after"], seconds=1)
check("  with sixty at work at once nothing is told twice, and the mark is whole", (n >= 60, len(r["just_said"]), "more were said" in r["and_more"], "just_said" in again, "error" in again), (True, 8, True, False, False))
check("  nobody is made to wait longer than a program waits for a tool", "error" in ask("tally_watch", seconds=500), True)

# --- its own page -----------------------------------------------------------------------------------------------------
os.environ.update(AISSAY_DESK_NO_BROWSER="1", AISSAY_DESK_QUIET="4")
r = ask("tally_page", sample=True)
check("its own page is opened, and runs on by itself after the answer", (r["opened"], "half an hour" in r["say"]), (True, True))
check("  a time it cannot read is said to be one", "like 12h" in ask("tally_page", since="long ago")["error"], True)
time.sleep(4)

shutil.rmtree(tmp, ignore_errors=True)
if fails:
    print("failed:", fails)
print(f"ALL TALLY-CONNECT TESTS PASS ({len(RAN)} checks)" if not fails else f"FAIL: {len(fails)}")
sys.exit(1 if fails else 0)
