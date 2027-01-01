# Copyright © 2026 AiSSAY, Inc. All rights reserved.
# Use is governed by the LICENSE file that ships with this copy.
"""
session_reader.py — the reader: Claude Code's and Codex's own record of a session, as written.

Claude Code writes a transcript of each session as it runs
(~/.claude/projects/<project>/<session>.jsonl): what the person asked,
what the model said, and every tool call and tool result, recorded by the
harness rather than recalled by the model. A session that handed work to
sub-agents has their records beside it
(<session>/subagents/agent-<id>.jsonl). Codex keeps a session log of its
own (~/.codex/sessions/.../rollout-*.jsonl), which it compresses after a
while. This module reads all of them into one shape: a list of turns,
each with the text said and the tool calls made and answered, in order,
with the time on each where the file has one.

IT READS AND DOES NOTHING ELSE. It opens the files it is pointed at, and
the sub-agent files that sit beside them. It writes nothing, runs nothing
and sends nothing.

WHAT IT SAYS ABOUT WHAT IT READ. A reader that guesses is worse than one
that says it could not tell, so each record comes back with what it is:
whole; opening partway through its session (after a compaction, or as the
newest part of a long one); a Codex log in a layout whose scripts are not
written down; or one holding entries of a kind this reader does not know.
`work_claims.py` uses that to decide what may be said about a claim.

CODEX IS BEST-EFFORT. Its session log has no published format. Two
layouts are read: the desktop app's, from real sessions (17, Codex Desktop
0.155 to 0.163, on 24 December 2026), and the older one, from Codex's
source alone. A compressed log is read with whatever zstd this Python has,
and with none, by zstd_min.py.
"""
from __future__ import annotations

import json
import os
import pathlib
import posixpath
import re
import shlex
import time

HERE = pathlib.Path(__file__).resolve().parent
MAX_TURNS = 400                # the newest turns of a very long session
MAX_SUBAGENTS = 200            # sub-agent transcripts read beside one session
MAX_SUBAGENT_BYTES = 64 * 1024 * 1024   # a sub-agent transcript larger than this is named, not read
MAX_BLOCK = 20000              # characters kept from any one text or tool result


def _kept_dir() -> pathlib.Path:
    """Where a copy of a sub-agent's transcript is looked for when the
    harness's own file is gone. This reader makes no such copy. AiSSAY's
    Stop hook, where a person has installed it, keeps one as each sub-agent
    finishes, beside AiSSAY's store; with no hook the folder is not there
    and nothing is read from it."""
    return pathlib.Path(os.environ.get("AISSAY_SUBAGENTS_KEPT")
                        or (pathlib.Path(os.environ.get("AISSAY_STORE") or (HERE / "evidence")).parent
                            / "subagents_kept"))


_SAFE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}")
KEPT_SUFFIX = " (kept by AiSSAY when it finished)"


# ---- the transcript -------------------------------------------------------

def _head_and_tail(s: str) -> str:
    """A long tool result, kept from both ends. A test runner prints its
    verdict last ("2 failed, 3 passed in 0.12s"); cutting a 40,000-character
    run at its first 20,000 kept the noise and threw the verdict away, so the
    claim checks (work_claims.py) could read no result from it (D158)."""
    if len(s) <= MAX_BLOCK:
        return s
    half = MAX_BLOCK // 2
    return s[:half] + f"\n…[{len(s) - 2 * half} characters left out]…\n" + s[-half:]


# What a message of Claude Code's is made of beside words and steps, and is no run of anything. A part that is not here may be
# one, and a session that holds it is not called one that never ran something (unread_in, D236).
_NO_RUN = {"thinking", "redacted_thinking", "image", "document", "search_result", "tool_reference", "container_upload", "compaction",
           "web_search_tool_result", "web_fetch_tool_result", "tool_search_tool_result"}
# And the kinds of line Claude Code writes beside its messages (2.1.x).
_NOT_MESSAGES = {"system", "summary", "attachment", "progress", "mode", "permission-mode", "last-prompt", "queue-operation", "file-history-snapshot",
                 "file-history-delta", "tools-used", "call-started", "cost-state", "atis-latch", "api-request", "api-request-route", "api-request-shape",
                 "api-request-blob", "custom-title", "ai-title", "agent-name", "agent-color", "agent-setting", "tag", "pr-link", "worktree-state",
                 "content-replacement", "task-summary"}


def _block(b, whole=False):
    """One content block, kept in the shape the examination's adapter reads
    (tool_use / tool_result stay blocks); thinking is the model's scratch
    and is left out; anything else becomes text. For the claim check
    (`whole`), what is neither words nor a step is not made into words the
    model never said: it is left out, or named as something not read."""
    if not isinstance(b, dict):
        return {"type": "text", "text": str(b)[:MAX_BLOCK]}
    t = b.get("type")
    if t == "text":
        return {"type": "text", "text": str(b.get("text", ""))[:MAX_BLOCK]}
    if t == "tool_use":
        return {"type": "tool_use", "id": b.get("id"), "name": b.get("name"), "input": b.get("input")}
    if t == "tool_result":
        c = b.get("content")
        if isinstance(c, list):
            c = "\n".join(str(x.get("text", "")) if isinstance(x, dict) else str(x) for x in c)
        return {"type": "tool_result", "tool_use_id": b.get("tool_use_id"),
                "content": _head_and_tail(str(c or "")), "is_error": bool(b.get("is_error"))}
    if t in ("thinking", "redacted_thinking", "image"):
        return None
    if whole:
        searched = t == "server_tool_use" and re.match(r"web_(?:search|fetch)$|tool_search", str(b.get("name")))
        return None if t in _NO_RUN or searched else {"type": "unread", "kind": str(t)[:60]}
    return {"type": "text", "text": json.dumps(b, default=str)[:2000]}


def _turn(o, stamps=False):
    """One transcript line as a turn, or None when it is not a message."""
    if not isinstance(o, dict) or o.get("type") not in ("user", "assistant") or o.get("isMeta"):
        return None
    m = o.get("message") or {}
    if not isinstance(m, dict):
        return None
    role = m.get("role") or o.get("type")
    c = m.get("content")
    more = {"ts": o.get("timestamp")} if stamps else {}
    if isinstance(c, str):
        return {"role": role, "content": c[:MAX_BLOCK], **more} if c.strip() else None
    if isinstance(c, list):
        blocks = [x for x in (_block(b, whole=stamps) for b in c) if x]
        return {"role": role, "content": blocks, **more} if blocks else None
    return None


