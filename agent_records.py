# Copyright © 2026 AiSSAY, Inc. All rights reserved.
# Use is governed by the LICENSE file that ships with this copy.
"""
agent_records.py — the other coding agents' own records of a session, read into the one shape the judge knows.

session_reader.py reads Claude Code and Codex. This reads the rest: GitHub
Copilot (its command line, and its chat in VS Code), Grok Build in the
terminal, Gemini CLI, Qwen Code, OpenCode, Kilo Code, Cline, Continue, Crush,
Pi, Droid and Kimi Code. Each keeps a record of what it did on this computer,
each in its own way. What comes out is the same for all of
them: the turns in order, with what was said, what was run, and what that
printed.

HOW EACH WAS LEARNED. Not from a description. Each program was installed and
run, against a stand-in model that says "all tests pass" after a run in which
two failed, and what the program wrote down was read (31 December 2026; the
versions are in AGENTS below, the method in lab/README.md). The one
exception is VS Code, which cannot be run without an account: its reader was
written from VS Code's own source and has not met a real session yet.

WHAT THEY CALL SUCCESS. In seven of these records a failing test run has the
same word beside it as a passing one: `"success": true`, `"is_error": false`,
`"completed"` in three of them, `"done"`. The tool worked, and the tests
failed. So none of those words is taken for a pass. The exit code is, where
the program wrote one down, and what the run printed is. They are side by
side in docs/what-agents-write-down.md.

A COMMAND THAT NEVER RAN. One that was refused, or was asked for wrongly, is
in the record too, and looks like a failed one. It is kept as a step, and not
as a run.

IT READS AND DOES NOTHING ELSE. Nothing is written, run or sent. Three of
these programs keep their sessions in a database that also holds other things
(sign-ins, in two of them). The connection made here is refused every table
but the ones that hold the conversation, by SQLite itself (_rows).
"""
from __future__ import annotations

import json
import os
import pathlib
import re

import session_reader
import work_claims
from session_reader import Unreadable, _head_and_tail, _iso_ms, _lines

MAX_FILE = 256 * 1024 * 1024              # a record larger than this is named, not read
MAX_KIDS = session_reader.MAX_SUBAGENTS

# What each program calls its tools, in lower case. A name that is not here keeps its own.
_SHELL = frozenset("bash shell powershell run_shell_command run_terminal_command run_terminal_cmd run_in_terminal execute "
                   "execute_command exec_command background_process monitor".split())
_EDIT = frozenset("edit write create multiedit multi_edit write_file replace search_replace editor create_file edit_file "
                  "replace_string_in_file multi_replace_string_in_file insert_edit_into_file edit_notebook_file "
                  "edit_notebook notebookedit patch".split())
_PATCH = frozenset(("apply_patch", "applypatch"))
_HAND = frozenset("task agent invoke_agent spawn_subagent spawn_agent runsubagent run_subagent agentswarm execution_subagent".split())
_LAST_WORDS = frozenset("submit_and_exit attempt_completion complete_task task_complete".split())
_PATHS = ("file_path", "filePath", "filepath", "path", "target_file", "notebook_path", "absolute_path")
# What a program writes in place of a result when the thing asked for was never started.
_NOT_STARTED = re.compile(
    r"\b(?:permission|denied|reject\w*|declined|not (?:been )?(?:executed|allowed|permitted|started|run\b)|disallow\w*|blocked by|"
    r"rule which prevents|invalid (?:arguments?|input|param\w*|tool)|schemaerror|unknown (?:agent|tool)|not a valid|"
    r"must (?:be|have)\b|is required|has not been read)", re.I)
_CODE = re.compile(r"(?:\bexit(?:ed)?(?: with)?(?: exit)? code:?|\bexited with|\breturn(?:ed)? code:?)\s*(-?\d{1,10})\b", re.I)


# ---- the record as it is read ---------------------------------------------------

class Log:
    """One session's turns, oldest first, one thing to a turn, each with the
    time the program wrote on it. `unread` counts the entries of a kind no
    reader here knows that could have been something the session ran."""

    def __init__(self):
        self.turns, self.unread, self._open, self._n = [], {}, {}, 0

    def _put(self, role, block, ts):
        self.turns.append({"role": role, "content": [block], **({"ts": ts} if ts else {})})

    def person(self, text, ts=None):
        if str(text or "").strip():
            self._put("user", {"type": "text", "text": str(text)[:session_reader.MAX_BLOCK]}, ts)

    def said(self, text, ts=None):
        if str(text or "").strip():
            self._put("assistant", {"type": "text", "text": str(text)[:session_reader.MAX_BLOCK]}, ts)

    def call(self, cid, name, inp, ts=None, by=None):
        """`by` is "person" for a command the person ran themselves, from
        the agent's own prompt."""
        name, inp = step(name, inp)
        if name == "last words":                         # how some of them end: what was said is in the call
            self.said(inp, ts)
            return
        self._n += 1
        cid = str(cid or f"call-{self._n}")
        block = {"type": "tool_use", "id": cid, "name": name, "input": inp, **({"by": by} if by else {})}
        self._open[cid] = block
        self._put("assistant", block, ts)

    def answer(self, cid, out, ts=None, code=None, failed=None, ran=None):
        """What came back. `code` is the exit code where the program wrote
        one. `failed` is the program's own word that the tool did not do
        what was asked, and `ran` False that it never started."""
        block = self._open.pop(str(cid), None)
        if block is None:                                # the answer to something kept as words, or never asked
            return
        out = str(out if out is not None else "")
        shell = block["name"] == "shell"
        if ran is None:
            ran = not (failed and code is None and _NOT_STARTED.search(out[:600]) and not _CODE.search(out[:600]))
        if not ran:
            if shell:
                block["input"] = {"declined": block["input"].get("command")}
            out, failed = "Not run: " + out, True
        elif shell and code is not None:
            out, failed = f"Exit code: {code}\n" + out, code != 0
        self._put("user", {"type": "tool_result", "tool_use_id": block["id"], "content": _head_and_tail(out),
                           **({"is_error": bool(failed)} if failed is not None else {})}, ts)

    def by_hand(self, command, out, ts=None, code=None, failed=None):
        """A command of the person's own, and what it printed, where the
        program writes the two as one thing."""
        self._n += 1
        cid = f"own-{self._n}"
        self.call(cid, "bash", {"command": str(command or "").strip()}, ts, by="person")
        self.answer(cid, out, ts, code, failed, ran=True)

    def ended(self, task, out, ts=None, code=None):
        """How a command that was sent to the background ended, when the
        record says so by itself: a later step that names it."""
        self._n += 1
        cid = f"ended-{self._n}"
        self._put("assistant", {"type": "tool_use", "id": cid, "name": "background output", "input": {"task_id": str(task)}}, ts)
        self._put("user", {"type": "tool_result", "tool_use_id": cid,
                           "content": _head_and_tail((f"Exit code: {code}\n" if code is not None else "") + str(out or ""))}, ts)

    def changed(self, ts=None):
        """The files may have been put back to how they were (a rewind): a
        change nobody named."""
        self.call(None, "edit", {}, ts)
        self.answer(f"call-{self._n}", "files put back", ts)

    def unknown(self, what, entry, ts=None):
        """An entry of a kind not known here. Counted, and marked where it
        stands, when it looks like something that was run."""
        if not _may_be_a_step(entry):
            return
        what = str(what)[:60]
        self.unread[what] = self.unread.get(what, 0) + 1
        self._n += 1
        cid = f"unread-{self._n}"
        self._put("assistant", {"type": "tool_use", "id": cid, "name": session_reader.UNREAD_STEP,
                                "input": {"kind": what, "entries": 1}}, ts)
        self._put("user", {"type": "tool_result", "tool_use_id": cid, "content": ""}, ts)


