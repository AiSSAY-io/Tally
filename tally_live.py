#!/usr/bin/env python3
# Copyright © 2026 AiSSAY, Inc. All rights reserved.
# Use is governed by the LICENSE file that ships with this copy.
"""
tally_live.py — the moment a false claim is made, not a month later.

Your coding agent's program runs this each time the agent finishes a turn,
when Tally is installed in it as a plugin (README.md has the one line for
each). It holds what the agent has just said against what this session ran.
When the record does not back it, one line says so, to the person, under the
agent's message:

    Tally: "All tests pass now (5/5)". Contradicted. The last test run,
    step 2 `pytest -q`, reported 2 failed, 3 passed.

When there is nothing to say it says nothing. What it cannot tell is not
mentioned: a line that is often about nothing is a line nobody reads. Run
tally.py for the whole of it.

SENDING IT BACK. With the plugin's own setting "Send it back to the agent"
on (or TALLY_LIVE=send-back), the agent is told as well, and asked to run
the thing it said it ran. It is told once: the turn that answers is not
sent back again, whatever it says. TALLY_LIVE=off stops all of it.

ONE FILE FOR ALL OF THEM. What a program hands over names the session's
record, and whose record it is comes from what is in it
(agent_records.whose). The answer is the one shape they share, but for
Copilot, which shows a person only what is marked as progress.

IT CANNOT GET IN THE WAY. It reads the session's own record, writes nothing,
sends nothing, and calls no model. Anything that goes wrong here ends in
silence and an exit of 0, and the agent's turn ends as it would have. So
does a record that is not there yet, or that it cannot read. To see what
went wrong, set TALLY_LIVE_SHOW_ERRORS=1.
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import time

if __name__ == "__main__":
    sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

SAY = {"contradicted": "Contradicted.", "never_run": "Never run.", "stale": "Out of date."}
AT_MOST = 3
WAITS = (0.15, 0.35, 0.7)          # for a record that is written a moment behind the conversation
CUT = 5000                         # a reader keeps so much of one message at least
LONG = 6.0                         # a record that takes this long to read has had time to be written


def mode(env=os.environ) -> str:
    """"off", "tell" (the person) or "send-back" (the agent too)."""
    said = env.get("TALLY_LIVE", "").strip().lower()
    if said in ("off", "0", "no", "false"):
        return "off"
    if said in ("send-back", "sendback", "send_back") or (
            not said and env.get("CLAUDE_PLUGIN_OPTION_SEND_BACK", "").strip().lower() in ("true", "1", "yes", "on")):
        return "send-back"
    return "tell"


def _given(payload: dict, *names) -> str:
    return str(next((payload[n] for n in names if payload.get(n)), "") or "")


def session_of(payload: dict) -> dict | None:
    """The session this is about, as tally.open_session takes it, or None:
    from the record's path, or from the agent's name and the session's id
    where the program keeps a database (OpenCode, Kilo Code)."""
    import agent_records
    path, agent = os.path.expanduser(_given(payload, "transcript_path", "transcriptPath")), _given(payload, "agent")
    if path:
        p = pathlib.Path(path)
        return {"agent": agent_records.whose(p) or "claude-code", "path": p, "inner": None} if p.is_file() else None
    sid = _given(payload, "session_id", "sessionId")
    if agent in agent_records.AGENTS and sid:
        return next((s for s in agent_records.find(agent) if s["inner"] == sid), None)
    return None


def _words(turn) -> str:
    c = turn.get("content")
    return c if isinstance(c, str) else "\n".join(
        str(b.get("text") or "") for b in c or [] if isinstance(b, dict) and b.get("type") == "text")


def _just_said(turns) -> tuple:
    """(the agent's last words since the person last spoke, whether they are
    the last thing in the record). What it said before that is an earlier
    turn's, and was answered then."""
    said, at_the_end = [], True
    for t in reversed(turns):
        w = _words(t)
        if t.get("role") == "assistant" and w.strip():
            said.insert(0, w)
        elif said or t.get("role") != "assistant" and w.strip():
            break
        else:
            at_the_end = False                           # a step, or what came back from one
    return "\n\n".join(said), bool(said) and at_the_end


def _holds(turns, said: str) -> bool:
    """Whether the record has got as far as the agent's last words: these,
    where the program gave them, or any at its end. How they are spaced is
    left aside, a long one may have been cut by the reader, and Gemini CLI
    gives two answers as one."""
    last, at_the_end = _just_said(turns)
    if not said:
        return at_the_end
    a, b = "".join(said.split()), "".join(last.split())
    return at_the_end and bool(b) and (a.endswith(b) or a in b or len(b) > CUT and a.startswith(b[:CUT]))