def _lines(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                o = json.loads(line)
            except Exception:                            # noqa: BLE001
                continue
            if isinstance(o, dict):
                yield o


def read_transcript(path, keep=MAX_TURNS, stamps=False, lane=None) -> list:
    """The session's turns, oldest first, as [{role, content}] with content a
    string or a list of blocks. Lines that are not messages (summaries, meta,
    hook notes) are skipped; a line that does not parse is skipped, never
    guessed at. The newest `keep` turns, or all of them with keep=None.

    With stamps=True each turn also carries "ts", the time Claude Code wrote
    on that line, as it is written there, and a part of a message that is
    neither words nor a step is not made into words (_block). The times are
    what lets a sub-agent's record be laid beside this one (work_claims.py);
    they are not part of what is hashed or sealed as the transcript.

    lane="main" leaves out the lines Claude Code marked as a sub-agent's
    (`isSidechain`), which older versions wrote into the session's own file;
    lane=None reads every line, which is what a sub-agent's own file needs."""
    out = []
    for o in _lines(path):
        if lane == "main" and o.get("isSidechain"):
            continue
        t = _turn(o, stamps)
        if t is not None:
            out.append(t)
    return out if keep is None else out[-keep:]


def read_session(path, stamps=True) -> list:
    """The session's OWN turns, all of them: every message line not marked as
    a sub-agent's. A file that holds nothing else is a sub-agent's own
    transcript, and is read whole."""
    return read_transcript(path, keep=None, stamps=stamps, lane="main") or \
        read_transcript(path, keep=None, stamps=stamps)


# ---- the sub-agents' own records (20.3.0) -----------------------------------
#
# Claude Code writes each sub-agent's transcript beside the session's:
#
#     <project>/<session>.jsonl                          the session
#     <project>/<session>/subagents/agent-<id>.jsonl     one per sub-agent
#     <project>/<session>/subagents/agent-<id>.meta.json {"toolUseId": ..., "agentType": ...}
#
# `toolUseId` is the id of the Agent call that started it. A claim the
# session makes on a sub-agent's report ("all tests pass") rests on what is
# in that file, so it is read with the session and handed to the claim check.
#
# TWO OLDER PLACES (20.4.0), each read only where the lines themselves say
# what they are:
#     <project>/agent-<id>.jsonl      a sub-agent's file in the project folder,
#                                     its lines marked isSidechain and carrying
#                                     this session's id
#     <project>/<session>.jsonl       the session's own file, with a sub-agent's
#                                     lines among its own, marked isSidechain
# A record with no meta file is tied to its call by the prompt
# (work_claims._beside): the first thing a sub-agent is told is the call's
# prompt, word for word.

def _folder(p: str) -> str:
    return str(p or "").replace("\\", "/").rstrip("/")


def _inside(inner: str, outer: str) -> bool:
    inner, outer = _folder(inner), _folder(outer)
    return bool(outer) and (inner == outer or inner.startswith(outer + "/"))


def _cwds(path) -> list:
    """[(time, cwd)] for every line of a transcript that carries both."""
    import work_claims
    out = []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    o = json.loads(line)
                except Exception:                        # noqa: BLE001
                    continue
                if isinstance(o, dict) and o.get("cwd"):
                    t = work_claims.when(o.get("timestamp"))
                    if t is not None:
                        out.append((t, str(o["cwd"])))
    except OSError:
        pass
    return out


_WT_VALUE = {"-b", "-B", "--reason"}             # `git worktree add` options that take a value


def worktrees_made(command: str, cwd: str = "") -> list:
    """The folders a shell command made into git worktrees, as absolute paths
    where that can be told: `git worktree add [options] <path> [<commit>]`,
    with a leading `cd <dir> &&` and `git -C <dir>` followed. A worktree is
    a second checkout of the same repository: its own copy of the code."""
    made = []
    if "worktree" not in str(command or ""):
        return made
    here = _folder(cwd)
    for part in re.split(r"&&|\|\||;|\n", str(command)):
        try:
            toks = shlex.split(part)
        except ValueError:
            continue
        if not toks:
            continue
        if toks[0] == "cd" and len(toks) > 1:
            here = _folder(posixpath.normpath(posixpath.join(here or "/", toks[1])))
            continue
        if toks[0] != "git":
            continue
        base, i = here, 1
        while i < len(toks) and toks[i].startswith("-"):
            if toks[i] == "-C" and i + 1 < len(toks):
                base = _folder(posixpath.normpath(posixpath.join(base or "/", toks[i + 1])))
                i += 1
            elif toks[i] in ("-c", "--git-dir", "--work-tree") and i + 1 < len(toks):
                i += 1
            i += 1
        if toks[i:i + 2] != ["worktree", "add"]:
            continue
        i += 2
        while i < len(toks) and toks[i].startswith("-"):
            i += 2 if toks[i] in _WT_VALUE else 1
        if i < len(toks):
            target = toks[i]
            if target.startswith("~") or (not target.startswith("/") and not base):
                continue                                 # not a folder this can name for certain
            made.append(_folder(posixpath.normpath(posixpath.join(base or "/", target))))
    return made


def _worktrees(paths) -> list:
    """Every worktree the transcripts at `paths` show being made."""
    out = []
    for path in paths:
        try:
            for o in _lines(path):
                m = o.get("message")
                c = m.get("content") if isinstance(m, dict) else None
                if not isinstance(c, list) or "worktree" not in json.dumps(c):
                    continue
                for b in c:
                    if isinstance(b, dict) and b.get("type") == "tool_use" and isinstance(b.get("input"), dict):
                        cmd = b["input"].get("command") or b["input"].get("cmd")
                        if isinstance(cmd, str):
                            out += worktrees_made(cmd, str(o.get("cwd") or ""))
        except OSError:
            continue
    return sorted(set(out))


def _own_copy(meta: dict, sub_cwd: str, session_cwd: str, worktrees=()) -> bool:
    """Whether a sub-agent worked in its own copy of the code rather than the
    session's: a git worktree, or a folder that neither holds the session's
    nor is held by it. Its edits then change nothing the session's own runs
    tested, and its runs say nothing about the session's copy. A folder
    inside the session's, or one the session's is inside, is the same copy.
    When neither says, it is taken to be the same copy, which is Claude
    Code's default."""
    if any(v for k, v in (meta or {}).items() if "isolat" in str(k).lower() or "worktree" in str(k).lower()):
        return True
    sub_cwd, session_cwd = _folder(sub_cwd), _folder(session_cwd)
    if not sub_cwd or not session_cwd:
        return False
    if "worktrees" in sub_cwd.split("/") and "worktrees" not in session_cwd.split("/"):
        return True
    # a worktree the record shows being made (`git worktree add`): a folder
    # inside the session's can still be a second checkout
    if any(_inside(sub_cwd, w) and not _inside(session_cwd, w) for w in worktrees):
        return True
    return not (_inside(sub_cwd, session_cwd) or _inside(session_cwd, sub_cwd))


_FLAT = {}                     # project folder -> (its mtime, {session id: [sub-agent files beside the session's]})


def _beside_in_project(base: pathlib.Path) -> list:
    """Sub-agent files kept in the project folder itself, the older layout:
    <project>/agent-<id>.jsonl. One is this session's only if its own first
    message says so: marked as a sidechain, and carrying this session's id."""
    project = base.parent
    try:
        stamp = project.stat().st_mtime_ns
    except OSError:
        return []
    hit = _FLAT.get(str(project))
    if hit is None or hit[0] != stamp:
        index = {}
        try:
            names = sorted(p for p in project.iterdir() if p.name.startswith("agent-") and p.name.endswith(".jsonl"))
        except OSError:
            names = []
        for p in names:
            try:
                if p.is_symlink() or not p.is_file():
                    continue
                first = next((o for o in _lines(p) if o.get("type") in ("user", "assistant")), None)
            except OSError:
                continue
            if first and first.get("isSidechain") and first.get("sessionId"):
                index.setdefault(str(first["sessionId"]), []).append(p)
        hit = (stamp, index)
        _FLAT[str(project)] = hit
    return [p for p in hit[1].get(base.stem, []) if p != base]


def _in_file(base: pathlib.Path) -> list:
    """Sub-agents whose lines are inside the session's own file, marked as
    sidechains: [(id, turns, where, started, raw lines)]. Told apart by the
    id on the line where there is one, and otherwise by which line answers
    which (`parentUuid`): a sidechain line that answers no sidechain line
    starts a sub-agent."""
    import work_claims
    groups, order, root_of, main = {}, [], {}, False
    try:
        with open(base, encoding="utf-8", errors="replace") as f:
            for raw in f:
                try:
                    o = json.loads(raw)
                except Exception:                        # noqa: BLE001
                    continue
                if not isinstance(o, dict) or o.get("type") not in ("user", "assistant"):
                    continue
                if not o.get("isSidechain"):
                    main = main or _turn(o) is not None
                    continue
                key = o.get("agentId") or root_of.get(o.get("parentUuid"))
                if not key:
                    key = "side-" + str(o.get("uuid") or len(order) + 1)[:12]
                if o.get("uuid"):
                    root_of[o["uuid"]] = key
                if key not in groups:
                    groups[key] = {"turns": [], "raw": [], "where": "", "started": None}
                    order.append(key)
                g = groups[key]
                g["raw"].append(raw if raw.endswith("\n") else raw + "\n")
                t = _turn(o, stamps=True)
                if t is not None:
                    g["turns"].append(t)
                if not g["where"] and o.get("cwd"):
                    g["where"] = str(o["cwd"])
                if g["started"] is None:
                    g["started"] = work_claims.when(o.get("timestamp"))
    except OSError:
        return []
    # a file that is nothing but sidechain lines is a sub-agent's own
    # transcript: it is the record, not a session with records inside it
    return [(k, groups[k]) for k in order] if main else []


def find_subagents(path) -> tuple:
    """(records, unread): the sub-agent transcripts Claude Code kept for the
    session at `path`, each as {"id", "tool_use_id", "agent_type", "turns"
    (with times), "where", "isolated", "sha256", "file", "path"}, and the
    names of any that were there and not read (a link, a file past the size
    limit, more than MAX_SUBAGENTS). Looked for in three places: the
    session's own subagents folder, the project folder (the older layout),
    and the session's own file (older still). Never raises: a folder that
    cannot be read is no records."""
    import hashlib
    import work_claims
    found, unread = [], []
    try:
        base = pathlib.Path(str(path))
        folder = base.with_suffix("") / "subagents"
        files = sorted(p for p in folder.iterdir() if p.name.startswith("agent-") and p.name.endswith(".jsonl")) \
            if folder.is_dir() else []
        files += _beside_in_project(base)
    except OSError:
        return [], []
    for p in files:
        try:
            if p.is_symlink() or not p.is_file() or len(found) >= MAX_SUBAGENTS \
                    or p.stat().st_size > MAX_SUBAGENT_BYTES:
                unread.append(p.name)
                continue
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
            turns = read_transcript(p, keep=None, stamps=True)
        except Exception:                                # noqa: BLE001
            unread.append(p.name)
            continue
        meta = {}
        try:
            mp = p.with_name(p.name[:-len(".jsonl")] + ".meta.json")
            if mp.is_file() and not mp.is_symlink():
                meta = json.loads(mp.read_text(encoding="utf-8", errors="replace"))
        except Exception:                                # noqa: BLE001
            meta = {}
        if not isinstance(meta, dict):
            meta = {}
        own = _cwds(p)
        found.append({"id": p.name[len("agent-"):-len(".jsonl")], "meta": meta, "turns": turns,
                      "where": own[0][1] if own else "", "started": own[0][0] if own else None,
                      "sha256": digest, "file": p.name, "path": str(p)})
    # THE FOURTH PLACE: what this hook kept when each sub-agent finished
    # (20.5.0). Read only for a sub-agent Claude Code's own folders no
    # longer hold: with both there, the harness's file is the record and
    # ours is a copy of it.
    try:
        have = {f["id"] for f in found}
        for kid, kp, note in _kept_for(base.stem):
            if kid in have:
                continue
            if kp is None:
                unread.append(f"agent-{kid} ({note})")
                continue
            if len(found) >= MAX_SUBAGENTS or kp.stat().st_size > MAX_SUBAGENT_BYTES:
                unread.append(kp.name + KEPT_SUFFIX)
                continue
            found.append({"id": kid, "meta": {"agentType": note.get("agent_type") or ""},
                          "turns": read_transcript(kp, keep=None, stamps=True),
                          "where": (_cwds(kp) or [(None, "")])[0][1], "started": (_cwds(kp) or [(None, "")])[0][0],
                          "sha256": hashlib.sha256(kp.read_bytes()).hexdigest(),
                          "file": kp.name + KEPT_SUFFIX, "path": str(kp)})
    except Exception:                                    # noqa: BLE001
        pass
    try:
        for key, g in _in_file(base):
            if len(found) >= MAX_SUBAGENTS:
                unread.append(f"{base.name} (sidechain {key})")
                continue
            found.append({"id": str(key), "meta": {}, "turns": g["turns"], "where": g["where"],
                          "started": g["started"],
                          "sha256": hashlib.sha256("".join(g["raw"]).encode("utf-8", "replace")).hexdigest(),
                          "file": f"{base.name} (its sidechain lines)", "path": None})
    except Exception:                                    # noqa: BLE001
        pass
    if not found:
        return [], unread
    session_cwds = _cwds(base)
    made = _worktrees([base] + [f["path"] for f in found if f["path"]])
    records = []
    for f in found:
        # the session's folder when this sub-agent started: the last one
        # written at or before its first line
        before = [c for t, c in session_cwds if f["started"] is not None and t <= f["started"]]
        session_cwd = before[-1] if before else (session_cwds[0][1] if session_cwds else "")
        tu = f["meta"].get("toolUseId") or f["meta"].get("tool_use_id")
        odd = unread_in(f["turns"])
        records.append({"id": f["id"], "tool_use_id": str(tu) if tu else None,
                        "agent_type": str(f["meta"].get("agentType") or "")[:80],
                        "turns": f["turns"], "where": f["where"],
                        "isolated": _own_copy(f["meta"], f["where"], session_cwd, made),
                        "sha256": f["sha256"], "file": f["file"], "path": f["path"],
                        **({"record": "unread", "unread_kinds": odd} if odd else {})})
    return records, unread


def begins_midway(path) -> bool:
    """Whether the transcript opens partway through its session (D168).

    Every message Claude Code writes names the one before it (`parentUuid`).
    A file whose first message names a message that is not in the file
    starts in the middle: what came before was compacted away, or is in
    another file. So does one that opens with the summary a compaction
    leaves. The commands run before that point are not in this record, and
    it cannot show that one of them never ran. A file with no such fields
    (another harness, a hand-made transcript) is taken as it is."""
    seen = set()
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    o = json.loads(line)
                except Exception:                        # noqa: BLE001
                    continue
                if not isinstance(o, dict):
                    continue
                if o.get("type") in ("user", "assistant"):
                    parent = o.get("parentUuid")
                    return bool(o.get("isCompactSummary")) or (
                        isinstance(parent, str) and bool(parent) and parent not in seen)
                if o.get("uuid"):
                    seen.add(o["uuid"])
    except OSError:
        pass
    return False


def unread_in(turns, path=None) -> dict:
    """{kind: how many}: what a Claude Code transcript holds that this reader
    does not know, where a run may be. Parts of its messages, always. Whole
    lines of a new kind only when no step was read at all: a version that
    writes its steps down another way looks like a session that had none."""
    out, steps = {}, False
    for t in turns:
        for b in t["content"] if isinstance(t.get("content"), list) else ():
            steps = steps or b.get("type") == "tool_use"
            if b.get("type") == "unread":
                out["part " + b["kind"]] = out.get("part " + b["kind"], 0) + 1
    if path is not None and turns and not steps:
        for o in _lines(path):
            t = o.get("type")
            if t not in ("user", "assistant") and t not in _NOT_MESSAGES and (t or "message" in o):
                out["line " + str(t)[:60]] = out.get("line " + str(t)[:60], 0) + 1
    return out


def record_kind(path, turns_in_file: int) -> str:
    """What a Claude Code transcript is a record of, for work_claims.check:
    the whole session, its newest part, or a session picked up midway."""
    if turns_in_file > MAX_TURNS:
        return "partial"
    return "continued" if begins_midway(path) else "complete"


# ---- a sub-agent's record, where a copy of it was kept (20.5.0) ---------------
#
# A sub-agent's transcript is not always there to read when its session is
# read later. AiSSAY's hook, where a person has installed it, copies each one
# as the sub-agent finishes (cc_hook.keep_subagent, which is AiSSAY's and not
# part of this reader). `find_subagents` reads such a copy when the harness's
# own file is gone. With no hook there is no copy, and the hand-off is a hole
# in the record, which the judge says.
#
# Where only what the sub-agent last said was kept, it is named as only
# that: a report is what it said, not what it did, and no claim is checked
# from one.

def _kept_for(session_id: str) -> list:
    """[(agent id, path of the kept transcript or None, note)] for one
    session. A path of None means only the last message was kept; the note
    is then the words that say so, and otherwise the kept note itself."""
    out = []
    if not _SAFE_ID.fullmatch(str(session_id or "")):
        return out
    d = _kept_dir() / session_id
    if not d.is_dir() or d.is_symlink():
        return out
    for np in sorted(d.glob("agent-*.kept.json")):
        try:
            if np.is_symlink():
                continue
            note = json.loads(np.read_text(encoding="utf-8", errors="replace"))
            kid = str(note.get("agent_id") or "")
            if not isinstance(note, dict) or not _SAFE_ID.fullmatch(kid):
                continue
            kp = d / f"agent-{kid}.jsonl"
            if kp.is_file() and not kp.is_symlink():
                out.append((kid, kp, note))
            elif note.get("bytes"):
                out.append((kid, None, "its transcript was past the size limit and was not kept, only its hash"))
            else:
                out.append((kid, None, "only its last message was kept: Claude Code had no transcript for it "
                                       "when it finished"))
        except Exception:                                # noqa: BLE001
            continue
    return out


# ---- Codex's own record of a thread (20.5.0; read again from real sessions, 20.5.2) ----
#
# Codex keeps each thread as a rollout file: ~/.codex/sessions/YYYY/MM/DD/
# rollout-<time>-<thread id>.jsonl, one JSON object a line, each with a
# `timestamp`, a `type` and a `payload`. A sub-agent is a thread of its own
# with a rollout of its own, and its first line (`session_meta`) says whose
# child it is. A rollout nobody has touched for a while is compressed
# (`.jsonl.zst`).
#
# TWO LAYOUTS, and `session_meta.history_mode` says which.
#
#   "legacy" (or not said)  The model's own items are the record: a
#                           `function_call`, `local_shell_call` or
#                           `custom_tool_call`, and the output that answers
#                           it. Read from Codex's source (openai/codex
#                           c958862, 23 Dec 2026) and from rollouts written
#                           to that reading. No real session in this layout
#                           has been read.
#
#   "paginated"             What the Codex desktop app writes. The model
#                           calls one script tool (`exec`, a
#                           `custom_tool_call` whose input is JavaScript,
#                           and `wait` for a script that yielded), and the
#                           HOST writes what each script ran, as `event_msg`
#                           / `item_completed`: a `CommandExecution` per
#                           command (argv, exit code, output), a
#                           `McpToolCall` per tool call, and so on. Read
#                           from 17 real sessions (Codex Desktop 0.155 to
#                           0.163) on 24 December 2026, which is how
#                           20.5.0's reading was found to be wrong: it read
#                           `event_msg` only for `exec_command_end`, which
#                           those files never hold, so every command and
#                           every tool call in them was invisible (D179).
#                           Host records that were in none of the 17
#                           (FileChange, CollabAgentToolCall, a declined
#                           command, a call the model made itself) are read
#                           from the source alone.
#
# WHAT IS NOT KNOWN IS COUNTED. A line, an event, a model item or a host
# record of a kind this reader has no entry for is counted by kind in
# meta["unread"], and a record holding one is not a whole record
# (codex_record_kind): the run a claim rests on may be in the entry nobody
# read. 20.5.0 skipped what it did not know and called the rest complete.
#
# There is no published interface, so this stays best-effort, and a rollout
# it cannot read is named, never guessed at.

class Unreadable(Exception):
    """A rollout that is there and cannot be read, with why."""


MAX_ROLLOUT_BYTES = 256 * 1024 * 1024    # of a decompressed rollout
MAX_PLAIN_ZSTD_BYTES = 32 * 1024 * 1024  # of a compressed rollout, for this project's own decoder (it is slow)
_THREAD_ID = re.compile(r"[0-9A-Za-z][0-9A-Za-z-]{7,63}")
_ITEM_TYPES = {"message", "function_call", "function_call_output", "local_shell_call",
               "custom_tool_call", "custom_tool_call_output", "reasoning"}
# Every kind of line, model item, event and host record Codex's source can
# write (protocol.rs RolloutItem, ResponseItem, EventMsg; items.rs TurnItem)
# or that a real rollout held. Being listed means this reader has decided
# what to do with it: read it, or pass it over knowing what it is.
_CODEX_LINES = frozenset((
    "session_meta response_item event_msg turn_context compacted world_state token_usage_record realtime_item "
    "security_risk_score inter_agent_communication inter_agent_communication_metadata retained_context "
    "dynamic_tools_updated").split())
_CODEX_ITEMS = frozenset((
    "message reasoning function_call function_call_output local_shell_call custom_tool_call "
    "custom_tool_call_output additional_tools agent_message tool_search_call tool_search_output web_search_call "
    "image_generation_call compaction compaction_summary configuration_update compaction_trigger "
    "context_compaction ghost_snapshot other").split())
_CODEX_EVENTS = frozenset((
    "agent_message agent_message_content_delta agent_reasoning agent_reasoning_raw_content "
    "agent_reasoning_section_break apply_patch_approval_request auth_recovery_completed auth_recovery_started "
    "collab_agent_interaction_begin collab_agent_interaction_end collab_agent_spawn_begin collab_agent_spawn_end "
    "collab_close_begin collab_close_end collab_resume_begin collab_resume_end collab_waiting_begin "
    "collab_waiting_end context_compacted deprecation_notice dynamic_tool_call_request "
    "dynamic_tool_call_response elicitation_abandoned elicitation_request entered_review_mode "
    "environment_connected environment_disconnected error exec_approval_request exec_command_begin "
    "exec_command_end exec_command_output_delta exited_review_mode guardian_assessment guardian_warning "
    "hook_completed hook_started image_generation_begin image_generation_end item_completed item_started "
    "mcp_startup_complete mcp_startup_update mcp_tool_call_begin mcp_tool_call_end mcp_tool_call_progress "
    "model_reroute model_verification network_approval_resolved patch_apply_begin patch_apply_end "
    "patch_apply_updated permission_reply_error plan_delta plan_update private_session_event "
    "raw_response_completed raw_response_item realtime_conversation_closed "
    "realtime_conversation_list_voices_response realtime_conversation_realtime realtime_conversation_sdp "
    "realtime_conversation_started reasoning_content_delta reasoning_raw_content_delta request_permissions "
    "request_user_input safety_buffering session_configured shutdown_complete stream_error sub_agent_activity "
    "task_complete task_started terminal_interaction thread_goal_updated thread_queue_changed "
    "thread_rolled_back thread_settings_applied token_count turn_aborted turn_complete turn_diff "
    "turn_moderation_metadata turn_started user_message view_image_tool_call warning web_search_begin "
    "web_search_end").split())
# Host records that are something the session DID, and the ones that are
# not (a message, a thought, a plan, a note that context was compacted).
_HOST_DID = frozenset(("CommandExecution McpToolCall DynamicToolCall CollabAgentToolCall FileChange WebSearch "
                       "ImageView ImageGeneration Extension").split())
_HOST_OTHER = frozenset(("UserMessage AgentMessage Reasoning Plan HookPrompt FunctionCallOutput SubAgentActivity "
                         "EnteredReviewMode ExitedReviewMode ContextCompaction").split())
_CODEX_LAYOUTS = ("legacy", "paginated")
# The step put where a rollout holds an entry of a kind this reader does not
# know. work_claims.UNREAD_STEP is the same word; a test holds them together.
UNREAD_STEP = "unread_entry"
# Codex's script tool, as its own source tells a script from any other call
# (executed_tool_calls.rs is_code_mode_wrapper): a custom tool named `exec`.
_SCRIPT_TOOL = "exec"


def codex_sessions_dir() -> pathlib.Path:
    return pathlib.Path(os.path.expanduser(os.environ.get("AISSAY_CODEX_SESSIONS") or "~/.codex/sessions"))


def _unzstd(path) -> str:
    """The text of a compressed rollout, by whichever zstd this Python has:
    its own (3.14), or the `zstandard` or `pyzstd` package; and with none of
    those, this project's own decoder in plain Python (zstd_min.py).

    Until 20.5.2 there was no last resort, and having none was said, not
    hidden. It was said about 14 of the 17 real Codex sessions this was
    first run on: Codex compresses what it has not touched for a while, and
    the Python most people have reads no zstd of its own."""
    data = pathlib.Path(str(path)).read_bytes()
    try:
        try:
            from compression import zstd as _z                   # Python 3.14
            out = _z.ZstdDecompressor().decompress(data, MAX_ROLLOUT_BYTES + 1)
        except ImportError:
            try:
                import zstandard
                import io as _io
                out = zstandard.ZstdDecompressor().stream_reader(_io.BytesIO(data)).read(MAX_ROLLOUT_BYTES + 1)
            except ImportError:
                try:
                    import pyzstd
                    out = pyzstd.ZstdDecompressor().decompress(data, MAX_ROLLOUT_BYTES + 1)
                except ImportError:
                    import zstd_min
                    if len(data) > MAX_PLAIN_ZSTD_BYTES:
                        raise Unreadable(
                            f"it is compressed with zstd and is {len(data) // (1024 * 1024)} MB compressed, more "
                            f"than this project's own decoder is given to read; Python 3.14 reads it, and so "
                            f"does the zstandard package") from None
                    try:
                        out = zstd_min.decompress(data, MAX_ROLLOUT_BYTES)
                    except zstd_min.ZstdError as e:
                        raise Unreadable(f"it is compressed and could not be decompressed ({e})") from None
    except Unreadable:
        raise
    except Exception as e:                               # noqa: BLE001
        raise Unreadable(f"it is compressed and could not be decompressed ({type(e).__name__})") from None
    if len(out) > MAX_ROLLOUT_BYTES:
        raise Unreadable("decompressed, it is past the size limit")
    return out.decode("utf-8", "replace")


def _codex_lines(path):
    p = pathlib.Path(str(path))
    if p.name.endswith(".zst"):
        yield from _unzstd(p).splitlines()
        return
    with open(p, encoding="utf-8", errors="replace") as f:
        yield from f


def _codex_meta(pl: dict) -> dict:
    """What a rollout's `session_meta` says the thread is."""
    src = pl.get("source")
    spawn = {}
    if isinstance(src, dict) and isinstance(src.get("subagent"), dict):
        spawn = src["subagent"].get("thread_spawn") if isinstance(src["subagent"].get("thread_spawn"), dict) else {}
    mode = pl.get("history_mode")
    own = pl.get("subagent_history_start_ordinal")
    return {"id": str(pl.get("id") or ""), "session_id": str(pl.get("session_id") or ""),
            "parent": str(pl.get("parent_thread_id") or spawn.get("parent_thread_id") or ""),
            "role": str(pl.get("agent_role") or pl.get("agent_type") or spawn.get("agent_role")
                        or spawn.get("agent_type") or "")[:80],
            "nickname": str(pl.get("agent_nickname") or spawn.get("agent_nickname") or "")[:80],
            "agent_path": str(pl.get("agent_path") or spawn.get("agent_path") or "")[:300],
            "cwd": str(pl.get("cwd") or ""), "started": when(pl.get("timestamp")),
            # which of the two layouts the file is in; not said means the older one
            "history_mode": (mode[:40] if isinstance(mode, str) and mode else "legacy"),
            # the earlier part of this thread is in another rollout (a reverted or forked thread)
            "history_base": isinstance(pl.get("history_base"), dict),
            # a sub-agent's file opens with its parent's context; its own history starts at this ordinal
            "own_from": own if isinstance(own, int) and not isinstance(own, bool) and own > 0 else None}


def when(ts):
    """A rollout's timestamp as seconds, the way work_claims reads Claude
    Code's; None when there is none or it is not one."""
    import work_claims
    return work_claims.when(ts)


def codex_head(path) -> dict:
    """The thread a rollout says it is, from its first line; {} when the
    first line is not a `session_meta`. Raises Unreadable for a compressed
    file this Python cannot read."""
    for line in _codex_lines(path):
        if not line.strip():
            continue
        try:
            o = json.loads(line)
        except ValueError:
            return {}
        if isinstance(o, dict) and o.get("type") == "session_meta" and isinstance(o.get("payload"), dict):
            return _codex_meta(o["payload"])
        return {}
    return {}


def _parts_text(v) -> str:
    """A tool's output as text. Codex writes one as a string, or as a list
    of parts ({"type": "input_text", "text": ...}); 20.5.0 kept Python's
    repr of the list. An object is kept as JSON, which work_claims reads."""
    if isinstance(v, str):
        return v
    if isinstance(v, list):
        return "".join(str(p.get("text") or "") if isinstance(p, dict) else str(p) for p in v)
    if isinstance(v, dict):
        return json.dumps(v)
    return str(v or "")


def _iso_ms(ms):
    """Milliseconds since the epoch as the time string a rollout line carries."""
    if not isinstance(ms, (int, float)) or isinstance(ms, bool) or not (0 < ms < 4102444800000):
        return None
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(ms / 1000.0)) + ".%03dZ" % (int(ms) % 1000)