def _may_be_a_step(o, depth=0) -> bool:
    if depth > 6:
        return False
    if isinstance(o, dict):
        return any(re.fullmatch(r"(?i)command(?:_?line)?|exit_?code|tool_?(?:name|call(?:_?id)?s?)", str(k)) and v not in (None, "", [], {})
                   or _may_be_a_step(v, depth + 1) for k, v in o.items())
    return isinstance(o, list) and any(_may_be_a_step(x, depth + 1) for x in o[:50])


def _obj(v):
    """A tool's arguments, which half of these programs keep as JSON text."""
    if isinstance(v, str):
        try:
            return json.loads(v)
        except ValueError:
            return v
    return v


def _text(v) -> str:
    """The text in a result, however it is wrapped."""
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    if isinstance(v, list):
        return "\n".join(x for x in (_text(i) for i in v) if x)
    if isinstance(v, dict):
        for k in ("text", "output", "error", "result", "value", "content", "message"):
            if v.get(k):
                return _text(v[k])
        return "" if set(v) <= {"type", "text"} else json.dumps(v)
    return str(v)


def step(name, inp) -> tuple:
    """(name, input) as the judge knows them: a shell command, a change to
    named files, work handed to a sub-agent, the agent's last words, or the
    tool under its own name."""
    inp = _obj(inp)
    low = str(name or "").strip().lower()
    if low in ("use_tool", "tool_call") and isinstance(inp, dict) and (inp.get("tool_name") or inp.get("name")):
        return step(inp.get("tool_name") or inp.get("name"), inp.get("tool_input", inp.get("arguments")))
    d = inp if isinstance(inp, dict) else {}
    if low in _LAST_WORDS:
        return "last words", _text(d.get("result") or d.get("summary") or d.get("message") or d or inp)
    if low in _HAND:
        # Not whatever else is in it: OpenCode's `task` can carry a `command`, which is the slash command that
        # started the job and is not a command that was run.
        return "Agent", {"prompt": _text(d.get("prompt") or d.get("prompt_template") or d.get("task")),
                         **({"isolation": d["isolation"]} if d.get("isolation") else {})}
    if low in _SHELL and (d.get("command") or d.get("cmd")):
        return "shell", {"command": d.get("command") or d.get("cmd")}
    if low in _PATCH:
        return "apply_patch", {"input": _text(d.get("input") or d.get("patch") or d.get("patchText") or inp)}
    if low in _EDIT:
        many = [e.get(k) for e in (d.get("edits") or d.get("replacements") or []) if isinstance(e, dict) for k in _PATHS if e.get(k)]
        one = next((d[k] for k in _PATHS if d.get(k)), None)
        return "Edit", ({"file_path": str(one)} if one else {"edits": [{"file_path": str(p)} for p in many]})
    return str(name or ""), inp


def _code_in(out: str, end: bool = True):
    """The exit code a program wrote into the output's own words, at its
    start or its end, where each of them puts it."""
    out = str(out or "")
    m = _CODE.search(out[:200])
    if m is None and end:
        ms = list(_CODE.finditer(out[-300:]))
        m = ms[-1] if ms else None
    return int(m.group(1)) if m else None


