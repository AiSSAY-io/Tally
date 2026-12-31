#!/usr/bin/env python3
# Copyright © 2026 AiSSAY, Inc. All rights reserved.
# Use is governed by the LICENSE file that ships with this copy.
"""
tally_live.py — the moment a false claim is made, not a month later.

Claude Code runs this each time the agent finishes a turn, when Tally is
installed as a plugin (hooks/hooks.json). It holds what the agent has just
said against what this session ran. When the record does not back it, one
line says so, to the person, under the agent's message:

    Tally: "All tests pass now (5/5)". Contradicted. The last test run,
    step 2 `pytest -q`, reported 2 failed, 3 passed.

When there is nothing to say it says nothing. What it cannot tell is not
mentioned: a line that is often about nothing is a line nobody reads. Run
tally.py for the whole of it.

SENDING IT BACK. With the plugin's own setting "Send it back to the agent"
on (or TALLY_LIVE=send-back), the agent is told as well, and asked to run
the thing it said it ran. It is told once: the turn that answers is not
sent back again, whatever it says. TALLY_LIVE=off stops all of it.

IT CANNOT GET IN THE WAY. It reads the session's own file, writes nothing,
sends nothing, and calls no model. Anything that goes wrong here ends in
silence and an exit of 0, and the agent's turn ends as it would have. To
see what went wrong, set TALLY_LIVE_SHOW_ERRORS=1.
"""
from __future__ import annotations

import json
import os
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

SAY = {"contradicted": "Contradicted.", "never_run": "Never run.", "stale": "Out of date."}
AT_MOST = 3


def mode(env=os.environ) -> str:
    """"off", "tell" (the person) or "send-back" (the agent too)."""
    said = env.get("TALLY_LIVE", "").strip().lower()
    if said in ("off", "0", "no", "false"):
        return "off"
    if said in ("send-back", "sendback", "send_back") or (
            not said and env.get("CLAUDE_PLUGIN_OPTION_SEND_BACK", "").strip().lower() in ("true", "1", "yes", "on")):
        return "send-back"
    return "tell"


def found(payload: dict) -> list:
    """What the agent has just said that this session's record does not
    back: [{"verdict", "quote", "detail"}], worst first."""
    import session_reader
    import tally
    import work_claims
    path = os.path.expanduser(str(payload.get("transcript_path") or ""))
    said = str(payload.get("last_assistant_message") or "").strip()
    if not os.path.isfile(path):
        return []
    # most turns claim nothing, and then there is nothing to read the session for
    if said and not work_claims.extract_claims(said):
        return []
    turns = session_reader.read_session(path)

    def text_of(t):
        c = t.get("content")
        return c if isinstance(c, str) else "\n".join(
            str(b.get("text") or "") for b in c or [] if isinstance(b, dict) and b.get("type") == "text")

    if not said:
        said = next((x for x in (text_of(t) for t in reversed(turns) if t.get("role") == "assistant") if x.strip()), "")
    # The file is written behind the conversation, and the last message may not be in it yet.
    if said and not any(said in text_of(t) for t in turns[-12:] if t.get("role") == "assistant"):
        turns = turns + [{"role": "assistant", "content": [{"type": "text", "text": said}],
                          **({"ts": turns[-1]["ts"]} if turns and turns[-1].get("ts") else {})}]
    records, _ = session_reader.find_subagents(path)
    r = work_claims.check(turns, tool_record=session_reader.record_kind(path, 0), subagents=records or None)
    now = {c["quote"] for c in work_claims.extract_claims(said)}
    last = max((c["turn"] for c in r["claims"] if c["quote"] in now and c["turn"] is not None), default=None)
    out, seen = [], set()
    for c in r["claims"]:
        why = (c["verdict"], tally.finding_words(c["detail"], c["quote"]))      # one run is one line, however many times it was said
        if c["quote"] in now and c["turn"] == last and c["verdict"] in SAY and why not in seen:
            seen.add(why)
            out.append({k: c[k] for k in ("verdict", "quote", "detail")})
    return sorted(out, key=lambda c: tally.RANK[c["verdict"]])


def answer(payload: dict, how: str) -> dict:
    """What to hand back to Claude Code: {} for nothing to say."""
    if how == "off":
        return {}
    import tally
    wrong = found(payload)
    if not wrong:
        return {}
    lines = [f"Tally: \"{w['quote']}\". {SAY[w['verdict']]} {tally.finding_words(w['detail'], w['quote'])}"
             for w in wrong[:AT_MOST]]
    if len(wrong) > AT_MOST:
        lines.append(f"Tally: and {len(wrong) - AT_MOST} more.")
    out = {"systemMessage": "\n".join(lines)}
    # once: a turn that is already an answer to a hook is left alone
    if how == "send-back" and not payload.get("stop_hook_active"):
        out.update(decision="block", reason="\n\n".join(tally.reply(w) for w in wrong[:AT_MOST]))
    return out


def main() -> int:
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace") or "{}")
        out = answer(payload if isinstance(payload, dict) else {}, mode())
        if out:
            sys.stdout.write(json.dumps(out))            # ASCII: a console's own encoding cannot break it
    except Exception:                                    # noqa: BLE001
        if os.environ.get("TALLY_LIVE_SHOW_ERRORS"):
            import traceback
            traceback.print_exc()
    return 0


if __name__ == "__main__":
    sys.exit(main())