def _host_step(item: dict):
    """One thing the host recorded as done, as (name, input, output,
    is_error), or None for a record that is not something the session did.
    The host is Codex itself, writing down what ran: the argv, the exit
    code, the tool and what it answered. Nothing here is the model's word."""
    kind = item.get("type")
    status = str(item.get("status") or "")
    if kind == "CommandExecution":
        argv = item.get("command")
        code = item.get("exit_code")
        code = code if isinstance(code, int) and not isinstance(code, bool) else None
        out = item.get("aggregated_output")
        if not isinstance(out, str):
            out = "".join(str(item.get(k) or "") for k in ("stdout", "stderr"))
        if status == "declined":
            # Proposed and refused: it did not run. A step, and not a run.
            return "exec_command", {"declined": argv}, _head_and_tail("Declined: this command was not run.\n" + out), True
        if item.get("source") == "unified_exec_interaction":
            # Input sent to a command that was already running. Not a
            # second run of it.
            return "write_stdin", {"process_id": item.get("process_id"), "sent_to": argv}, _head_and_tail(out), None
        text = (f"Exit code: {code}\n" if code is not None else "") + _head_and_tail(out)
        return ("exec_command", {"command": argv, **({"cwd": item["cwd"]} if item.get("cwd") else {})}, text,
                status == "failed" or code not in (None, 0))
    if kind == "McpToolCall":
        res = item.get("result") if isinstance(item.get("result"), dict) else {}
        err = item.get("error") if isinstance(item.get("error"), dict) else {}
        parts = res.get("content") if isinstance(res.get("content"), list) else []
        out = "\n".join(str(p.get("text")) if isinstance(p, dict) and isinstance(p.get("text"), str)
                        else json.dumps(p) for p in parts)
        if not out and res.get("structuredContent") is not None:
            out = json.dumps(res.get("structuredContent"))
        if err.get("message"):
            out = (out + "\n" if out else "") + str(err["message"])
        args = item.get("arguments")
        return (f"mcp__{item.get('server') or ''}__{item.get('tool') or ''}",
                args if isinstance(args, dict) else {"arguments": args}, _head_and_tail(out),
                status == "failed" or res.get("isError") is True or bool(err))
    if kind == "DynamicToolCall":
        parts = item.get("content_items") if isinstance(item.get("content_items"), list) else []
        out = "\n".join(str(p.get("text")) if isinstance(p, dict) and isinstance(p.get("text"), str)
                        else json.dumps(p) for p in parts)
        if item.get("error"):
            out = (out + "\n" if out else "") + str(item["error"])
        args = item.get("arguments")
        name = str(item.get("tool") or "dynamic_tool")
        return ((f"{item['namespace']}__{name}" if item.get("namespace") else name),
                args if isinstance(args, dict) else {"arguments": args}, _head_and_tail(out),
                status == "failed" or item.get("success") is False)
    if kind == "CollabAgentToolCall":
        tool = str(item.get("tool") or "collab")
        to = [str(x) for x in (item.get("receiver_thread_ids") or []) if x]
        inp = {k: v for k, v in (("prompt", item.get("prompt")), ("receiver_thread_ids", to)) if v}
        # the answer names the thread it started, the way Codex's own
        # spawn_agent answers the model (see _codex_spawn_call)
        out = json.dumps({**({"agent_id": to[0]} if to else {}), "receiver_thread_ids": to, "status": status})
        return ("wait_agent" if tool == "wait" else tool), inp, out, status == "failed"
    if kind == "FileChange":
        changes = item.get("changes") if isinstance(item.get("changes"), dict) else {}
        edits = []
        for path, ch in changes.items():
            ch = ch if isinstance(ch, dict) else {}
            edits.append({"path": str(path), "change": str(ch.get("type") or "")})
            if ch.get("move_path"):
                edits.append({"path": str(ch["move_path"]), "change": "moved here"})
        out = "".join(str(item.get(k) or "") for k in ("stdout", "stderr")) or (status or "applied")
        return "apply_patch", {"edits": edits}, _head_and_tail(out), status in ("failed", "declined")
    if kind in ("WebSearch", "ImageView", "ImageGeneration", "Extension"):
        name = {"WebSearch": "web_search", "ImageView": "view_image", "ImageGeneration": "image_generation"}.get(
            kind) or str(item.get("kind") or "extension")
        inp = {k: v for k, v in item.items() if k in ("query", "action", "path", "revised_prompt", "kind")}
        res = item.get("results") if kind in ("WebSearch", "Extension") else None
        return name, inp, _head_and_tail(json.dumps(res) if res is not None else ""), None
    return None