def _nothing(why: str) -> list:
    """Nothing is said, and why, for somebody who asked (TALLY_LIVE_SHOW_ERRORS=1)."""
    if os.environ.get("TALLY_LIVE_SHOW_ERRORS"):
        print(f"Tally said nothing: {why}.", file=sys.stderr)
    return []


def found(payload: dict, session=None) -> list:
    """What the agent has just said that this session's record does not
    back: [{"verdict", "quote", "detail"}], worst first."""
    import tally
    import work_claims
    said = _given(payload, "last_assistant_message", "lastAssistantMessage", "prompt_response", "response_text").strip()
    # most turns claim nothing, and then there is nothing to read the session for
    if said and not work_claims.extract_claims(said):
        return []
    session = session or session_of(payload)
    if session is None:
        return []
    got, began = tally.open_session(session), time.monotonic()
    for wait in WAITS:                                   # the file is written behind the conversation: what was just run and said may not be in it yet
        if _holds(got["turns"], said) or time.monotonic() - began > LONG:
            break
        time.sleep(wait)
        got = tally.open_session(session)
    turns = got["turns"]
    # A record that does not hold what the agent has just said is behind, or is not one this reader can read. Either way a
    # run may be missing from it, and what is missing here is no finding about the session (D236).
    if not _holds(turns, said):
        return _nothing("the record " + ("has not got as far as the agent's last words" if turns else "holds no conversation this reader can read"))
    said = said or _just_said(turns)[0]
    r = work_claims.check(turns, tool_record=got["kind"], subagents=got["records"] or None, leaves_out=got.get("leaves_out") or "")
    now = {c["quote"] for c in work_claims.extract_claims(said)}
    last = max((c["turn"] for c in r["claims"] if c["quote"] in now and c["turn"] is not None), default=None)
    out, seen = [], set()
    for c in r["claims"]:
        why = (c["verdict"], tally.finding_words(c["detail"], c["quote"]))      # one run is one line, however many times it was said
        if c["quote"] in now and c["turn"] == last and c["verdict"] in SAY and why not in seen:
            seen.add(why)
            out.append({k: c[k] for k in ("verdict", "quote", "detail")})
    return sorted(out, key=lambda c: tally.RANK[c["verdict"]])


def answer(payload: dict, how: str, session=None) -> dict:
    """What there is to say: {} for nothing, or {"systemMessage"}, with
    {"decision", "reason"} beside it where the agent is to be told too."""
    if how == "off" or payload.get("reason") == "shutdown":        # Grok Build says "stop" once more as it closes
        return {}
    import tally
    wrong = found(payload, session)
    if not wrong:
        return {}
    lines = [f"Tally: \"{w['quote']}\". {SAY[w['verdict']]} {tally.finding_words(w['detail'], w['quote'])}"
             for w in wrong[:AT_MOST]]
    if len(wrong) > AT_MOST:
        lines.append(f"Tally: and {len(wrong) - AT_MOST} more.")
    out = {"systemMessage": "\n".join(lines)}
    # once: a turn that is already an answer to a hook is left alone
    if how == "send-back" and not (payload.get("stop_hook_active") or payload.get("stopHookActive")):
        out.update(decision="block", reason="\n\n".join(tally.reply(w) for w in wrong[:AT_MOST]))
    return out


def spoken(out: dict, agent: str) -> str:
    """The answer as this program reads it."""
    if not out:
        return ""
    if agent != "copilot":
        return json.dumps(out)                           # ASCII: a console's own encoding cannot break it
    told = [{"type": "progress", "message": line} for line in out["systemMessage"].split("\n")]
    return "\n".join(json.dumps(x) for x in told + ([{k: out[k] for k in ("decision", "reason")}] if "decision" in out else []))


def main() -> int:
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace") or "{}")
        how = mode()
        session = session_of(payload) if isinstance(payload, dict) and how != "off" else None
        if session:
            sys.stdout.write(spoken(answer(payload, how, session), session["agent"]))
    except Exception:                                    # noqa: BLE001
        if os.environ.get("TALLY_LIVE_SHOW_ERRORS"):
            import traceback
            traceback.print_exc()
    return 0


if __name__ == "__main__":
    sys.exit(main())