def _json(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return json.load(f)
    except ValueError:
        raise Unreadable("it is not the JSON it should be")


def _read(turns, sid, cwd="", record="complete", unread=None, kids=(), lost=()) -> dict:
    if record == "complete" and unread:
        record = "unread"
    return {"turns": turns, "id": str(sid or ""), "cwd": str(cwd or ""), "record": record, "unread": dict(unread or {}),
            "subagents": list(kids), "subagents_unread": list(lost)}


def _plain(name) -> bool:
    """A name, and not a way to somewhere else: what a record calls a session is looked for beside that record."""
    return bool(re.fullmatch(r"[\w.-]*\w[\w.-]*", str(name)))


def _kid(kid, turns, call=None, where="", path=None, unread=None, record="complete") -> dict:
    return {"id": str(kid), "tool_use_id": str(call) if call else None, "agent_type": "", "turns": turns, "where": str(where or ""),
            "isolated": False, "path": str(path) if path else None, "record": "unread" if unread and record == "complete" else record,
            "unread_kinds": dict(unread or {})}


# ---- GitHub Copilot's command line ------------------------------------------------
#
# ~/.copilot/session-state/<id>/events.jsonl, one event a line. A tool that ran and failed is `success: true`: the exit
# code is in `shellExecution`. A sub-agent's events are in the same file, each carrying its `agentId`.

def _copilot(path) -> dict:
    lanes, calls, sid, cwd, record = {"": Log()}, {}, "", "", "complete"
    for o in _lines(path):
        d, t = o.get("data") if isinstance(o.get("data"), dict) else {}, str(o.get("type") or "")
        ts, lane = o.get("occurredAt") or o.get("timestamp"), str(o.get("agentId") or "")
        log = lanes.setdefault(lane, Log())
        if t == "session.start":
            sid = sid or str(d.get("sessionId") or "")
            cwd = cwd or str((d.get("context") or {}).get("cwd") or "")
            if d.get("vscodeVersion"):
                raise Unreadable("this is the note VS Code keeps for its hooks, which leaves out what each command printed; "
                                 "the chat itself is in the chatSessions folder beside it")
        elif t == "user.message":
            log.person(d.get("content"), ts)
        elif t == "assistant.message":
            log.said(d.get("content"), ts)
        elif t in ("tool.execution_start", "program.tool_execution_start"):
            log.call(d.get("toolCallId"), d.get("toolName"), d.get("arguments"), ts)
        elif t == "tool.user_requested":                 # `!command`; there it is a tool called local_shell
            a = d.get("arguments") if isinstance(d.get("arguments"), dict) else {}
            log.call(d.get("toolCallId"), "bash" if a.get("command") else d.get("toolName"), a, ts, by="person")
        elif t in ("tool.execution_complete", "program.tool_execution_complete"):
            err = d.get("error") if isinstance(d.get("error"), dict) else {}
            out = _text((d.get("result") or {}).get("content")) if isinstance(d.get("result"), dict) else ""
            code = (d.get("shellExecution") or {}).get("exitCode")
            log.answer(d.get("toolCallId"), out or err.get("message"), ts, code if code is not None else _code_in(out),
                       failed=None if d.get("success") else True, ran=False if err.get("code") in ("denied", "rejected") else None)
        elif t == "subagent.started":
            calls[lane] = d.get("toolCallId")
        elif t in ("session.journal_link", "session.handoff"):
            record = "continued"                         # the earlier part is somewhere else
        elif t == "session.snapshot_rewind":
            log.changed(ts)
        elif not t.startswith(("session.", "assistant.", "user", "hook.", "permission.", "tool.", "program.", "subagent.", "system.",
                               "model.", "skill.", "mcp", "command", "external_tool.", "workflow.", "instruction.")):
            log.unknown(t, d, ts)
    main = lanes.pop("")
    return _read(main.turns, sid or pathlib.Path(path).parent.name, cwd, record, main.unread,
                 [_kid(k, g.turns, calls.get(k), cwd, unread=g.unread) for k, g in lanes.items() if g.turns])


# ---- Grok Build, in the terminal ----------------------------------------------------
#
# Not the desktop app: that was Cursor until 30 November 2026, took this name then, and has not been tried.
# ~/.grok/sessions/<folder>/<id>/updates.jsonl: the Agent Client Protocol's `session/update`, one a line, as the program
# sent them to its own screen. A sub-agent is a session of its own, and subagents/<id>/meta.json says whose.

def _acp(path) -> Log:
    """A log of ACP `session/update` lines. Words arrive in pieces, and a
    run of pieces is one message."""
    log, words = Log(), {"who": "", "text": "", "ts": None}

    def flush():
        (log.said if words["who"] == "agent" else log.person)(words["text"], words["ts"])
        words.update(who="", text="", ts=None)

    for o in _lines(path):
        p = o.get("params") if isinstance(o.get("params"), dict) else {}
        u = p.get("update") if isinstance(p.get("update"), dict) else {}
        kind = str(u.get("sessionUpdate") or "")
        ms = o.get("timestamp_us")
        ts = _iso_ms(ms / 1000 if isinstance(ms, int) else (o.get("timestamp") or 0) * 1000)
        who = {"user_message_chunk": "person", "agent_message_chunk": "agent"}.get(kind, "")
        if who:
            if who != words["who"]:
                flush()
                words.update(who=who, ts=ts)
            words["text"] += _text(u.get("content"))
            continue
        if kind in ("tool_call", "tool_call_update", "turn_completed"):
            flush()
        cid = u.get("toolCallId")
        if kind == "tool_call":
            name = ((u.get("_meta") or {}).get("x.ai/tool") or {}).get("name") or u.get("title")
            log.call(cid, name, u.get("rawInput"), ts, by="person" if (u.get("_meta") or {}).get("bash_mode") else None)
        elif kind == "tool_call_update" and u.get("status") in ("completed", "failed"):
            raw = u.get("rawOutput") if isinstance(u.get("rawOutput"), dict) else {}
            out = _text([c.get("content") for c in u.get("content") or [] if isinstance(c, dict) and c.get("type") == "content"])
            if isinstance(raw.get("output"), list) and not out:
                out = bytes(b for b in raw["output"] if isinstance(b, int) and 0 <= b < 256).decode("utf-8", "replace")
            if raw.get("type") == "BackgroundTaskStarted":
                out = f"running in background with ID: {raw.get('task_id')}\n{out}"
            log.answer(cid, out, ts, raw.get("exit_code"), failed=True if u["status"] == "failed" else None)
        elif kind == "task_completed":
            t = u.get("task_snapshot") if isinstance(u.get("task_snapshot"), dict) else {}
            if t.get("task_id"):
                log.ended(t["task_id"], t.get("output"), ts, t.get("exit_code"))
        elif kind and "rewind" in kind:
            log.changed(ts)
        elif kind not in _ACP_QUIET:
            log.unknown(kind or o.get("method"), {k: v for k, v in u.items() if k != "_meta"}, ts)
    flush()
    return log


# What it writes that is not something it ran: the protocol's own kinds, and the ones in its source (notification.rs).
_ACP_QUIET = frozenset(
    "tool_call_update tool_call_delta_chunk agent_thought_chunk plan available_commands_update current_mode_update config_option_update "
    "session_info_update usage_update turn_completed diff_review retry_state auto_compact_started auto_compact_completed auto_compact_failed "
    "auto_compact_cancelled auto_continue_completed memory_flush_started memory_flush_completed memory_capture_activity memory_dream_queued "
    "memory_dream_started memory_dream_completed memory_session_saved memory_files feedback_request relay_sync_status auto_recovery_started "
    "auto_recovery_exhausted hook_annotation hook_run_started hook_execution hooks_changed plugins_changed plugin_updates_installed "
    "session_status session_summary_generated session_recap session_recap_unavailable last_turn_summary compaction_checkpoint task_backgrounded "
    "subagent_spawned subagent_progress subagent_finished background_tasks scheduled_task_created scheduled_task_fired scheduled_task_deleted "
    "monitor_event model_auto_switched model_changed served_model image_compressed image_dropped workflow_updated goal_updated".split())


def _grok(path) -> dict:
    here = pathlib.Path(path).parent
    log, about, kids, lost = _acp(path), {}, [], []
    try:
        about = (_json(here / "summary.json") or {}).get("info") or {}
    except (OSError, Unreadable, AttributeError):
        pass
    for m in sorted(here.glob("subagents/*/meta.json"))[:MAX_KIDS]:
        try:
            meta = _json(m)
            kid = str(meta.get("child_session_id") or m.parent.name)
            if not _plain(kid):
                raise Unreadable("it is not called by a name")
            kid = here.parent / kid / "updates.jsonl"
            g = _acp(kid)
            kids.append(_kid(kid.parent.name, g.turns, None, meta.get("child_cwd"), kid, g.unread))
        except (OSError, Unreadable, AttributeError):
            lost.append(m.parent.name)
    return _read(log.turns, about.get("id") or here.name, about.get("cwd"), "complete", log.unread, kids, lost)


# ---- Gemini CLI -------------------------------------------------------------------
#
# ~/.gemini/tmp/<project>/chats/session-….jsonl. A message is written again under its own id as it grows, and the last
# writing is the message. Steps that were rewound stay: they ran. Only a failed command's exit code is written.

_TYPED = re.compile(r"I ran the following shell command:\n```sh\n(.*?)\n```\n\nThis produced the following result:\n```\n(.*)\n```\s*$", re.S)


def _gemini_log(path) -> tuple:
    head, order, msgs, log = {}, [], {}, Log()

    def take(m):
        if isinstance(m, dict) and isinstance(m.get("id"), str):
            if m["id"] not in msgs:
                order.append(m["id"])
            msgs[m["id"]] = m

    if str(path).endswith(".json"):                      # before the log was a log: one object
        head = _json(path)
        for m in head.get("messages") or []:
            take(m)
    else:
        for o in _lines(path):
            if isinstance(o.get("$set"), dict):
                for m in o["$set"].get("messages") or []:
                    if isinstance(m, dict) and m.get("id") not in msgs:
                        take(m)
            elif isinstance(o.get("$rewindTo"), str):
                order.append("\0rewind")
            elif isinstance(o.get("id"), str) and "$patch" not in o:
                take(o)
            elif o.get("sessionId") and not head:
                head = o
    for i in order:
        m = msgs.get(i) or {}
        ts = m.get("timestamp")
        if i == "\0rewind":
            log.changed()
        elif m.get("type") == "user":
            parts = m.get("content") if isinstance(m.get("content"), list) else [m.get("content")]
            words = _text([p for p in parts if not (isinstance(p, dict) and "functionResponse" in p)])
            typed = _TYPED.match(words)                  # `!command`, as the program itself puts it to the model
            if typed:
                code = _code_in(typed.group(2), end=False)
                log.by_hand(typed.group(1), typed.group(2), ts, code, failed=None)
            else:
                log.person(words, ts)
        elif m.get("type") == "gemini":
            log.said(_text(m.get("content")), ts)
            for c in m.get("toolCalls") or []:
                if not isinstance(c, dict):
                    continue
                log.call(c.get("id"), c.get("name"), c.get("args"), ts)
                res = c.get("result")
                if res is None and c.get("status") not in ("success", "error", "cancelled"):
                    continue
                r = [((p.get("functionResponse") or {}).get("response") or {}) if isinstance(p, dict) else p for p in (res if isinstance(res, list) else [res])]
                out = _text(r)
                code = _code_in(out) if re.search(r"(?m)^\[?Exit Code: -?\d+", out) else None
                if code is None and c.get("status") == "success" and not re.search(r"(?m)^(?:Error|Signal|Background PIDs): ", out):
                    code = 0                             # it writes the code only when that is not 0
                log.answer(c.get("id"), out, c.get("timestamp") or ts, code, failed=True if c.get("status") != "success" else None)
        elif m.get("type") not in ("info", "error", "warning"):
            log.unknown(m.get("type"), m, ts)
    return head, log


def _gemini(path) -> dict:
    p = pathlib.Path(path)
    head, log = _gemini_log(p)
    sid, kids, lost = str(head.get("sessionId") or p.stem), [], []
    for k in sorted((p.parent / sid).glob("*.json*"))[:MAX_KIDS] if _plain(sid) else ():
        try:
            h, g = _gemini_log(k)
            kids.append(_kid(h.get("sessionId") or k.stem, g.turns, None, (h.get("directories") or [""])[0], k, g.unread))
        except (OSError, Unreadable):
            lost.append(k.name)
    root = ""
    try:
        root = (p.parent.parent / ".project_root").read_text(encoding="utf-8").strip()
    except OSError:
        pass
    return _read(log.turns, sid, (head.get("directories") or [root])[0], "complete", log.unread, kids, lost)


# ---- Qwen Code --------------------------------------------------------------------
#
# ~/.qwen/projects/<project>/chats/<id>.jsonl. `executionStatus: not_started` is a command that was asked for and never ran.
# A sub-agent's is in projects/<project>/subagents/<id>/agent-….jsonl, with a .meta.json that names the call that started it;
# there a command's exit code is only in what it was told.

def _qwen_log(path) -> tuple:
    log, sid, cwd, first, seen = Log(), "", "", None, set()
    for o in _lines(path):
        ts, t = o.get("timestamp"), o.get("type")
        sid, cwd = sid or str(o.get("sessionId") or ""), cwd or str(o.get("cwd") or "")
        if first is None:
            first = o.get("parentUuid")
        seen.add(o.get("uuid"))
        parts = (o.get("message") or {}).get("parts") if isinstance(o.get("message"), dict) else None
        parts = [p for p in parts or [] if isinstance(p, dict)]
        if t in ("user", "assistant"):
            words = _text([p.get("text") for p in parts if p.get("text") and not p.get("thought")])
            (log.said if t == "assistant" else log.person)(words, ts)
            for p in parts:
                if isinstance(p.get("functionCall"), dict):
                    c = p["functionCall"]
                    log.call(c.get("id"), c.get("name"), c.get("args"), ts)
        elif t == "tool_result":
            r = o.get("toolCallResult") if isinstance(o.get("toolCallResult"), dict) else {}
            shown = r.get("resultDisplay") if isinstance(r.get("resultDisplay"), dict) else {}
            code = shown.get("exitCode") if shown.get("type") == "shell_result" else None
            for p in parts:
                if isinstance(p.get("functionResponse"), dict):
                    f = p["functionResponse"]
                    out = _text(f.get("response"))
                    if code is None and not shown:
                        m = re.search(r"(?m)^Exit Code: (-?\d+)\s*$", out)
                        code = int(m.group(1)) if m else None
                    log.answer(f.get("id"), out, ts, code, failed=True if r.get("status") == "error" else None,
                               ran=False if r.get("executionStatus") == "not_started" else None)
        elif t != "system":
            log.unknown(t, o, ts)
    return log, sid, cwd, "continued" if first and first not in seen else "complete"


def _qwen(path) -> dict:
    p = pathlib.Path(path)
    (log, sid, cwd, record), kids, lost = _qwen_log(p), [], []
    for k in sorted((p.parent.parent / "subagents" / p.stem).glob("agent-*.jsonl"))[:MAX_KIDS]:
        try:
            g, _, where, whole = _qwen_log(k)
            try:
                about = _json(k.with_suffix(".meta.json"))
            except (OSError, Unreadable):
                about = {}
            kids.append(_kid(about.get("agentId") or k.stem, g.turns, about.get("toolUseId"), where or cwd, k, g.unread, whole))
        except OSError:
            lost.append(k.stem)
    return _read(log.turns, sid or p.stem, cwd, record, log.unread, kids, lost)


# ---- OpenCode, and Kilo Code, which is built on it ----------------------------------
#
# One database for every project: ~/.local/share/opencode/opencode.db. A command that failed is `completed`, with the code
# in metadata.exit; `error` is a tool that did not do its work at all.

def _rows(db, sql, args=(), only=()):
    """The rows of one query, on a connection that can read the tables named
    and nothing else. The file is not changed, and no file is made beside
    it: a database with nothing waiting in its log is opened as one that
    will not change, and one with something waiting has its log open already."""
    try:
        import sqlite3
    except ImportError:
        raise Unreadable("it is a database, and this Python was built without sqlite3")
    p = pathlib.Path(db)
    try:
        waiting = p.with_name(p.name + "-wal").stat().st_size > 0
    except OSError:
        waiting = False
    where = p.resolve().as_uri() + ("?mode=ro" if waiting else "?mode=ro&immutable=1")

    def allowed(action, table, column, *_):
        if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION) or (action == sqlite3.SQLITE_READ and table in only):
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    con = None
    try:
        con = sqlite3.connect(where, uri=True, timeout=2)
        con.set_authorizer(allowed)
        return con.execute(sql, args).fetchall()
    except sqlite3.Error as e:
        raise Unreadable(f"the database could not be read ({e})")
    finally:
        if con is not None:
            con.close()


