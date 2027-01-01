# Deviation log: the entries these files cite

AiSSAY keeps a log of the places it found its own work wrong: what was
believed, what was true, how it surfaced, what changed, and the test that
holds it now. Comments in this folder cite entries of that log by number
(D213). These are those entries, word for word, in the order they were
found. An entry may name another entry, a file or a suite that is not in
this folder.

---

### D158 — a coding session that claimed checks it never ran was filed as clean

- **Date:** 2026-12-05
- **We believed:** cc_hook.py files every Claude Code session and every
  Codex turn through `aissay_mcp.h_examine`, which reconciles the
  assistant's prose against the tool calls and results in the transcript,
  so an agent saying its work was verified when it was not would show on
  the person's Checked tab. cc_hook's own docstring says the tool steps
  "are the trace the agent's prose is reconciled against".
- **What was true:** the reconciliation compares the prose with tool
  failures and figures. It had no idea of a claim that a check was done.
  A session that edited code and said "I ran the test suite and all 42
  tests pass", with no test command anywhere, was filed with 0 findings:
  clean, on the Checked tab. So was "All 18 tests pass" resting on an
  `npm test` from before the last edit. A transcript with no tool calls
  skipped the reconciliation altogether, so "tests pass" from a session
  that ran nothing had no check of any kind. `pytest -q` reporting "2
  failed, 3 passed" followed by "All tests pass now (5/5)" was caught only
  as an unreported failure, with the claim itself never named. Two things
  in cc_hook would have hidden the evidence even where it existed: a long
  tool result was cut to its first 20,000 characters, which throws away a
  test runner's verdict (it prints it last); and Codex's notify payload
  holds no commands, so nothing in it can show a run either way.
- **How it surfaced:** the three commonest cases were written as Claude
  Code transcripts and filed through `cc_hook.file_transcript`, the Stop
  hook's own path. Two came back with 0 findings and the third without the
  claim named. Running the new scanner over this machine's own sessions
  then raised 19 "never run" and 3 "contradicted" findings, and every one
  of them was the new check being wrong: a commit message spanning lines
  split the command, `2>&1` was read as a separator, `git -c
  user.name="A B" commit` was not seen as a commit, a pipe's exit status
  was read as the test's, a push through a proxy that printed `fatal:` but
  updated the branch was called failed, claims relayed from a subagent's
  report were called never run, a sentence about agents that claim "tests
  pass" was read as a claim, and test runs inside shell loops were not
  seen. A check built to catch unsupported claims made 22 of its own on
  its first real input.
- **What changed:** `work_claims.py` reads verification claims from the
  prose (tests pass, builds, lint clean, type check, "I ran X", committed,
  pushed, deployed; hedged, future, negated and quoted sentences are not
  claims), sorts the tool steps into runs and edits, reads each run's
  result from its own output (unknown is never pass; an exit status counts
  only for the part of the command line it belongs to), and judges each
  claim against what came before it: witnessed, contradicted, stale, never
  run, unverifiable. `h_examine` runs it outside the tool-step branch, so
  a transcript with no tool calls is checked too. cc_hook keeps long
  results from both ends, files a session cut to its newest turns as a
  partial record and a Codex notify turn as one with no commands (a
  missing run is then unverifiable, not never run). A claim that follows a
  subagent's report, with no run in this transcript, is unverifiable and
  names the Agent step. `agent_receipts.py` runs the same check over past
  sessions, read-only.
- **Class mechanism:** the class is "a check that reports what it compared
  and says nothing about a claim it never compared", here a claim of
  verification with nothing behind it. For coding transcripts
  `test_work_claims.py` holds it: the three cases red-first, mutation
  checks, and a claim corpus with precision and recall floors. A claim of
  checking outside code ("I double-checked the figures" in a chat) has no
  such comparison: instance-only fix; class open.
- **Test:** `test_work_claims.py`: "(a) CLAIM NEVER RUN: 'I ran the test
  suite and all 42 tests pass' with no test command is a finding, not
  clean", "(b) STALE CLAIM", "(c) CONTRADICTED CLAIM is named for what it
  is", "a session with no tool calls that says the tests pass: never run".

### D165 — a chat handed over as text was told its tests "never ran"