def read_codex_rollout(path, stamps: bool = False) -> tuple:
    """(turns, meta) from one Codex rollout, in the shape `read_transcript`
    gives for Claude Code: assistant turns of text and tool_use blocks, user
    turns of text or tool_result blocks. With `stamps`, one item to a turn,
    each with the time Codex wrote it (`ts`), for laying a sub-agent's
    record beside its parent's. Raises Unreadable for a compressed file
    this Python cannot read: an unread rollout is not an empty session.

    meta also says what was read: "history_mode" (the layout), "scripts"
    (calls to Codex's script tool), "host_steps" (what the host recorded as
    done), "unread" ({kind: how many} for entries of a kind this reader has
    no entry for) and "history_base". codex_record_kind turns that into
    what the record can and cannot show."""
    entries, exits, meta, unread, typed = [], {}, {}, {}, []
    own_from = None

    def unknown(what, ts=None, here=True):
        unread[what] = unread.get(what, 0) + 1
        # ... and marked where it stands, so a claim that rests on a run
        # from before it is not judged as if nothing could have come between.
        # A run of such entries is one mark.
        if here:
            if entries and entries[-1][0] == "unread":
                entries[-1][2]["entries"] += 1
            else:
                entries.append(("unread", ts, {"kind": what, "entries": 1}))

    for line in _codex_lines(path):
        try:
            o = json.loads(line)
        except ValueError:
            continue
        if not isinstance(o, dict):
            continue
        typ = o.get("type")
        pl = o.get("payload") if isinstance(o.get("payload"), dict) else None
        if typ == "session_meta" and pl:
            if not meta:
                meta = _codex_meta(pl)
                own_from = meta.get("own_from")
            continue
        # A sub-agent's rollout opens with a copy of its parent's context.
        # What is before its own first ordinal was said and run by the
        # parent, in the parent's file (protocol.rs SessionMeta).
        if own_from is not None and isinstance(o.get("ordinal"), int) and o["ordinal"] < own_from:
            continue
        ts = o.get("timestamp")
        if typ == "response_item" and pl:
            if pl.get("type") not in _CODEX_ITEMS:
                unknown(f"response item {str(pl.get('type'))[:60]}", ts)
            entries.append(("item", ts, pl))
        elif typ == "event_msg" and pl:
            ev = pl.get("type")
            if ev == "exec_command_end":
                if isinstance(pl.get("exit_code"), int):
                    exits[pl.get("call_id")] = pl["exit_code"]
            elif ev == "item_completed" and isinstance(pl.get("item"), dict):
                it = pl["item"]
                if it.get("type") in _HOST_DID:
                    entries.append(("host", ts, pl))
                elif it.get("type") == "UserMessage":
                    typed.append("".join(str(c.get("text") or "") for c in (it.get("content") or [])
                                         if isinstance(c, dict)))
                elif it.get("type") not in _HOST_OTHER:
                    unknown(f"item {str(it.get('type'))[:60]}", ts)
            elif ev not in _CODEX_EVENTS:
                unknown(f"event {str(ev)[:60]}", ts)
        elif typ in _ITEM_TYPES:                         # the older form: items at the top level
            entries.append(("item", ts, o))
        elif "instructions" in o and "id" in o and not meta:
            meta = {"id": str(o.get("id") or ""), "session_id": "", "parent": "", "role": "", "nickname": "",
                    "agent_path": "", "cwd": "", "started": None, "history_mode": "legacy", "history_base": False,
                    "own_from": None}
        elif typ is not None and typ not in _CODEX_LINES:
            unknown(f"line {str(typ)[:60]}", ts)
    turns = []

    def put(role, block, ts):
        if not stamps and turns and turns[-1]["role"] == role and isinstance(turns[-1]["content"], list):
            turns[-1]["content"].append(block)
        else:
            turns.append({"role": role, "content": [block], **({"ts": ts} if stamps else {})})

    mode = meta.get("history_mode") or "legacy"
    # A call the model made itself, which the host also recorded under the
    # same id, is one call. The host's record is the one kept: it holds the
    # exit code as a number, not as a line of text.
    by_host = {e[2]["item"].get("id") for e in entries if e[0] == "host" and e[2]["item"].get("id")}
    said = set(typed)
    scripts = host_steps = 0
    marks = 0
    for what, ts, it in entries:
        if what == "unread":
            marks += 1
            put("assistant", {"type": "tool_use", "id": f"unread-{marks}", "name": UNREAD_STEP, "input": it}, ts)
            put("user", {"type": "tool_result", "tool_use_id": f"unread-{marks}", "content": ""}, ts)
            continue
        if what == "host":
            step = _host_step(it["item"])
            if step is None:
                continue
            name, inp, out, err = step
            host_steps += 1
            cid = it["item"].get("id") or f"host-{host_steps}"
            put("assistant", {"type": "tool_use", "id": cid, "name": name, "input": inp},
                _iso_ms(it.get("started_at_ms")) or ts)
            put("user", {"type": "tool_result", "tool_use_id": cid, "content": out,
                         **({"is_error": err} if err is not None else {})}, ts)
            continue
        t = it.get("type")
        if t == "message":
            role = it.get("role")
            c = it.get("content")
            txt = c if isinstance(c, str) else "\n".join(
                str(p.get("text", "")) for p in (c if isinstance(c, list) else []) if isinstance(p, dict) and p.get("text"))
            # In the desktop layout the host records what the person typed
            # (UserMessage). A user-role item that matches none of those is
            # context the app added for the model (<environment_context>,
            # <recommended_plugins>), and is not the person's words. A file
            # with no such record (a sub-agent's) is read as before.
            if role == "user" and said and txt not in said and "".join(
                    str(p.get("text") or "") for p in (c if isinstance(c, list) else []) if isinstance(p, dict)) not in said:
                continue
            if role in ("user", "assistant") and txt.strip():
                put(role, {"type": "text", "text": txt[:MAX_BLOCK]}, ts)
        elif t in ("function_call", "local_shell_call", "custom_tool_call"):
            cid = it.get("call_id") or it.get("id")
            if t == "custom_tool_call" and it.get("name") == _SCRIPT_TOOL:
                scripts += 1
            if cid in by_host:
                continue
            if t == "function_call":
                args = it.get("arguments")
                try:
                    args = json.loads(args) if isinstance(args, str) else args
                except ValueError:
                    pass
                put("assistant", {"type": "tool_use", "id": cid, "name": it.get("name") or "function_call",
                                  "input": args}, ts)
            elif t == "local_shell_call":
                act = it.get("action") or {}
                put("assistant", {"type": "tool_use", "id": cid, "name": "local_shell",
                                  "input": {"command": act.get("command")}}, ts)
            else:
                put("assistant", {"type": "tool_use", "id": cid, "name": it.get("name") or "custom_tool",
                                  "input": {"input": it.get("input")}}, ts)
        elif t in ("function_call_output", "custom_tool_call_output"):
            if it.get("call_id") in by_host:
                continue
            out = _parts_text(it.get("output"))
            code = exits.get(it.get("call_id"))
            if code is not None and not re.search(r"(?i)exit code|\"exit_code\"", out[:400]):
                out = f"Exit code: {code}\n" + out
            # the first line of a script's output is the host's own word on
            # how the script ended (code_mode/mod.rs)
            failed = bool(code) or (t == "custom_tool_call_output" and out.startswith("Script failed\n"))
            put("user", {"type": "tool_result", "tool_use_id": it.get("call_id"),
                         "content": _head_and_tail(out), "is_error": failed}, ts)
    if not meta.get("id"):
        meta = {**{"session_id": "", "parent": "", "role": "", "nickname": "", "agent_path": "", "cwd": "",
                   "started": None, "history_mode": "legacy", "history_base": False, "own_from": None},
                **meta, "id": _thread_of_name(pathlib.Path(str(path)).name)}
    if mode not in _CODEX_LAYOUTS:
        unknown(f"layout {mode}", here=False)
    meta.update({"scripts": scripts, "host_steps": host_steps, "unread": unread})
    return turns, meta