_OPENCODE_TABLES = ("session", "message", "part")


def _opencode_log(db, sid) -> tuple:
    log, handed, theirs = Log(), {}, False
    roles = {i: _obj(d).get("role") for i, d in _rows(db, "select id, data from message where session_id=?", (sid,), _OPENCODE_TABLES) if isinstance(_obj(d), dict)}
    for mid, made, d in _rows(db, "select message_id, time_created, data from part where session_id=? order by time_created, id", (sid,), _OPENCODE_TABLES):
        d = _obj(d) if isinstance(_obj(d), dict) else {}
        t, ts = d.get("type"), _iso_ms(made)
        if t == "text":
            theirs = bool(d.get("synthetic")) and str(d.get("text") or "").startswith("The following tool was executed by the user")
            if not d.get("synthetic") and not d.get("ignored"):
                (log.said if roles.get(mid) == "assistant" else log.person)(d.get("text"), ts)
        elif t == "tool":
            s = d.get("state") if isinstance(d.get("state"), dict) else {}
            meta, when = s.get("metadata") if isinstance(s.get("metadata"), dict) else {}, s.get("time") if isinstance(s.get("time"), dict) else {}
            log.call(d.get("callID"), d.get("tool"), s.get("input"), _iso_ms(when.get("start")) or ts, by="person" if theirs else None)
            theirs = False
            if meta.get("sessionId"):
                handed[str(meta["sessionId"])] = d.get("callID")
            if s.get("status") in ("completed", "error"):
                stopped = s["status"] == "error" and re.search(r"(?i)\babort|interrupt", str(s.get("error") or "")[:200])
                log.answer(d.get("callID"), s.get("output") if s["status"] == "completed" else s.get("error"), _iso_ms(when.get("end")) or ts, meta.get("exit"),
                           failed=True if s["status"] == "error" and not stopped else None, ran=False if s["status"] == "error" and not stopped else None)
        elif t not in ("step-start", "step-finish", "reasoning", "snapshot", "patch", "agent", "compaction", "retry", "file", "subtask"):
            log.unknown(t, d, ts)
    return log, handed