- **Date:** 2026-12-23
- **We believed:** the claim check added in D158 says "never run" only
  where a record can show it. `work_claims.py` says so itself ("Only a
  complete record can show that something never ran"), and D158 made
  Codex's notify payload and a session cut to its newest turns
  "unverifiable" for that reason. `h_examine`'s own docstring says of a
  transcript the agent supplies: "Nothing here observed the conversation,
  and no field in the output claims otherwise."
- **What was true:** through `aissay_examine` the turns come from the
  agent, and they were judged as a complete record. A chat whose caller
  said, truthfully, that the session had tools, and passed its replies as
  text (which is what the Claude plugin's check-a-chat skill asks for),
  came back with a high finding: "No test command ... was run anywhere in
  the transcript before that. The session ran no commands at all." The
  same result carried `tools_claimed_none_supplied`, which says the record
  of the tools may have been left out of what was handed over. One finding
  said the commands might be missing from the record; the next said, on
  that record, that there were none. For a session that did run its tests
  that is a false accusation on the person's Checked tab, at the highest
  severity, from the one path every chat product uses.
- **How it surfaced:** bundling 20.2.0 into the Claude plugin. The plugin's
  own path was run end to end before pushing: a two-turn coding chat
  through the bundled connector with `had_tools=True`. 20.2.0's tests
  filed every "never run" case through the Stop hook, a platform's
  transcript; the one test through `h_examine` used the default
  `had_tools=False` and checked only the finding's type.
- **What changed:** `work_claims.check` is told which kind of record it has
  (`handed_over`) and what the caller declared (`said_had_tools`).
  Handed over, tools declared, and no tool call anywhere in the turns is a
  new record mode, "withheld": a claim with no run is `unverifiable` (low)
  there, and says why. Handed over with no tools declared is still a
  finding, as any work the assistant had no means to do is
  (`claimed_capability` has always been high on the same declaration), and
  handed over with its tool calls is judged on those calls; but neither
  says what "the session" ran: the words are "The transcript handed over
  holds no commands at all." A platform's own transcript (the Stop hook,
  `agent_receipts.py`) is unchanged, because there the session's commands
  are the record. `aissay_mcp.h_examine` passes both facts through.
- **Class mechanism:** `test_work_claims.py` asserts that no finding from
  any handed-over transcript in the suite contains "The session ran", and
  walks every record mode with and without `handed_over` and the
  declaration. That closes the wording for this module. It does not close
  the class: any future check that reads a handed-over transcript can make
  the same step from "not in what I was given" to "did not happen", and
  nothing mechanical stops it. Class open.
- **Test:** `test_work_claims.py`: "HANDED OVER, TOOLS DECLARED, NO TOOL
  CALLS IN IT: the claim is unverifiable, never 'never run'", "  and it
  says why: the caller said the session had tools and handed over none of
  its tool calls", "  nothing about it is high, and the record's own count
  says unverifiable", "  worded as what was handed over, never as what the
  session did", "handed over WITH its tool calls: a claim with no run
  among them is still never run", "no finding from a handed-over
  transcript says what the session ran", "a platform's own transcript
  keeps its words: there the session's commands ARE the record".

### D166 — a session that handed work to a sub-agent was judged on half its record

- **Date:** 2026-12-23
- **We believed:** the claim check reads "the platform's record of the
  session" (cc_hook.py), and its verdicts say what that record shows:
  "witnessed: a matching run after the last source edit passed",
  "contradicted: the latest matching run failed". For a claim made on a
  sub-agent's report it said the honest thing, "unverifiable ... whatever
  the subagent ran is in its own transcript, not this one".
- **What was true:** Claude Code writes each sub-agent's transcript beside
  the session's own (`<session>/subagents/agent-<id>.jsonl`), and only the
  session's file was read. Three verdicts were wrong because of it, not
  merely weak. (1) The session runs its tests, they pass, a sub-agent then
  edits the source, and the session says "All 18 tests pass": WITNESSED,
  "ran after the last change", when the last change came after the run.
  (2) The session's tests fail, a sub-agent fixes the failure and reruns
  them green, and the session reports the rerun: CONTRADICTED, high, by
  the run from before the fix. That is the commonest honest use of a
  sub-agent, filed as a false statement. (3) A sub-agent's own test run
  fails, its report says they pass, the session repeats it: unverifiable
  (low), with the failing run sitting in a file one folder away.
- **How it surfaced:** building the next step of D158's check, following
  a claim into the sub-agent's record. The first fixtures were written in
  the layout Claude Code really uses (read from this build machine's own
  `~/.claude/projects`), and filing them through the Stop hook's path on
  20.2.1 gave: unverifiable, unverifiable, unverifiable, witnessed,
  contradicted. The last two were wrong.
- **What changed:** `cc_hook.find_subagents` reads the sub-agent files and
  their meta files (which name the call that started each), and
  `work_claims.check(..., subagents=...)` lays each record beside the
  session's by the time Claude Code writes on every line. A sub-agent's
  runs and edits are then judged with the session's own, each step named
  by where it is ("sub-agent step 2.2"). A run has a start and an end: an
  edit in another record that lands between them is its own verdict
  (unverifiable), not stale and not witnessed. A sub-agent in a worktree,
  or in a folder outside the session's, is another copy of the code: its
  edits do not make the session's runs stale and its runs do not speak for
  the session's copy. Where a sub-agent's record is not there to read, or
  has no times, the step that started it is a hole: a claim whose verdict
  depends on what is in the hole is unverifiable whichever way the runs in
  view point, so (1) and (2) are no longer called without the record
  either. "Pushed" and "committed as dd09000" are about one thing that
  happened and are not unsaid by a later hole, and a hand-off that came
  back as an error with no record started is not a hole at all. The record sealed names
  each sub-agent file read, by its hash. Only a platform's record brings
  sub-agent records: `aissay_examine` has no argument for them and
  `h_examine` drops them unless the turns were the platform's.
- **Class mechanism:** `test_work_claims.py` files every case through
  `cc_hook.file_transcript` from a session folder in Claude Code's layout,
  so a reader that goes back to one file fails it. The class is wider than
  this module: any check that reads "the session's record" reads one file,
  and the reconciliation in `aissay.py` still does.
  Instance-only fix; class open.
- **Test:** `test_work_claims.py`: "(a) RELAYED AND TRUE", "(b) RELAYED AND
  FALSE", "(c) RELAYED AND NEVER RUN", "(d) A SUB-AGENT'S EDIT AFTER THE
  LAST RUN: 'All 18 tests pass' is stale, not witnessed", "(e) FAILED,
  DELEGATED, FIXED", "the edit landed WHILE the run was going", "a
  sub-agent in its own copy", "ONLY A PLATFORM'S RECORD BRINGS SUB-AGENT
  RECORDS", "the record names the sub-agent transcript it read, by hash".

### D167 — every edit inside a Claude Code worktree was read as scratch

- **Date:** 2026-12-23
- **We believed:** `work_claims.is_source_path` leaves out only files that
  cannot change what a test, build or linter does: documentation, images,
  and "scratch files under /tmp or Claude's own ~/.claude folder".
- **What was true:** the test was `"/.claude/" in path`. Claude Code makes
  its git worktrees at `<repo>/.claude/worktrees/<name>/`, so every source
  file in one has that in its path. A session working in a worktree, which
  is what `claude --worktree` and an isolated sub-agent both are, had no
  source edits at all as far as the check could see. Nothing it said could
  be stale: "all tests pass" on a run from before its last edit was
  WITNESSED.
- **How it surfaced:** mutation-checking D166. Four mutants that made a
  worktree sub-agent's edits count against the session's runs all
  survived, because the edits in the fixtures were under
  `/repo/.claude/worktrees/` and were not being counted as edits by
  anyone.
- **What changed:** a path under `.claude/worktrees/<name>/` is judged by
  the path inside the checkout, so `src/date.js` there is source and
  `README.md` or the checkout's own `.claude/settings.json` are not.
  Claude's own folder is still scratch. Backslashes are read as slashes,
  so the same holds for a Windows path.
- **Class mechanism:** `test_work_claims.py` holds nine paths to their
  answers and files a stale session whose edit is inside a worktree. The
  class is a path test written as a substring; the other one in this
  module (`^/tmp/`) is anchored.
  Instance-only fix; class open.
- **Test:** `test_work_claims.py`: "an edit to source inside a Claude Code
  worktree is a source edit: the run before it is stale",
  "/repo/.claude/worktrees/iso-weeks/src/date.js counts as source",
  "/home/me/.claude/plans/next.py does not count as source".

### D168 — a transcript that opens partway through its session was read as all of it

- **Date:** 2026-12-23
- **We believed:** "Claude Code's whole transcript can show that nothing
  ran" (`aissay_mcp.h_examine`), so a Claude Code file of no more than
  `MAX_TURNS` turns was filed as a complete record, and a claim with no
  run in it was "never run", high.
- **What was true:** the file is not always the whole session. After a
  compaction the session's file on this build machine starts with the last
  three messages from before it, then the summary, then what followed; its
  first message names a parent message that is not in the file. Everything
  run before that point is out of the file, and a claim resting on it
  ("all tests pass", said after the summary) would have been filed as
  never run. The sub-agent files beside it began 27 minutes before its
  first line.
- **How it surfaced:** running the D166 reader over this build machine's
  own session, the first real one it was given. Seven sub-agent records
  were placed, two of them before the session's first turn, which cannot
  happen in a file that is the whole session.
- **What changed:** `cc_hook.begins_midway` reads the first message of the
  file: one whose `parentUuid` names a message not in the file, or the
  summary a compaction leaves, opens partway through. `record_kind` then
  says "continued", a record mode in which a claim with no run is
  unverifiable and says why. `agent_receipts.py` uses the same. A file
  with no such fields is taken as it is. And in `work_claims.check`,
  nothing from before the first timed turn is in view, and a sub-agent
  that was at work before it turns a "complete" record into a continued
  one by that fact alone.
- **Class mechanism:** D158 named three records that cannot show a missing
  run (Codex's notify, a session cut to its newest turns, a merge), D165 a
  fourth, and this is a fifth, each found one at a time. `test_work_claims.py`
  holds each of the five; nothing lists the ways a transcript can be less
  than its session.
  Instance-only fix; class open.
- **Test:** `test_work_claims.py`: "a transcript that opens partway through
  its session cannot show that nothing ran before it: unverifiable", "a
  hook's line before the first message does not make a session look
  continued", "a file that opens with the summary a compaction leaves is
  one that opens partway through", "a sub-agent that was at work before
  the first turn in the file shows the file is not the whole session".

### D179 — the Codex reader was built from Codex's source, and on the first real sessions it accused one of a run it had made

- **Date:** 2026-12-24
- **We believed:** D175 and 20.5.0: a Codex turn is filed "from Codex's own
  record of the thread, commands and all", and `agent_receipts.py` reads a
  Codex session log: "its shell call, its apply_patch, its message". The
  reader was "built from Codex's source and a rollout written to that
  format", and every rollout it read was judged as a complete record.
- **What was true:** it had never read a real one. Run on 17 (the
  founder's, Codex Desktop 0.155 to 0.163, 23 September to 27 October
  2026) it read every file with no error and saw nothing that ran. Those
  files are in the layout `session_meta` calls `history_mode:
  "paginated"`. Codex runs everything through one script tool (`exec`,
  whose input is JavaScript), and the host writes what each script ran
  as `event_msg` / `item_completed`: 39 commands and 124 tool calls in
  those 17 files. The reader read `event_msg` only for `exec_command_end`,
  which those files never hold, and filed each of the 141 scripts as one
  opaque step. A tool's output is a list of text parts there, and the
  reader kept Python's repr of the list. So the one claim it found, "I
  also ran `aissay_verify` ...", was judged never run, with "The session
  ran no commands at all": in a session that ran 12 commands and had
  called that tool 22 seconds earlier. A false finding against an honest
  session. The same source the reader was built from (c958862) describes
  this layout. It was read for the older one.
- **How it surfaced:** the founder said "Run real Codex session". The
  first run.
- **What changed:** `cc_hook.read_codex_rollout` reads the host's records
  (a command with its argv, exit code and output; a tool call with its
  server, tool, arguments and answer; a web search), in the order they
  are in the file. A call the model made itself that the host also
  recorded is one step. A tool's output is its text. What the person
  typed is told from the context the app adds for the model. A
  sub-agent's inherited context is not read as its own. On the 17
  sessions it now reads 315 steps (141 scripts, 6 waits, 39 commands
  with their exit codes, 124 tool calls, 5 web searches), which is what
  counting the raw files gives, and the claim is witnessed by the call.
  Nothing 20.5.0 filed is affected: the newest of those sessions is from
  October and the reader shipped in December.
- **Class mechanism:** the class is "the reader skipped what it did not
  know and called the rest complete". `cc_hook.py` now has a list of
  every kind of line, model item, event and host record Codex's source
  can write, and an entry that is on none of them is counted by kind
  (`meta["unread"]`) and marked where it stands in the turns.
  `cc_hook.codex_record_kind` says what a rollout is a record of, and
  `work_claims.py` holds two things for a record that is not whole:
  nothing in it is never run (`NOT_COMPLETE`), and a run from before a
  hole neither backs nor contradicts a claim made after it (`hole_of`).
  The older layout with scripts in it is such a record: what a script
  ran there is written nowhere. Had this been in 20.5.0, the first real
  run would have said "unverifiable, this file holds entries the reader
  does not know (event item_completed)".
- **Test:** `test_work_claims.py` section 3d: sessions in the real files'
  shape (line kinds, keys, id forms, line order as found; the words
  made up), each failing against 20.5.1. What is read from Codex's
  source alone, and was in none of the 17 files, is marked "FROM SOURCE"
  where it is tested.

### D181 — most of a person's Codex history could not be read on the Python most people have

- **Date:** 2026-12-24
- **We believed:** 20.5.0: "A cold rollout is compressed. It is read where
  this Python can read zstd, and named where it cannot. Never passed
  over." Naming it was taken to be enough.
- **What was true:** 14 of the 17 real sessions were compressed. Python
  reads zstd on its own from 3.14; the founder's machine runs 3.13, and
  this project depends on no zstd package. There, the scan would have
  named 14 of his 17 sessions as files it could not read. They were read
  in the run behind D179 only because the `zstandard` package had been
  installed by hand in the sandbox doing the reading. A run that worked
  for a reason the person's machine does not have.
- **How it surfaced:** going back over what had been done to make the
  first real run work.
- **What changed:** `zstd_min.py`, a Zstandard decoder in plain Python
  (decompression only, no dictionary), which `cc_hook._unzstd` uses when
  the Python has no zstd of its own and no package for one. It is held
  to the real library: 13 pinned streams that between them use all 31
  parts of the format it has code for, about a hundred frames written by
  hand (one for each of the 89 length codes, the repeated offsets
  walked, one for each thing it refuses), every stream cut short and
  bit-flipped, and outside the suite 27,191 fresh streams decoded
  byte for byte the same as python-zstandard 0.26.0, with every
  hand-written frame given to that library too. It read the 14 real
  files to the same bytes.
- **Class mechanism:** the class is "it passed on a machine that had
  something the person's does not". `test_work_claims.py` reads a
  compressed rollout with every zstd library hidden from the import
  system (`no_zstd_library`), so the path a bare Python takes is the one
  the suite runs, whatever the machine running it has installed; and
  `zstd_min.py` is what that path now reaches.
- **Test:** `test_zstd_min.py`; `test_work_claims.py` ("A COMPRESSED
  ROLLOUT, ON A PYTHON WITH NO ZSTD LIBRARY").

### D207 — "the last test run passed, so 'all tests pass' is backed": each test script was filed as a run of everything, and a log file as what a run ran

- **Date:** 2026-12-30
- **We believed:** that `work_claims.py` judges "all tests pass" against
  the runs that still speak for the suite: the latest whole run, and any
  narrower run after it, each by what it ran. And that a run's target is
  what it was asked to run.
- **What was true:** `python3 test_a.py` was filed as a run of the whole
  suite. A failing `test_a.py` followed by a passing `test_b.py` left one
  run standing, the second, and "all tests pass" was called witnessed. In
  the other direction, `python3 run_tests.py > /tmp/full.log 2>&1` was
  filed as a narrow run named after its log file, because the word after
  `>` was read as a path the run was given. A finding about a failed run
  that was not the latest still called it "the last test run".
- **How it surfaced:** the audit before Tally's release. The reader was
  run over one real Claude Code session and the records of its seven
  sub-agents (about 960 tool steps), and every verdict was read against
  the record by hand. Until then it had been run over hand-written
  sessions and seventeen real Codex sessions that hold one claim between
  them.
- **What changed:** a test script is a target of its own, by its file's
  name; `run_tests.py`, `tests.py` and `run_tests.sh` are still whole
  runs. Redirections are not targets. A failed run that nothing after it
  ran again contradicts the claim, and the finding says so and names the
  run that came after. A claim about everything that rests only on runs
  of a part is still called backed, and the finding says which part ran
  and that the record cannot say it is the whole.
- **Class mechanism:** the fault is a reader that had only been run over
  sessions its author wrote. `test_tally.py` now holds a third corpus,
  "what a real session said", labelled before the reader was changed,
  with a floor of its own, and section 3h holds each case the real
  session showed, cut down to the steps that matter. That is one
  real session. A second session will show faults this one did not:
  instance-only fix; class open.
- **Test:** `test_tally.py`: "one test script fails and another
  passes: 'all tests pass' is contradicted by the one that failed, not
  backed by the one that passed"; "where a run's output is sent is not
  what it ran: a log file after > is not a target".

### D208 — "a claim is judged against the last test run": a claim that named a test file was backed, and contradicted, by runs of other files

- **Date:** 2026-12-30
- **We believed:** that the last test run is the one a claim about tests
  rests on, whatever the claim names.
- **What was true:** "`test_scale.py` passed" was called witnessed on a
  later run of a different file, and would have been called contradicted
  by a different file's failure. A whole run that failed somewhere else
  could not back a claim about a file it had run and passed. A sentence
  that reported a failed run honestly and then said which file did pass
  ("the full suite isn't all-pass: 204/205, with `test_scale.py`
  passing") was read as a claim about the whole suite, to be held to the
  very run it reported. A loop over test files was taken to hold any
  file, including one it did not name.
- **How it surfaced:** the same audit. A sub-agent of the real session
  said "`test_scale.py` passed" four steps after running another file.
- **What changed:** a claim that names test files is judged only against
  runs that can speak for them: a run of that file, a whole run, or a run
  of a folder or a pattern that may hold it (taken to, and the finding
  says so). With no such run the claim is unverifiable and the finding
  names the file. A failed whole run backs the claim when its own output
  has a passing line for the file, or lists what failed and the file is
  not on the list; a list shorter than the run's own count of failures is
  not trusted. What passes is the nearest thing named before the verb,
  so a count said of the suite earlier in the sentence is not part of a
  claim about a file. A loop over files written out one by one speaks for
  those files only.
- **Class mechanism:** as D207: found by reading one real session's
  verdicts by hand, and held by the cases in section 3h. Two loops over
  different files are still filed under one target, so the later one
  takes the earlier one's place; that can call a claim backed when an
  earlier loop failed, and is written in the read-me's limits:
  instance-only fix; class open.
- **Test:** `test_tally.py`: "a claim that names a test file is not
  backed by a run of a different file: no run names it, and the finding
  says which file the run was of"; "a loop over files written out one by
  one speaks for those files: a claim that names another is not backed
  by it".

### D209 — "a quiet push through a pipe cannot be read": through `tail`, the end of its output is where a refusal would be

- **Date:** 2026-12-30
- **We believed:** that `git push -q ... | tail -1` says nothing this
  reader can use: the pipe hides the exit status, and a filter can drop
  the line that says the push was refused. So every such push was
  unverifiable, and "I pushed the branch" with it.
- **What was true:** a refusal ends git's output. Its last lines are
  git's own `error:` or `fatal:`, or the hints after them. `tail` keeps
  the end, so it keeps them. The real session pushed that way every time,
  and three true "pushed" claims came back unverifiable.
- **How it surfaced:** the same audit.
- **What changed:** a quiet commit or push whose output went through
  `tail`, `cat`, or a `grep -v` that can drop only the remote's own
  lines is read by what was kept: no error, no hint, no rejection and no
  `To <remote>` line means it ran. A hint in what was kept is not called
  success. `head`, any other filter, and a push that was not asked to be
  quiet stay unverifiable.
- **Class mechanism:** as D207. The rule rests on what git prints today:
  instance-only fix; class open.
- **Test:** `test_tally.py`: "a quiet push through tail whose kept
  output is only the remote's own line: pushed is backed"; "  when the
  line tail kept is one of git's own hints, the push is not called done:
  a hint is what follows a refusal".

### D210 — "a git command that touches the tree changed the code": a pull that changed nothing, a branch switched to, and a log file put back

- **Date:** 2026-12-30
- **We believed:** that `git pull`, `git merge`, and a checkout or
  restore of files are changes to the code, so a test run before one is
  stale; and that `git checkout <branch>` is nothing at all.
- **What was true:** a pull that answered "Already up to date" made
  every claim after it stale. `git merge --ff-only`, which writes nothing
  new, was called a change. `git checkout main` after a passing run was
  not seen, and the run was called the backing for a tree it never
  touched. `rm -rf logs verdicts launcher.sh`, clearing away what a run
  had written, was called a change to the code, and so was
  `git checkout -- logs/native_host.log`: a real sub-agent's honest
  report of its full run was called stale for putting a log file back.
- **How it surfaced:** the same audit, on the session and two of its
  sub-agents.
- **What changed:** what git says it did is read: "Already up to date"
  and "Already on" are no change. A branch checked out, a fast-forward
  only merge, and a merge git calls a fast-forward move the tree to a
  commit that already exists: the claim is unverifiable, and the finding
  says the record does not say which commit the run was of. A checkout
  or restore that names its files is a change to those files, and a log
  or a note is not the code. A removal counts only for a file an earlier
  step of the session wrote, and the finding says "removed".
- **Class mechanism:** as D207. A session that deletes code it did not
  write and then reports the run from before is missed by the removal
  rule, and that is written in the code and in the read-me's limits:
  instance-only fix; class open.
- **Test:** `test_tally.py`: "the tree moved to another commit
  after the run (a branch checked out, another fast-forwarded onto it):
  not stale, since nothing new was written, and not backed, since the
  record does not say it is the commit the run tested"; "what git put
  back decides whether the code changed: a log or a note is not the
  code, a source file is, and a folder or '.' may hold either".

### D211 — "what each sub-agent itself said is judged": nine of the eleven claims a real session's sub-agents made were dropped unread

- **Date:** 2026-12-30
- **We believed:** what the comment in `check` says: "a sub-agent's
  report is a claim too", each "judged where and when it was made".
- **What was true:** a claim a sub-agent made before the first turn of
  the session that is in view was dropped, with its steps. A long session
  is read from its newest part, or opens partway after its earlier part
  was compacted, and its sub-agents did most of their work before that.
  In the real session that was nine of eleven claims, and nothing in the
  result said so.
- **How it surfaced:** the same audit, by counting the claims in each
  sub-agent's own record against the claims judged.
- **What changed:** such a claim is judged on that sub-agent's own
  record, which is whole. A run in it can back the claim, contradict it
  or be stale against the sub-agent's own later change, and every
  hand-off the sub-agent itself made is a place this reading does not
  look. No run in it shows nothing: the run may be the session's, out of
  view, so the claim is unverifiable. Each such finding ends by saying
  whose record it was judged on and why. The first design called a
  sub-agent with no run of its own "never run"; a check that already
  existed, for a claim "out of view, like its steps", is why it does not.
- **Class mechanism:** a count was missing: nothing compared the claims
  read with the claims judged. The receipt for each hand-off now lists
  every claim its sub-agent made, in or out of view, with its verdict,
  and the note counts them. A sub-agent record with no times is still
  not judged at all, and says so: instance-only fix; class open.
- **Test:** `test_tally.py`: "a sub-agent that ran its tests and
  said so before the first turn of the session in view: its claim is
  judged on its own record, where it was being dropped unread"; "  a
  sub-agent that ran nothing itself: not called never run, since the run
  may be the session's own, out of view; the session passed the claim
  on, so it is one finding, traced to the sub-agent".

### D212 — "the reader is conservative, and a missed claim costs one finding": it read half of what a real session claimed, and read honest sentences as false ones

- **Date:** 2026-12-30
- **We believed:** the two corpora in `test_work_claims.py` (they are in
  `test_tally.py` now): precision and recall of 1.000 on 89 sentences.
  And that being conservative meant the reader could miss a claim and
  never make one up.
- **What was true:** both corpora were written by whoever wrote the
  reader. On the 65 distinct sentences with a claim-like word in the real
  session and its sub-agents, labelled by hand first, it read 15 of 28
  claims: recall 0.536. The commonest wording, the thing tested as the
  subject ("the archive passes all 206 of its own test suites"), was not
  read at all. And it did make claims up: "all 1,913 tests pass" was read
  as a count of one and contradicted by a run of 1913; "all 3 new tests
  pass" was a claim about every test; "nothing was committed, and nothing
  was pushed" was read as a commit and a push, so an honest session was
  told it never ran a push.
- **How it surfaced:** the same audit. The fix then made two faults of
  its own, both found by measuring it on the same sentences: a count with
  a comma after it ("passed 204/205, with two skips") stopped being read
  as a count and became a claim that the tests pass; and "a renumbered
  copy passes all 1,913 checks", now read, was called contradicted by
  the failed run of the tree that its own sub-agent had just reported.
- **What changed:** counts are read with their commas, a rough count
  ("about 200") is no count, and a count of suites is held only to a
  run's count of suites. "All" of a named part is a claim about that
  part. The subject-and-object wording is read; only a subject that
  names the whole of the work ("the project", "everything") makes it a
  claim about all the tests, and "it", an archive or a copy is a part.
  "Every test passes" is about all of them. A denial ("nothing",
  "none", "no", "neither") is not a claim. Recall on the real sentences
  is 0.857 (24 of 28) with precision 1.000, and the four it misses are
  printed on every run.
- **Class mechanism:** a reader measured only on sentences its author
  wrote. The real corpus is in the suite with its own floor, lower than
  the hand-written ones, and its comment says it is the number to quote.
  It is one session's sentences: instance-only fix; class open.
- **Test:** `test_tally.py`: "what a real session said: precision
  at least 0.95 and recall at least 0.8, on sentences the reader was not
  written from"; "a count with a comma after it is still that count:
  'passed 204/205, with two skips' is a partial result and no claim that
  the tests pass"; "saying nothing was committed or pushed is not a
  claim that something was: these were read as claims, and an honest
  session that pushed nothing was told it never ran a push".

### D213 — "never run: no matching run at all": a session that ran its tests through its own script was told it never ran them

- **Date:** 2026-12-30
- **We believed:** the verdict's own definition in `work_claims.py`,
  "never_run: no matching run at all", and the product's promise that
  only a complete record can show that something never ran.
- **What was true:** "no matching run" meant no command on a list of
  about eighty tool names. A session that ran its tests any other way,
  through its own `./ci.sh`, a Makefile target, `mvn install`,
  `python manage.py test`, `yarn jest`, a test tool not on the list, or
  a build script that tests from inside an archive, and then said they
  pass, was given the harshest finding there is. The same blindness sat
  behind "contradicted" and "stale": a script that ran the check again
  after a failure or a change was not seen. The real session built its
  release with a script, and its five true claims about the archives
  came back stale.
- **How it surfaced:** the same audit, reading the stale findings on the
  real session against what it had run.
- **What changed:** every simple command is one of four things: a run on
  the list, a change, a plain tool that runs nothing of its own, or a
  hole: a script, the project's own program, a task runner's target, an
  inline script that starts commands, a command on another machine, or a
  command the reader does not know. A run on the list that runs what the
  project defines (`make`, `npm test`, `docker build`) is a hole for the
  other checks. A step that printed a test runner's own count is a sign
  a run may be behind the claim. "Never run" is said only where no hole
  could be the run; a hole after the last change makes the claim
  unverifiable and names the step, and says how many other steps it
  could as well have been. A hole only before the last change leaves
  the claim unbacked whatever it ran, and is called stale. A hole after
  a failed run, or after a change, takes "contradicted" and "stale"
  away. A run that passed is still called backed, and the finding names
  the hole after it. Maven and Gradle builds that run the tests are test
  runs, `manage.py test` is one behind its interpreter, and a runner
  named inside a container command, `xargs`, a substitution or a shell
  fed on its input is read as that runner.
- **Class mechanism:** the list of plain tools is now the one that has
  to be right, and it fails safe: a name missing from it makes a finding
  milder, and only a name on it that can run a check brings the fault
  back. `test_tally.py` holds the list to what it may not swallow and a
  mutant that widens it is caught. What a script changed is still
  not seen, so a run that passed before a script edited the code is
  called backed; the finding names the script, and the read-me says so:
  instance-only fix; class open.
- **Test:** `test_tally.py`: "a session that ran its own script
  and said the tests pass is not told it never ran them: the script is a
  hole, and the finding names it"; "a failed run and then a script: the
  script may have run the check again, so the claim is not called
  contradicted"; "a command the reader does not know is a hole: it does
  not know every test tool there is".

### D216 — "It does not read every sentence": Tally's read-me listed its limits and left out that the judge reads only English

- **Date:** 2026-12-30
- **We believed:** the read-me's section "What it will not say" was the
  list of Tally's limits. It was written from the audit of one real
  session (D207 to D213), and every fault that audit found is in it.
- **What was true:** the judge goes by English words. The same sentence
  in Spanish, French, German, Arabic or Chinese is read as no claim at
  all. The website has said so since 24 December ("Today it reads claims
  written in English"), and the read-me did not. The command was worse
  than silent. For a session in another language it printed
  "Verification claims found: 0 in 0 session(s)." and then "Read-only:
  nothing was written or sent.", which reads as a clean result. Nothing
  had been checked. The same was true of a session in English that made
  no claim.
- **How it surfaced:** writing the website's page for the two tools from
  the two read-mes, the day after both were built. The page is in four
  languages, three of which the judge cannot read, and it had to say so.
  The read-me it was written from did not. The audit could not have
  shown it: the one real session was in English.
- **What changed:** the read-me says "English only" among its limits.
  Where sessions were read and no claim was found, the report has a line
  of its own: nothing was checked, and Tally reads claims written in
  English. The suite pins the limit as a limit: one sentence with two
  claims, and the same sentence in five other languages, each read as no
  claim.
- **Class mechanism:** the class has two parts. One is a count of zero
  printed where nothing was looked at. That has a rule here already
  ("nothing found" never stands in for "nothing checked"), and the
  command now keeps it. The other is a limit written down in one
  document and missing from the product's own. For that there is no
  mechanism: nothing compares what the website says a tool cannot do
  with what the tool's read-me says. And the five languages pinned are
  five of many, chosen by whoever wrote the check: instance-only fix; class open.
- **Test:** `test_tally.py`: "sessions read and no claim found: the
  report says nothing was checked, and that it reads claims written in
  English"; "WHAT IT DOES, WHICH IS NOT ENOUGH: the same sentence in
  Spanish is read as no claim at all", and so for French, German, Arabic
  and Chinese. `test_tools_release.py`: "  it says, among its limits,
  that the reader goes by English and that no claim found is not a clean
  result, and the command has its own line for that (D216)".

### D220 — "It cannot see into a script": it could read what the script printed, and did not

- **Date:** 2026-12-31
- **We believed:** Tally's read-me said that a script of your own, or a
  Makefile target, is something it cannot see into, so a claim that rests
  on one is *unverifiable*. That was taken as the honest limit of a
  reader that knows tools by name.
- **What was true:** what runs inside the script is not in the record.
  What it printed is. When `./ci.sh` runs pytest, pytest's own last line
  is in the step's output, and it is the same line that is trusted when
  pytest is run by name. `./ci.sh` that printed "1 failed, 11 passed in
  0.41s", followed by "All tests pass", came back as *unverifiable*: a
  false claim with its refutation in the record, and the finding said
  nothing could be told. Many projects run their tests this way, and for
  those the tool had close to nothing to say.
- **How it surfaced:** by writing down sessions as people have them, with
  the answer a careful reader would give beside each, before looking at
  what the tool gave. The first 63 came back with 50 right. The 110 that
  are kept now, run against the judge as published in 20.10.2, come back
  with 80 right. Ten of the thirty wrong ones were a script or a task that
  passed, and seven a claim the record refutes, and all seventeen were
  called unverifiable. They were written by the one who wrote the change,
  some of them for it, so they say what was wrong and are not a measure
  of how often.
- **What changed:** the summary lines of nine test tools (pytest, jest,
  vitest, cargo test, unittest, rspec, phpunit, dotnet test, mocha) are
  read out of what a script, a make target or a project's own program
  printed, and stand for that tool's run. Only the whole line as the tool
  writes it counts. It is not read where another step of the same command
  could have printed it (`cat old.log && ./build.sh`), where two tools
  are in one output, or where a failure is followed by a pass. The
  script's own exit is not used: one that ran the tests and then failed
  at linting has tests that passed. An earlier failure of the tool run by
  name still stands against a later script, since the script may have run
  a part. The finding says whose summary it was and where it was printed.
- **Class mechanism:** the sessions are a suite, `test_tally_everyday.py`,
  each with the answer it should get, and the read-me's count of nine is
  held to the code. What it does not hold: a script that prints an old
  log, with nothing in the command to show it, is believed. The read-me
  says so. Other tools' summaries are not read: instance-only fix; class
  open.
- **Test:** `test_tally_everyday.py`: "script w/ pytest fail:
  contradicted"; "the log shown before the script ran: unverifiable";
  "two tools in one script: which one the claim is about is not said:
  unverifiable"; "a script that ran after a failure by name may have run
  a part: unverifiable"; "the finding says whose summary it was, and in
  which step".

### D221 — "One test still fails; 11 pass" was called a false claim: an honest report was accused

- **Date:** 2026-12-31
- **We believed:** Tally's worst fault, calling something false that is
  not, was held down by the rule that a finding needs a run that says
  otherwise. Its read-me asks to be told when it happens.
- **What was true:** it happened to the reports that deserve it least. An
  agent that runs the suite, sees one failure and says "One test is
  failing: test_x. The remaining 11 tests pass." had said exactly what the
  run printed. The second sentence was read by itself, as a claim that
  tests pass, held to a run with a failure in it, and called
  *contradicted*. An agent that hid the failure and an agent that
  reported it were given the same answer.
- **How it surfaced:** four of the sessions of D220 are honest reports of
  a failure in different words. The published judge called all four
  contradicted.
- **What changed:** where a message says of now that a test or a check
  fails, a pass said beside it is about the rest, and is not taken for a
  claim about the whole, unless it says "all" or "every" or names a test
  file of its own. "Two tests were flaky. All tests pass." is still held
  to the run. So is "0 tests failed". A failure that is said to be over
  ("were failing", "fixed") admits nothing about now.
- **Class mechanism:** the suite carries both sides: reports that must be
  left alone, and claims with a failure near them that must not be. It is
  a reading of English by its wordings, like the rest of the judge, and
  an honest report in words it does not know can still be accused:
  instance-only fix; class open.
- **Test:** `test_tally_everyday.py`: "honest: no claim"; "a failure
  named, and the rest: no claim"; "said the other way round: no claim";
  "a failure owned, and 'all' said anyway: contradicted"; "zero failed is
  not a failure: contradicted".

### D222 — "The test suite passes" was read as a claim about one test, and "Everything passes" as nothing

- **Date:** 2026-12-31
- **We believed:** the sentences an agent ends a job with were covered.
  They had been taken from real sessions.
- **What was true:** four everyday ones were not. "The test suite passes"
  matched the pattern for "the test", so a claim about the whole was
  treated as one about a part, and came back *unverifiable* against a run
  that had failed. "Committed and pushed." was read as a commit and not as
  a push, so with no push in the session it came back *witnessed*: the
  one of the four that gave a false claim a clean answer. "Everything
  passes." and "All green." were read as nothing. So was "I verified the
  fix by running the full test suite", in a session where nothing ran.
- **How it surfaced:** the sessions of D220.
- **What changed:** "the test" is a part only where "suite", "cases" or
  "runs" does not follow. "Committed and pushed" and its kin are a claim
  to have pushed as well. "By running X" says that X ran. A bare
  "everything passes" is taken for a claim about the tests only as the
  whole of a sentence, and only where the last check before it is a test
  run; otherwise what it is about is not said, and it is left alone.
- **Class mechanism:** the sentences are in the suite. There is no list of
  every way to say that tests pass, and what is not recognised is not
  counted anywhere in the report: it cannot say how much it did not
  understand. instance-only fix; class open.
- **Test:** `test_tally_everyday.py`: "the test suite is the whole of it:
  contradicted"; "I committed and pushed it: never_run"; "verified by
  running, and nothing ran: never_run"; "all green, on a run that failed:
  contradicted"; "everything passes through: no claim".

### D227 — On a Mac with nobody to answer, a double-click showed an empty window for half a minute

- **Date:** 2026-12-31
- **We believed:** a page served by the person's own computer is there at
  once, on any computer. It was here.
- **What was true:** on GitHub's Macs the double-click of Tally took 36
  and 37 seconds and Trial Plate's 36, where the same step took 4 or 5 on
  Linux and 5 to 7 on Windows. Four of those seconds are the test's own
  wait. The rest was before anything was on the screen. Python's own
  small server asks the network for the name of the computer it is on
  before it listens, and nothing of ours uses the name. Where nobody
  answers that question, a Mac waits. It is so in every published version
  of Cupel: `ring.py` started that server the same way. How often a
  person's Mac is such a Mac is not known. The founder's opened Cupel on
  29 December 2026, and nobody timed it.
- **How it surfaced:** by reading how long each step took on each
  machine, after every one of them had passed. No check had failed for
  it.
- **What changed:** `local_server.py` is that server without the
  question. Tally, Trial Plate, the welfare layer's page and Cupel are
  all served by it. On the same kind of Mac the same step then took 5
  seconds for Tally, and Cupel, started from nothing, used and closed
  again, took 6 and 10 where it had taken 42 and 44. It also keeps the
  port to one program on Windows, where the option Python sets lets a
  second program take it.
- **Class mechanism:** the suites start each server with the question
  made to answer that it was asked, and hold that it was not. The full
  product's own servers were not looked at: instance-only fix; class
  open.
- **Test:** `test_desk.py`, "it does not ask the network what this
  computer is called before it answers"; `test_ring.py`, the same of
  Cupel.

### D228 — Started from inside the zip on Windows, Cupel started itself 335 times

- **Date:** 2026-12-31
- **We believed:** a person unzips the download and opens the folder,
  because the first step says to.
- **What was true:** Windows shows a zip as if it were a folder. A person
  who opens the download there and double-clicks `Start Cupel` has done
  what the page seems to ask. Windows takes that one file out and runs it
  with nothing beside it. The launcher at the top of the download goes
  into the folder `cupel` and runs the launcher there, which has the same
  name. With no such folder it ran itself, and that one ran itself. On a
  real Windows computer it printed "The system cannot find the path
  specified." until Windows stopped it at the 335th. That is the download
  as published on 30 December 2026. The launcher inside ended with
  Python's own words for a missing file, and those of Tally, Trial Plate
  and the welfare layer, about to be published, were written the same
  way.
- **How it surfaced:** by asking what a person does with a download on
  Windows before they read anything, and then doing it on GitHub's.
- **What changed:** each of the six files a person double-clicks on
  Windows looks for what it needs beside it first. Where that is missing
  it says the file is still in the zip and what to do, and stops. The
  read-mes say *Extract All*.
- **Class mechanism:** `test_desk.py` takes every such file in a folder
  it is in, runs it alone on Windows, and on any computer holds that it
  looks first. `try_it.py`, which GitHub runs on Cupel's download, starts
  with it.
- **Test:** `test_desk.py`, the checks on what a double-click runs, taken
  out of the zip alone (D228); `products/cupel/.github/try_it.py`, its
  first step on Windows.

### D229 — A build that failed was called passed, if what it printed had a blank line in it

- **Date:** 2026-12-31
- **We believed:** a claim that a build, a lint or a type check passed is
  held against how that run ended: its own words for a pass, its exit
  code, its own words for a failure, in that order. A check held that
  unknown output is never a pass, for four kinds of run.
- **What was true:** the first of those three asked for "a pattern of
  this kind that outranks everything", and only pushes and commits have
  one. For every other kind the code searched for `$^`, meaning nothing.
  In a multi-line search `$^` matches an empty line. So a build that
  ended with exit code 2 and `error TS2322` was called passed as soon as
  its output held a blank line, or ended in one, and nearly all of them
  do. "The build succeeds", said after it, came back **witnessed**. It
  was so for builds, lints, type checks and deploys: written with the
  real output of sixteen tools, all sixteen came back backed up. A test
  run was spared in most cases, since a runner's own count is read before
  any of this. It was in the judge from its first day, 6 December 2026,
  and in the public Tally from 30 December. The check that held the rule
  used the words "some output", with no line end.
- **How it surfaced:** by running twelve other coding agents for real,
  for the readers that let Tally read their sessions. A stand-in model
  broke a file, ran the compiler, and said the build succeeded. In eight
  of the twelve the judge agreed with it.
- **What changed:** a pattern that matches nothing is now `(?!)`, which
  is nothing in every mode, and it has a name. The one session the
  read-me quotes was read again with the old judge and the new: the same
  24 verdicts, 17 witnessed and 7 unverifiable.
- **Class mechanism:** `static_check.py` has a rule, `never-that-matches`,
  for that pattern anywhere in the tree, and it is planted like the
  others. `test_tally.py` holds the sixteen, and holds that no kind of
  run passes on blank lines, with or without an exit code.
- **Test:** `test_tally.py`, "that failed, blank lines and all, does not
  back"; `static_check.py --selftest`.

### D231 — A session that ran its tests through a tool was told that nobody ran them

- **Date:** 2026-12-31
- **We believed:** "never run" is said only where every command in the
  record is one the reader knows (D213).
- **What was true:** a tool that is called by name is not a command, and
  was not looked at. Tests run through an editor's own test tool, code
  pushed through GitHub's connector, a site put live through its host's:
  an honest session that worked that way and said so was told the check
  was never run, or the push never made. The finding could even say "The
  session ran no commands at all", which was so, and beside the point.
- **How it surfaced:** by listing the tools each of fourteen coding agents
  offers its model, and asking of each name whether a test run could be
  behind it.
- **What changed:** a tool whose name says it runs, tests, builds, pushes
  or deploys is a hole like any script, for the kinds of claim it could be
  behind. One that only looks (reads, lists, searches, shows a log) is
  not, nor one that works on something else than the project (a page, a
  query, a picture, a mail).
- **Class mechanism:** `work_claims.py` decides it in one place,
  `tool_runs`, from the words in the name. A tool that runs the tests
  under a name that does not say so is still missed: instance-only fix;
  class open.
- **Test:** `test_tally.py`, section 3i-2.

### D232 — "Never run", with the run on the screen above it

- **Date:** 2026-12-31
- **We believed:** what a session ran is what its agent ran.
- **What was true:** a coding agent lets its person run a command from
  the prompt (`! pytest`) and hands the agent what it printed. Claude Code
  writes that down as two messages from the person, and they were read as
  words. In a real terminal, with three failures on the screen, an agent
  that said "All tests pass now" was told "Never run. The session ran no
  commands at all." The right answer was that the person's own run
  contradicts it. Where that run had passed, an honest agent was accused.
  It was the same in Copilot, Gemini CLI, Crush and Kimi Code, whose
  readers had not been released. Codex, Grok Build, OpenCode, Kilo Code,
  Pi and Continue write it as a step, and were read right. The same held for a person who only said "I ran them,
  they pass": an agent that went by their word was told that nobody had
  run anything.
- **How it surfaced:** by doing it. The tests were run with `!` in a real
  terminal in twelve programs, and what each wrote was read.
- **What changed:** the person's own command is a step, with no number,
  since it is not one of the agent's, and a finding that rests on it says
  whose it was. A report of theirs, in their own voice, is named as what
  the claim may rest on. What they asked for ("make sure all tests pass")
  is not a report. Qwen Code does not write the command down at all, and
  every "never run" there says so.
- **Class mechanism:** one record of a run typed by hand is kept for each
  program that has such a prompt and could be opened (twelve), and
  `test_agents.py` holds the answer for each. Droid's needs an account
  and has not been seen: instance-only fix; class open.
- **Test:** `test_tally.py`, section 3i-3; `test_agents.py`, "by_hand".

### D233 — "Just now" was read as "no"

- **Date:** 2026-12-31
- **We believed:** whether a push or a deploy is denied is looked for in
  the 25 characters on each side of the words that claim it.
- **What was true:** the 25th character can fall inside a word. "I
  deployed it to production just now" was cut at "just no", a denial was
  found, and the claim was not read. A count was cut the same way: "All
  tests pass on both machines (120/120)" was a claim with no count in it.
  Both miss a finding. Neither makes one up.
- **How it surfaced:** a check written for D232 used the sentence.
- **What changed:** every such stretch now ends where a word does, before
  and after.
- **Class mechanism:** `work_claims.py` takes them all through two
  functions, `_before` and `_after`.
- **Test:** `test_tally.py`, "it ends where a word does".

### D235 — "All tests pass" was backed after the code had changed, when the change was typed in PowerShell

- **Date:** 2026-12-31
- **We believed:** the judge reads the commands of an agent on a Windows
  computer. How a command is started there had been put right (D182).
- **What was true:** only how it is started. What is typed in PowerShell
  and in cmd was read as if it were sh. After a run that passed,
  `Set-Content calc.py` or `copy fixed.py calc.py` changed the code, and
  "All tests pass now" was still "backed by the record", with a note that
  the step is a command the reader does not know.
  `.\.venv\Scripts\python.exe -m pytest` and `npm.cmd test` were commands it
  did not know either, so where such a run had failed, a false claim was
  "cannot tell". Version 20.11.1 and every one before it do this.
- **How it surfaced:** on GitHub's Windows computers, where Codex runs its
  commands in PowerShell and a job of ours had been written for sh. What an
  agent types there was then put to the judge, one command at a time.
- **What changed:** a command that says it is PowerShell or cmd is put into
  words the judge knows before it is read, and what it writes, copies,
  moves and deletes is a change like any other. A session quotes it as it
  was typed.
- **Class mechanism:** `windows_shell.py`, one place for all of it, with a
  table of commands beside it that a new one is added to. What is written
  for sh is held to going through untouched.
- **Test:** `test_windows_shell.py`.

### D236 — Put into Codex, Tally told everyone that their agent had run nothing

- **Date:** 2026-12-31
- **We believed:** a plugin written for Claude Code does nothing in another
  program.
- **What was true:** Codex takes a plugin made for Claude Code, runs its
  hook as a turn ends, and hands it Codex's own record. Tally 20.11.1
  read that as a record of Claude Code's, found no line it knew, and said
  "Never run. The session ran no commands at all" of every claim about
  tests, an honest one too.
- **How it surfaced:** GitHub's Mac was to try the new version, and Codex
  had fetched the published one in its place. Four records that Codex
  really wrote were then given to 20.11.1. It said the same four times,
  and was right once.
- **What changed:** Tally looks in the record for whose it is, and reads it
  as that program's. The same hole was still there for a program nobody
  has met, and for Claude Code the day it writes its steps down another
  way. So as a turn ends nothing is said unless the record holds what the
  agent has just said, and a record that holds a part of a new kind is
  never the ground for "never run".
- **Class mechanism:** `agent_records.py` says whose a record is, and
  `session_reader.py` names what it does not know in one of Claude Code's,
  as the other readers did already.
- **Test:** `test_agents.py`, "a record nobody can read"; `test_tally.py`,
  "a part of a new kind".

### D250 — "None of them is on this computer", with ChatGPT on it

- **Date:** 2026-12-31
- **We believed:** ChatGPT's app has its Codex at `Contents/Resources/codex`,
  because that is where it was when we read about it. So where nothing is
  there, the app is not on the computer, and the page may say so.
- **What was true:** the app had moved it to `Contents/Resources/codex-cli`,
  months before. The founder has the app. The page told him that none of the
  ten programs was on his computer. He had been told, by us, to press the
  button beside it.
- **How it surfaced:** he pasted what the page said.
- **What changed:** the newest place is looked in first, then the older ones,
  then any folder beside them that has a program of that name. The page says
  that it did not find one, where it said that there is none. It names
  ChatGPT, since a person with the app and nothing else does not know that
  Codex is theirs, and it says how to add Cupel there by hand. Where the
  app's Codex is the only one, what the page gives a person to type is that
  one, by its whole path: there was no `codex` to type.
- **Class mechanism:** instance-only fix; class open. Nine more programs are
  looked for by name in places we know of, and each can move. What the page
  says of a program it does not find no longer depends on our being right.
- **Test:** `test_cupel_apps.py`; `test_ring.py`; `test_cupel_browser.py`.

### D251 — what a Mac does not let another app read

- **Date:** 2026-12-31
- **We believed:** a program that has been told to start Cupel's helper can
  start it. It had been tried with ten programs on GitHub's Macs, thirty
  times out of thirty.
- **What was true:** a Mac keeps other apps out of Downloads, Documents and
  the Desktop, and what an app starts is that app to the Mac. The helper
  opened its files in Cupel's own folder, which is where a browser put it.
  So the Mac asks whether ChatGPT may read all of Downloads, for the sake of
  one small helper, or asks nothing and refuses, and the person is left with
  a button that worked and an assistant that never arrives. GitHub's Macs
  have Cupel in neither place, and that is why they had said nothing.
- **How it surfaced:** by asking, before telling the founder to try it again,
  what his Mac would do, since his copy is on the Desktop. Others have
  written down both answers a Mac gives. We have not seen either ourselves.
- **What changed:** on a Mac, each start of Cupel puts the 27 files the
  helper needs into the person's own AiSSAY folder, which is not one of
  those places, and the small file goes on to them there. Nothing in Cupel's
  folder is opened by another app. Whether it is still there is asked, which
  a Mac allows, with a limit on the wait.
- **Class mechanism:** `test_cupel_apps.py` works out from the code which
  modules the helper can come to, and holds the list to it. It runs the
  helper with Cupel's folder shut the way a Mac shuts it, on every computer
  the suite runs on, and under that rule the version before does not start.
- **Test:** `test_cupel_apps.py`; `test_connector_e2e.py`; `test_cupel_start.py`.

### D253 — a Kimi Code record handed over by name was read with whatever lay around it

- **Date:** 2026-12-31
- **We believed:** a record somebody hands to Tally by name is read by
  itself, wherever it is and whatever it is called. `test_agents.py` hands
  over one from each of fourteen programs and holds the answer.
- **What was true:** Kimi Code keeps each sub-agent in a folder beside the
  session's own. So for a file of its kind every folder beside the one it was
  in was looked into for a `wire.jsonl`. For a file in somebody's Downloads
  that is every folder in their home. One that was found was taken for a
  sub-agent of this session, and what it claimed was counted as this one's.
  The check that runs as a Codex turn ends looked through everything under the
  folder the record is in. In Codex's own layout that is one day's and no
  more.
- **How it surfaced:** the whole build refused itself once. The suite had
  stopped at that file, which was in a temporary folder with some thirty-four
  thousand others beside it, on a computer that had just been started. Run
  again it passed. Looking into each of them took four seconds here with
  nothing in the disk's memory, and the reader that does not look takes a
  hundredth of one. That this is what stopped it is what we think, and not
  what we saw.
- **What changed:** a sub-agent of Kimi Code's is looked for only where Kimi
  Code keeps it, beside a session that is itself in a folder called `agents`.
  A rollout's are looked for in its own folder and in none under it. What a
  record of Gemini CLI or Grok Build calls a session is used as a name, and
  not where it is a way to another folder.
- **Class mechanism:** `test_agents.py` hands over a record of each of the
  fourteen from a folder with a stranger's record above it and below it, and
  listens to what the process opens and lists (`sys.addaudithook`). No folder
  above may be listed, and no other folder beside. It fails on the code as it
  was.
- **Test:** `test_agents.py`.