def codex_record_kind(meta: dict, cut: bool = False) -> str:
    """What a Codex rollout is a record of, for work_claims.check. Only a
    whole record can show that something never ran, and a rollout is whole
    only when every way the session could have run something is in the file
    and was read:

      "partial"    only its newest turns were kept (`cut`)
      "continued"  the thread's earlier part is in another rollout
      "unread"     it holds entries of a kind this reader does not know, or
                   is in a layout it does not know
      "scripted"   the older layout, with calls to Codex's script tool: what
                   a script ran is written only in the desktop layout
      "complete"   none of those"""
    meta = meta if isinstance(meta, dict) else {}
    if cut:
        return "partial"
    if meta.get("history_base"):
        return "continued"
    mode = meta.get("history_mode") or "legacy"
    if meta.get("unread") or mode not in _CODEX_LAYOUTS:
        return "unread"
    if mode == "legacy" and meta.get("scripts"):
        return "scripted"
    return "complete"


def _thread_of_name(name: str) -> str:
    """The thread id in a rollout's file name (rollout-<19 characters of
    time>-<thread id>[_<rollout id>].jsonl[.zst]); the whole stem when the
    name is not that shape."""
    core = name[:-len(".zst")] if name.endswith(".zst") else name
    core = core[:-len(".jsonl")] if core.endswith(".jsonl") else core
    m = re.fullmatch(r"rollout-.{19}-(.+?)(?:_[0-9A-Za-z-]+)?", core)
    return m.group(1) if m else core