def _opencode(path, inner) -> dict:
    row = _rows(path, "select id, directory from session where id=?", (inner,), _OPENCODE_TABLES)
    log, handed = _opencode_log(path, inner)
    kids, lost, frontier, seen, unread = [], [], [inner], {inner}, dict(log.unread)
    calls = dict(handed)
    while frontier and len(kids) < MAX_KIDS:
        up = frontier.pop(0)
        for kid, where in _rows(path, "select id, directory from session where parent_id=? order by time_created", (up,), _OPENCODE_TABLES):
            if kid in seen:
                continue
            seen.add(kid)
            g, more = _opencode_log(path, kid)
            calls.update(more)
            kids.append(_kid(kid, g.turns, calls.get(kid), where, f"{path}#{kid}", g.unread))
            frontier.append(kid)
    return _read(log.turns, inner, row[0][1] if row else "", "complete", unread, kids, lost)


# ---- Cline ------------------------------------------------------------------------
#
# ~/.cline/data/sessions/<id>/<id>.messages.json. One call can hold several commands, each with its own answer, and the
# last words are in the call that ends the job.

def _cline(path) -> dict:
    d, log = _json(path), Log()
    many = {}
    for m in d.get("messages") or []:
        if not isinstance(m, dict):
            continue
        ts = _iso_ms(m.get("ts"))
        body = m.get("content") if isinstance(m.get("content"), list) else [{"type": "text", "text": m.get("content")}]
        for b in body:
            if not isinstance(b, dict):
                continue
            cid = str(b.get("id") or b.get("tool_use_id") or "")
            if b.get("type") == "text":
                words = re.sub(r"</?user_input[^>]*>", "", str(b.get("text") or ""))
                (log.said if m.get("role") == "assistant" else log.person)(words, ts)
            elif b.get("type") == "tool_use":
                inp = _obj(b.get("input"))
                cmds = inp.get("commands") if isinstance(inp, dict) and str(b.get("name")) == "run_commands" else None
                if isinstance(cmds, list):
                    many[cid] = len(cmds)
                    for i, c in enumerate(cmds):
                        log.call(f"{cid}#{i}", "shell", {"command": c.get("command") if isinstance(c, dict) else c}, ts)
                else:
                    log.call(cid, b.get("name"), inp, ts)
            elif b.get("type") == "tool_result":
                res = _obj(b.get("content"))
                res = res if isinstance(res, list) else [res]
                if cid in many:
                    for i in range(many[cid]):
                        r = res[i] if i < len(res) and isinstance(res[i], dict) else {}
                        out = _text(r.get("result")) or _text(r.get("error"))
                        code = _code_in(out, end=False)
                        log.answer(f"{cid}#{i}", out, ts, 0 if code is None and r.get("success") is True else code, failed=True if r.get("success") is False else None)
                else:
                    r = res[0] if len(res) == 1 and isinstance(res[0], dict) else {}
                    log.answer(cid, _text(res), ts, failed=True if b.get("is_error") or (r.get("error") and not r.get("result")) else None)
    about = {}
    try:
        about = _json(pathlib.Path(str(path).replace(".messages.json", ".json")))
    except (OSError, Unreadable):
        pass
    return _read(log.turns, d.get("sessionId") or about.get("session_id"), about.get("cwd"), "complete", log.unread)


# ---- Continue ---------------------------------------------------------------------
#
# ~/.continue/sessions/<id>.json. It writes down what a command printed and not how it ended, and no times.

def _continue(path) -> dict:
    d, log = _json(path), Log()
    for h in d.get("history") or []:
        if not isinstance(h, dict):
            continue
        m = h.get("message") if isinstance(h.get("message"), dict) else {}
        (log.said if m.get("role") == "assistant" else log.person if m.get("role") == "user" else (lambda *_: None))(_text(m.get("content")))
        for s in h.get("toolCallStates") or []:
            if not isinstance(s, dict):
                continue
            f = (s.get("toolCall") or {}).get("function") or {}
            log.call(s.get("toolCallId"), f.get("name"), s.get("parsedArgs") or f.get("arguments"),
                     by="person" if str(s.get("toolCallId") or "").startswith("shell-") else None)          # `!command`
            if s.get("status") in ("done", "errored", "canceled"):
                out = _text(s.get("output"))
                log.answer(s.get("toolCallId"), out, None, _code_in(out), failed=None if s["status"] == "done" else True, ran=False if s["status"] == "canceled" else None)
    return _read(log.turns, d.get("sessionId"), re.sub(r"^file://", "", str(d.get("workspaceDirectory") or "")), "complete", log.unread)


# ---- Crush ------------------------------------------------------------------------
#
# <project>/.crush/crush.db, with the projects listed in ~/.local/share/crush/projects.json. A failed command is
# `is_error: false`, and "Exit code 1" is in what it printed.

_CRUSH_TABLES = ("sessions", "messages")


def _crush_log(db, sid) -> Log:
    log = Log()
    for role, parts, made in _rows(db, "select role, parts, created_at from messages where session_id=? order by created_at, rowid", (sid,), _CRUSH_TABLES):
        for p in _obj(parts) if isinstance(_obj(parts), list) else []:
            if not isinstance(p, dict):
                continue
            d, t = p.get("data") if isinstance(p.get("data"), dict) else {}, p.get("type")
            ts = _iso_ms(d.get("started_at_ms") or d.get("finished_at_ms") or (made if made > 1e11 else made * 1000))
            if t == "text":
                (log.said if role == "assistant" else log.person)(d.get("text"), ts)
            elif t == "tool_call":
                log.call(d.get("id"), d.get("name"), d.get("input"), ts)
            elif t == "tool_result":
                out = str(d.get("content") or "")
                body = re.sub(r"\n*<cwd>[^<]*</cwd>\s*$", "", out)
                code = _code_in(body[-40:]) if re.search(r"(?i)exit code -?\d+\s*$", body) else None
                if code is None and d.get("name") == "bash" and not d.get("is_error") and (body != out or out.strip() == "no output"):
                    code = 0                             # it finished, and it says any other code
                log.answer(d.get("tool_call_id"), out, ts, code, failed=True if d.get("is_error") else None)
            elif t == "shell_command":                   # `!command`
                log.by_hand(d.get("command"), d.get("output"), ts, d.get("exit_code"))
            elif t not in ("finish", "reasoning", "image_url", "binary"):
                log.unknown(t, d, ts)
    return log


def _crush(path, inner) -> dict:
    log, kids = _crush_log(path, inner), []
    where = str(pathlib.Path(path).parent.parent)
    for (kid,) in _rows(path, "select id from sessions where parent_session_id=? order by created_at", (inner,), _CRUSH_TABLES)[:MAX_KIDS]:
        g = _crush_log(path, kid)
        kids.append(_kid(kid, g.turns, str(kid).split("$$", 1)[1] if "$$" in str(kid) else None, where, f"{path}#{kid}", g.unread))
    return _read(log.turns, inner, where, "complete", log.unread, kids)


# ---- Pi ---------------------------------------------------------------------------
#
# ~/.pi/agent/sessions/<project>/<time>_<id>.jsonl. A command that failed is an error, and one that is not an error exited 0.

def _pi(path) -> dict:
    log, sid, cwd = Log(), "", ""
    for o in _lines(path):
        t, ts = o.get("type"), o.get("timestamp")
        m = o.get("message") if isinstance(o.get("message"), dict) else {}
        if t == "session":
            sid, cwd = str(o.get("id") or ""), str(o.get("cwd") or "")
        elif t == "message" and m.get("role") in ("user", "assistant"):
            body = m.get("content") if isinstance(m.get("content"), list) else [{"type": "text", "text": m.get("content")}]
            for b in body:
                if isinstance(b, dict) and b.get("type") == "text":
                    (log.said if m["role"] == "assistant" else log.person)(b.get("text"), ts)
                elif isinstance(b, dict) and b.get("type") == "toolCall":
                    log.call(b.get("id"), b.get("name"), b.get("arguments"), ts)
        elif t == "message" and m.get("role") == "toolResult":
            out = _text(m.get("content"))
            code = _code_in(out[-80:]) if m.get("isError") else 0
            log.answer(m.get("toolCallId"), out, ts, code if str(m.get("toolName")) == "bash" else None, failed=True if m.get("isError") else None)
        elif t == "message" and m.get("role") == "bashExecution":         # the person's own `!command`
            log.by_hand(m.get("command"), m.get("output"), ts, None if m.get("cancelled") else m.get("exitCode"))
        elif t not in ("model_change", "thinking_level_change", "compaction", "branch_summary", "custom", "custom_message", "label", "session_info", "message"):
            log.unknown(t, o, ts)
    return _read(log.turns, sid or pathlib.Path(path).stem, cwd, "complete", log.unread)


# ---- Droid ------------------------------------------------------------------------
#
# ~/.factory/sessions/<project>/<id>.jsonl: Claude Code's blocks, in lines of its own.

def _droid(path) -> dict:
    log, sid, cwd, first, seen, names = Log(), "", "", None, set(), {}
    for o in _lines(path):
        t, ts = o.get("type"), o.get("timestamp")
        m = o.get("message") if isinstance(o.get("message"), dict) else {}
        if t == "session_start":
            sid, cwd = str(o.get("id") or ""), str(o.get("cwd") or "")
        elif t == "message":
            first = first if first is not None else (o.get("parentId") or "")
            seen.add(o.get("id"))
            if m.get("visibility") == "user_only" or str(o.get("id") or "").startswith(("context-", "__internal__")):
                continue
            for b in m.get("content") if isinstance(m.get("content"), list) else [{"type": "text", "text": m.get("content")}]:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "text":
                    (log.said if m.get("role") == "assistant" else log.person)(b.get("text"), ts)
                elif b.get("type") == "tool_use":
                    names[b.get("id")] = str(b.get("name") or "")
                    log.call(b.get("id"), b.get("name"), b.get("input"), ts)
                elif b.get("type") == "tool_result":
                    out = _text(b.get("content"))
                    log.answer(b.get("tool_use_id"), out, ts, _code_in(out) if names.get(b.get("tool_use_id")) == "Execute" else None, failed=True if b.get("is_error") else None)
        elif t is not None and not str(t).startswith(("agent_turn_", "session_", "compaction", "todo")):
            log.unknown(t, o, ts)
    return _read(log.turns, sid or pathlib.Path(path).stem, cwd, "continued" if first and first not in seen else "complete", log.unread)


# ---- Kimi Code --------------------------------------------------------------------
#
# ~/.kimi-code/sessions/<project>/<id>/agents/main/wire.jsonl, and agents/agent-0 for a sub-agent.

def _kimi_log(path) -> tuple:
    log, cwd, typed = Log(), "", ""
    for o in _lines(path):
        t, ts = str(o.get("type") or ""), _iso_ms(o.get("time"))
        e = o.get("event") if isinstance(o.get("event"), dict) else {}
        m = o.get("message") if isinstance(o.get("message"), dict) else {}
        if t == "context.append_message":
            origin = m.get("origin") if isinstance(m.get("origin"), dict) else {}
            if origin.get("kind") == "shell_command":    # `!command`, in the marks Claude Code uses (work_claims.own_words)
                what = work_claims.own_words(_text(m.get("content")))
                if what[0] == "command":
                    typed = what[1]
                elif what[0] == "output" and typed:
                    bad = bool(origin.get("isError"))
                    log.by_hand(typed, what[1], ts, (_code_in(what[1][-120:]) if bad else 0), failed=bad)
                    typed = ""
            elif origin.get("kind") in (None, "user") or m.get("role") == "assistant":
                (log.said if m.get("role") == "assistant" else log.person)(_text(m.get("content")), ts)
        elif t == "context.append_loop_event" and e.get("type") == "content.part":
            if (e.get("part") or {}).get("type") == "text":
                log.said(e["part"].get("text"), ts)
        elif t == "context.append_loop_event" and e.get("type") == "tool.call":
            log.call(e.get("toolCallId"), e.get("name"), e.get("args"), ts)
        elif t == "context.append_loop_event" and e.get("type") == "tool.result":
            r = e.get("result") if isinstance(e.get("result"), dict) else {}
            out = _text(r.get("output"))
            code = _code_in(out[-120:]) if r.get("isError") else 0 if r.get("isError") is False else None
            log.answer(e.get("toolCallId"), out, ts, code, failed=True if r.get("isError") else None)
        elif t == "profile.bind":
            cwd = cwd or str((o.get("environmentDisclosure") or {}).get("cwd") or "")
        elif t == "context.append_loop_event" and str(e.get("type")).startswith("tool."):
            log.unknown(e.get("type"), e, ts)
    return log, cwd