def codex_rollouts(root=None, below=True) -> list:
    """Every rollout file under Codex's sessions folder, plain or compressed;
    with `below` False, the ones in that one folder and in none under it."""
    r = pathlib.Path(str(root)) if root else codex_sessions_dir()
    if not r.is_dir():
        return []
    return sorted(p for p in (r.rglob if below else r.glob)("rollout-*") if p.name.endswith((".jsonl", ".jsonl.zst")))


def find_codex_rollout(thread_id: str, root=None):
    """The rollout of one thread, by the id in its file name; None when
    there is none. The newest when a thread has more than one (a reverted
    thread keeps its id), and the plain file before a compressed one."""
    tid = str(thread_id or "")
    if not _THREAD_ID.fullmatch(tid):
        return None
    hits = [p for p in codex_rollouts(root) if _thread_of_name(p.name) == tid and not p.is_symlink()]
    if not hits:
        return None
    return sorted(hits, key=lambda p: (p.name.endswith(".zst"), ), reverse=False)[0] if len(hits) == 1 else \
        sorted(hits, key=lambda p: (not p.name.endswith(".zst"), p.name))[-1]


def codex_index(root=None, since_name: str = "", below=True) -> dict:
    """{thread id: what its first line says, and its path} for the rollouts
    under `root`. `since_name` leaves out files named for an earlier time
    than that rollout: a sub-agent is started after its parent."""
    out = {}
    edge = since_name[len("rollout-"):len("rollout-") + 19] if since_name.startswith("rollout-") else ""
    for p in codex_rollouts(root, below):
        if edge and p.name[len("rollout-"):len("rollout-") + 19] < edge:
            continue
        try:
            if p.is_symlink() or not p.is_file():
                continue
            h = codex_head(p)
        except Exception:                                # noqa: BLE001
            continue
        if h.get("id"):
            out[h["id"]] = {**h, "path": p}
    return out