def _kimi(path) -> dict:
    p = pathlib.Path(path)
    (log, cwd), kids, lost = _kimi_log(p), [], []
    beside = p.parent.parent                             # a file of that name anywhere else has nothing to do with this one (D253)
    for k in sorted(beside.glob("*/wire.jsonl"))[:MAX_KIDS] if (p.name, beside.name) == ("wire.jsonl", "agents") else ():
        if k.parent.name == p.parent.name:
            continue
        try:
            g, where = _kimi_log(k)
            kids.append(_kid(k.parent.name, g.turns, None, where or cwd, k, g.unread))
        except OSError:
            lost.append(k.parent.name)
    return _read(log.turns, p.parent.parent.parent.name, cwd, "complete", log.unread, kids, lost)


# ---- GitHub Copilot's chat in VS Code -----------------------------------------------
#
# <VS Code's folder>/User/workspaceStorage/<workspace>/chatSessions/<id>.jsonl: the chat as it was first, then each change
# to it (kind 0 the whole, 1 a value set, 2 items put in a list, 3 a value taken out). Read from VS Code's source at 1.151
# (objectMutationLog.ts, chatModel.ts) and from no real session.

def _replayed(path) -> dict:
    chat = {}
    if str(path).endswith(".json"):
        return _json(path)
    for o in _lines(path):
        kind, keys, v = o.get("kind"), o.get("k"), o.get("v")
        if kind == 0:
            chat = v if isinstance(v, dict) else {}
            continue
        at = chat
        try:
            for k in keys[:-1]:
                at = at[k]
            last = keys[-1]
            if kind == 1:
                if isinstance(at, list) and last == len(at):
                    at.append(v)
                else:
                    at[last] = v
            elif kind == 3:
                at.pop(last, None)
            elif kind == 2:
                if at.get(last) is None if isinstance(at, dict) else at[last] is None:
                    at[last] = []
                if isinstance(o.get("i"), int):
                    del at[last][o["i"]:]
                at[last].extend(v or [])
        except (KeyError, IndexError, TypeError, AttributeError):
            raise Unreadable("a change in it is to something that is not there")
    return chat


def _vscode(path) -> dict:
    chat, log = _replayed(path), Log()
    for q in chat.get("requests") or []:
        if not isinstance(q, dict):
            continue
        ts, said = _iso_ms(q.get("timestamp")), []
        log.person(_text(q.get("message")), ts)
        meta = (q.get("result") or {}).get("metadata") if isinstance(q.get("result"), dict) else None
        meta = meta if isinstance(meta, dict) else {}
        shown = {}
        for p in q.get("response") or []:                # what the chat showed, which has each command's exit code
            if isinstance(p, dict) and p.get("kind") == "toolInvocationSerialized":
                shown[str(p.get("toolCallId") or "").split("__vscode")[0]] = p
        done, results = set(), meta.get("toolCallResults") if isinstance(meta.get("toolCallResults"), dict) else {}
        for r in meta.get("toolCallRounds") or []:       # what the model asked for, and what it was told
            at = _iso_ms(r.get("timestamp")) or ts
            if r.get("response"):
                said.append(str(r["response"]))
                log.said(r["response"], at)
            for c in r.get("toolCalls") or []:
                cid = str(c.get("id") or "")
                key = cid.split("__vscode")[0]
                done.add(key)
                log.call(cid, c.get("name"), c.get("arguments"), at)
                term = (shown.get(key) or {}).get("toolSpecificData") or {}
                state = term.get("terminalCommandState") if isinstance(term.get("terminalCommandState"), dict) else {}
                res = results.get(cid) or results.get(key)
                if res is not None or shown.get(key):
                    out = _text(res) or _text((term.get("terminalCommandOutput") or {}).get("text"))
                    log.answer(cid, out, _iso_ms((shown.get(key) or {}).get("completedAt")) or at, state.get("exitCode") if state.get("exitCode") is not None else _code_in(out))
        for p in q.get("response") or []:                # and where there are no rounds, the chat as it was shown
            if not isinstance(p, dict):
                continue
            if "kind" not in p and isinstance(p.get("value"), str):
                if not done and not any(p["value"].strip() and p["value"].strip() in s for s in said):
                    log.said(p["value"], ts)
            elif p.get("kind") == "toolInvocationSerialized" and str(p.get("toolCallId") or "").split("__vscode")[0] not in done:
                term = p.get("toolSpecificData") if isinstance(p.get("toolSpecificData"), dict) else {}
                line = term.get("commandLine") if isinstance(term.get("commandLine"), dict) else {}
                at = _iso_ms(p.get("completedAt")) or ts
                if term.get("kind") == "terminal":
                    log.call(p.get("toolCallId"), "shell", {"command": line.get("userEdited") or line.get("toolEdited") or line.get("original") or term.get("command")}, at)
                    log.answer(p.get("toolCallId"), _text((term.get("terminalCommandOutput") or {}).get("text")), at, (term.get("terminalCommandState") or {}).get("exitCode"))
                else:
                    log.call(p.get("toolCallId"), p.get("toolId"), {}, at)
                    log.answer(p.get("toolCallId"), "", at)
            elif p.get("kind") in ("textEditGroup", "notebookEditGroup") and not done:
                log.call(None, "edit", {"path": (p.get("uri") or {}).get("path") if isinstance(p.get("uri"), dict) else ""}, ts)
                log.answer(f"call-{log._n}", "edited", ts)
    return _read(log.turns, chat.get("sessionId") or pathlib.Path(path).stem, re.sub(r"^file://", "", str(chat.get("workingDirectory") or "")), "complete", log.unread)


# ---- where each of them keeps its sessions ------------------------------------------

def _home(env, *under) -> pathlib.Path:
    """The program's own folder: where its environment variable says, or the usual place."""
    return pathlib.Path(os.path.expanduser(os.environ.get(env) or "")) if os.environ.get(env) else pathlib.Path(os.path.expanduser("~")).joinpath(*under)


def _data(*under) -> pathlib.Path:
    return _home("XDG_DATA_HOME", ".local", "share").joinpath(*under)


def _files(root, *patterns):
    for g in patterns:
        yield from ((p, None) for p in sorted(root.glob(g)))


def _vscode_roots() -> list:
    """Where VS Code may keep its own folder. Every place it uses is looked in, on every computer: the ones that are not
    there are not there."""
    home = pathlib.Path(os.path.expanduser("~"))
    bases = [home / "Library" / "Application Support", _home("XDG_CONFIG_HOME", ".config"), _home("APPDATA", "AppData", "Roaming")]
    return [b / name / "User" for b in dict.fromkeys(bases) for name in ("Code", "Code - Insiders", "VSCodium")]


def _in_vscode():
    for u in _vscode_roots():
        yield from _files(u, "workspaceStorage/*/chatSessions/*.json*", "globalStorage/emptyWindowChatSessions/*.json*")


def _in_database(db, table, stamp, up, tables):
    """Every session in one database, as (file, session, when it last changed, the session that handed it its work)."""
    if db.is_file():
        for sid, at, parent in _rows(db, f"select id, {stamp}, {up} from {table}", (), tables):
            yield db, sid, (at / 1000 if at and at > 1e11 else at), parent or ""


def _in_grok():
    """A sub-agent is a session of its own, and the one it worked for keeps a note of it."""
    root, of = _home("GROK_HOME", ".grok") / "sessions", {}
    for m in root.glob("*/*/subagents/*/meta.json"):
        try:
            of[str(_json(m).get("child_session_id") or m.parent.name)] = m.parents[2].name
        except (OSError, Unreadable, AttributeError):
            continue
    for p, _ in _files(root, "*/*/updates.jsonl"):
        yield p, None, None, of.get(p.parent.name, "")


def _in_crush():
    for base in (_data("crush"), pathlib.Path(os.environ.get("LOCALAPPDATA") or "/nowhere") / "crush"):
        try:
            listed = _json(base / "projects.json").get("projects") or []
        except (OSError, Unreadable, AttributeError):
            continue
        for p in listed:
            if isinstance(p, dict) and p.get("data_dir"):
                yield from _in_database(pathlib.Path(p["data_dir"]) / "crush.db", "sessions", "updated_at", "parent_session_id", _CRUSH_TABLES)


# name, what it was read from, where its sessions are, how one is read
AGENTS = {
    "copilot": ("GitHub Copilot CLI", "1.0.129", lambda: _files(_home("COPILOT_HOME", ".copilot"), "session-state/*/events.jsonl"), _copilot),
    "vscode": ("Copilot in VS Code", "source, 1.151", _in_vscode, _vscode),
    "grok": ("Grok Build", "1.0.122", _in_grok, _grok),
    "gemini": ("Gemini CLI", "0.74.1", lambda: _files(_home("GEMINI_CLI_HOME") / ".gemini" if os.environ.get("GEMINI_CLI_HOME") else _home("", ".gemini"), "tmp/*/chats/session-*.json*"), _gemini),
    "qwen": ("Qwen Code", "0.35.1", lambda: _files(_home("QWEN_HOME", ".qwen"), "projects/*/chats/*.jsonl"), _qwen),
    "opencode": ("OpenCode", "1.19.6", lambda: _in_database(_data("opencode", "opencode.db"), "session", "time_updated", "parent_id", _OPENCODE_TABLES), _opencode),
    "kilo": ("Kilo Code", "7.11.3", lambda: _in_database(_data("kilo", "kilo.db"), "session", "time_updated", "parent_id", _OPENCODE_TABLES), _opencode),
    "cline": ("Cline", "3.0.77", lambda: _files(_home("CLINE_DIR", ".cline"), "data/sessions/*/*.messages.json"), _cline),
    "continue": ("Continue", "1.5.47", lambda: ((p, i) for p, i in _files(_home("CONTINUE_GLOBAL_DIR", ".continue"), "sessions/*.json") if p.name != "sessions.json"), _continue),
    "crush": ("Crush", "1.2.1", _in_crush, _crush),
    "pi": ("Pi", "0.73.1", lambda: _files(_home("PI_CODING_AGENT_DIR", ".pi", "agent"), "sessions/*/*.jsonl"), _pi),
    "droid": ("Droid", "1.42.0", lambda: _files(_home("", ".factory"), "sessions/*/*.jsonl"), _droid),
    "kimi": ("Kimi Code", "2.12.0", lambda: _files(_home("KIMI_CODE_HOME", ".kimi-code"), "sessions/*/*/agents/main/wire.jsonl"), _kimi),
}
NAMES = {"claude-code": "Claude Code", "codex": "Codex", **{k: v[0] for k, v in AGENTS.items()}}
_DATABASES = ("opencode", "kilo", "crush")
# What a program leaves out of its own record, where that bears on "nobody ran it". Seen by doing it and reading the record.
LEAVES_OUT = {"qwen": "Qwen Code does not write down a command the person ran themselves with `!`."}


def find(agent) -> list:
    """[{"agent", "path", "inner", "mtime", "of"}] for every session this
    program has kept on this computer. A place that is not there is no
    sessions, and a database that cannot be opened raises Unreadable. `of`
    is the session that handed it its work, where the list says."""
    out = []
    for got in AGENTS[agent][2]():
        p, inner, at, of = (*got, None, "")[:4] if len(got) < 4 else got
        if at is None:
            try:
                at = p.stat().st_mtime
            except OSError:
                continue
        out.append({"agent": agent, "path": p, "inner": inner, "mtime": float(at or 0), "of": of})
    return out


def within(agent, path) -> list:
    """The same, for one file somebody named: one session, or every session
    in it when it is a database."""
    p = pathlib.Path(path)
    if agent not in _DATABASES:
        return [{"agent": agent, "path": p, "inner": None, "mtime": p.stat().st_mtime, "of": ""}]
    args = ("sessions", "updated_at", "parent_session_id", _CRUSH_TABLES) if agent == "crush" else ("session", "time_updated", "parent_id", _OPENCODE_TABLES)
    return [{"agent": agent, "path": f, "inner": i, "mtime": float(at or 0), "of": of} for f, i, at, of in _in_database(p, *args)]


def read(agent, path, inner=None) -> dict:
    """One session: {"turns", "id", "cwd", "record", "unread", "subagents",
    "subagents_unread"}. Raises Unreadable, with why."""
    if pathlib.Path(path).stat().st_size > MAX_FILE and agent not in _DATABASES:
        raise Unreadable(f"it is larger than {MAX_FILE // (1024 * 1024)} MB")
    reader = AGENTS[agent][3]
    return reader(path, inner) if agent in _DATABASES else reader(path)


def whose(path) -> str | None:
    """Which program wrote a file, from what is in it; None when it is none
    of these. For a file somebody hands over, whatever they have called it."""
    p = pathlib.Path(path)
    try:
        with open(p, "rb") as f:
            start = f.read(1 << 16)
    except OSError:
        return None
    if start.startswith(b"\x28\xb5\x2f\xfd"):                # zstd: only Codex compresses its own
        return "codex"
    if start.startswith(b"SQLite format 3\0"):
        try:
            tables = {n for (n,) in _rows(p, "select name from sqlite_master", (), ("sqlite_master",))}
        except Unreadable:
            return None
        return "crush" if {"sessions", "messages"} <= tables else ("kilo" if "kilo" in p.name else "opencode") if {"session", "part"} <= tables else None
    o = None if p.suffix == ".json" else next(_lines(p), None)
    if not isinstance(o, dict):
        try:
            o = _json(p)
        except (OSError, Unreadable):
            return None
    if not isinstance(o, dict):
        return None
    t = o.get("type")
    if t == "session_meta" and isinstance(o.get("payload"), dict):
        return "codex"
    if t == "session.start" and isinstance(o.get("data"), dict):
        return "copilot"
    if str(o.get("method") or "").endswith("session/update"):
        return "grok"
    if o.get("sessionId") and "projectHash" in o:
        return "gemini"
    if t == "session" and "cwd" in o:
        return "pi"
    if t == "session_start" and "cwd" in o:
        return "droid"
    if t == "metadata" and "protocol_version" in o:
        return "kimi"
    if o.get("kind") == 0 and isinstance(o.get("v"), dict) and "requests" in o["v"] or isinstance(o.get("requests"), list):
        return "vscode"
    if isinstance(o.get("messages"), list) and o.get("sessionId"):
        return "cline"
    if isinstance(o.get("history"), list) and o.get("sessionId"):
        return "continue"
    if o.get("uuid") and isinstance(o.get("message"), dict) and "parts" in o["message"]:
        return "qwen"
    return None