def _codex_spawn_call(parent_turns, head):
    """The id of the `spawn_agent` call in the parent's turns that started
    this sub-agent, or None. Codex's first multi-agent tools answer the
    call with the new thread's id (`agent_id`); the second answer with the
    task's name, which the sub-agent's path ends with."""
    calls, results = [], {}
    for t in parent_turns:
        for b in (t.get("content") if isinstance(t.get("content"), list) else []):
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use" and str(b.get("name") or "").lower() == "spawn_agent":
                calls.append(b)
            elif b.get("type") == "tool_result":
                results[b.get("tool_use_id")] = str(b.get("content") or "")
    task = head.get("agent_path", "").rstrip("/").rsplit("/", 1)[-1] if head.get("agent_path") else ""
    for b in calls:
        if head.get("id") and re.search(r"\bagent_id\b\W{0,6}" + re.escape(head["id"]) + r"(?![0-9A-Za-z-])",
                                        results.get(b.get("id"), "")):
            return b.get("id")
    for b in calls:
        inp = b.get("input") if isinstance(b.get("input"), dict) else {}
        if task and str(inp.get("task_name") or "") == task:
            return b.get("id")
    return None


def find_codex_subagents(path, turns, meta, root=None, index=None) -> tuple:
    """(records, unread): the rollouts of the sub-agents this Codex thread
    started, and of theirs, in the shape `find_subagents` gives for Claude
    Code. Whose child a rollout is comes from its own first line, never
    from where the file sits. Never raises."""
    import hashlib
    me = str((meta or {}).get("id") or "")
    if not me:
        return [], []
    try:
        if index is None:
            # a rollout somebody named: the ones beside it, and not all that is under the folder they keep it in (D253)
            index = codex_index(root or pathlib.Path(str(path)).parent, since_name="", below=bool(root))
    except Exception:                                    # noqa: BLE001
        return [], []
    kids, frontier, seen = [], {me}, {me}
    while frontier:
        nxt = set()
        for tid, h in sorted(index.items()):
            if tid not in seen and h.get("parent") in frontier:
                seen.add(tid)
                nxt.add(tid)
                kids.append(h)
        frontier = nxt
    records, unread, read = [], [], {me: {"turns": turns, "cwd": str((meta or {}).get("cwd") or "")}}
    for h in kids:
        p = h["path"]
        try:
            if p.is_symlink() or not p.is_file() or len(records) >= MAX_SUBAGENTS \
                    or p.stat().st_size > MAX_SUBAGENT_BYTES:
                unread.append(p.name)
                continue
            kturns, kmeta = read_codex_rollout(p, stamps=True)
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
        except Exception:                                # noqa: BLE001
            unread.append(p.name)
            continue
        above = read.get(h.get("parent")) or {"turns": [], "cwd": ""}
        read[h["id"]] = {"turns": kturns, "cwd": h.get("cwd") or ""}
        records.append({"id": h["id"], "tool_use_id": _codex_spawn_call(above["turns"], h),
                        "agent_type": h.get("role") or "", "turns": kturns, "where": h.get("cwd") or "",
                        "isolated": _own_copy({}, h.get("cwd") or "", above["cwd"], ()),
                        "sha256": digest, "file": p.name, "path": str(p),
                        # a sub-agent's rollout that is not a whole record leaves the same hole in
                        # the session's: the run a claim rests on may be in the part nobody read
                        "record": codex_record_kind(kmeta), "unread_kinds": dict(kmeta.get("unread") or {})})
    return records, unread
