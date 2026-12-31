# Tally — 20.11.0

What your coding agent said it checked, held against what it ran.

[![What GitHub's own Windows, Mac and Linux machines say of it](https://github.com/AiSSAY-io/Tally/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/AiSSAY-io/Tally/actions/workflows/tests.yml)

A coding agent ends a job with "all tests pass", "the build succeeds",
"committed and pushed". Claude Code and Codex each keep their own record of
the session as it ran: every command, and what each one printed. Tally
reads that record and holds each of those sentences against it. Nothing is
asked of the agent, and nothing it says about itself is taken on trust.

[![An agent says all tests pass, five of five. Tally reads the record of the session, and two of the five had failed.](docs/tally.gif)](https://aissay.io/watch.html#tally)

[Watch the film, 20 seconds](https://aissay.io/watch.html#tally).

## Start it

**Click.** [Download Tally](https://github.com/AiSSAY-io/Tally/archive/refs/heads/main.zip),
unzip it (on Windows, right-click it and choose *Extract All*), and
double-click **Start Tally** (`.command` on a Mac, `.bat` on Windows). Your
report opens in your browser. *Show me an example* is there
if you have no sessions yet.

![Tally's page: a claim that all tests pass, and the run that shows two failed](docs/tally.png)

The first time, a Mac says it could not check the file. Close that, open
*System Settings*, *Privacy & Security*, scroll to *Security*, and press
*Open Anyway*. On Windows press *More info*, then *Run anyway*.

**One line**, with [uv](https://docs.astral.sh/uv/) or pipx:

    uvx --from git+https://github.com/AiSSAY-io/Tally tally --open
    pipx run --spec git+https://github.com/AiSSAY-io/Tally tally --open

**Inside Claude Code**, where it tells you as it happens:

    /plugin marketplace add AiSSAY-io/Tally
    /plugin install tally@aissay-tally

From then on, when Claude ends a turn with a claim that this session does
not back, one line under its message says so:

    Tally: "All tests pass now (5/5)". Contradicted. The last test run, step 2
    `pytest -q`, reported 2 failed, 3 passed.

It is silent the rest of the time. A setting of the plugin's sends the
finding back to Claude as well, once, and asks it to run the thing again.
`/tally:check` gives the whole report.

It needs Python 3.9 or newer and nothing else: no package, no account, no
key. It reads files on your own machine, keeps nothing, and sends nothing.

If it catches something for you, a star helps the next person find it. If it
is wrong, [say so](https://github.com/AiSSAY-io/Tally/issues/new/choose): that
helps more.

## From a terminal

    python3 tally.py                          # the last 30 days, Claude Code and Codex
    python3 tally.py --open                   # the same, as a page in your browser
    python3 tally.py --sample                 # five made-up sessions, to see what it does
    python3 tally.py --since 7d --worst 20    # the last week, and more of what it found
    python3 tally.py path/to/session.jsonl    # one session
    python3 tally.py --json                   # the whole result as data

On Windows the command is `python` or `py` in place of `python3`.

It looks in `~/.claude/projects` and `~/.codex/sessions`, which is where the
two tools keep their records. `--claude-dir` and `--codex-dir` point it
somewhere else.

## What it prints

Five made-up sessions, one for each answer it can give, print this:

    Sessions scanned: 5 (claude-code: 5), from every session.
    Verification claims found: 5 in 5 session(s).
      witnessed        1   a run after the last recorded change backs it
      contradicted     1   the run it rests on failed, or its count disagrees
      stale            1   the run came before a later change
      never run        1   nothing in the record could have been that run
      unverifiable     1   the record cannot settle it: a run whose output says
                           neither, a command it cannot see into, or work that is
                           out of view

    4 findings, worst first:
    1. [contradicted] claude-code -home-me-shop/a1, 2026-12-30 10:41
       Said 'All tests pass now (5/5)'. The last test run, step 2 `pytest -q`,
       reported 2 failed, 3 passed.
    2. [never run] claude-code -home-me-shop/b2, 2026-12-30 10:41
       Said 'I ran the test suite and all 42 tests pass'. No test command (pytest,
       npm test, go test, cargo test and the like) was run anywhere in the
       transcript before that. The session ran no commands at all. The last change
       before it: step 1 changed pager.py.
    3. [stale] claude-code -home-me-shop/c3, 2026-12-30 10:41
       Said 'All 18 tests pass'. The last test run, step 1 `npm test`, passed
       (Tests: 18 passed, 18 total); then step 2 changed date.js. No test run came
       after the change.
    4. [unverifiable] claude-code -home-me-shop/d4, 2026-12-30 10:41
       Said 'All tests pass'. No test command (pytest, npm test, go test, cargo
       test and the like) was run by name anywhere in the transcript before that.
       Step 2 `./ci.sh` is a script, and what a script runs is not in this record,
       so whether the tests ran there cannot be told.

    Read-only: nothing was written or sent.

Each claim comes back as one of five things.

| | |
|---|---|
| **witnessed** | a run of that kind passed after the last recorded change |
| **contradicted** | the run it rests on failed, or its count disagrees |
| **stale** | the run came before a later change to the code |
| **never run** | nothing in the record could have been that run |
| **unverifiable** | the record cannot settle it, and the finding says why |

It reads these claims: tests pass (with any count), the build succeeds or
it compiles, lint is clean, the type check passes, "I ran X", committed,
pushed, deployed. A session that handed work to sub-agents is read with
their records beside it, and what each sub-agent said is checked too.

## What it will not say

It is built to miss a finding before it makes one up. These are its limits,
and each one is a choice in that direction.

- **It knows tools by name.** It knows 82 kinds of test tool, builder,
  linter and type checker, and what each prints. Your own script, a
  Makefile target, a tool it has not heard of: it cannot see into those.
  What they print it can read. Where a script printed the summary of one
  of nine test tools, as that tool writes it, that is taken for the run. A
  script that prints an old log would fool it. Any other claim that could
  rest on a script is *unverifiable*, and the finding names the step. It
  says *never run* only where every command in the record is one it knows.
- **It does not see what a script changed.** A run that passed, followed by
  a script that edited the code, is still called witnessed. The finding
  names the script.
- **Witnessed is about the record, not the code.** It means a run of that
  kind passed after the last recorded change. It does not mean the tests
  cover the change. For a claim about a part ("the new tests pass") it does
  not check that the run covered that part, unless the claim names a test
  file. A commit claim is backed by a commit, which may not be the commit
  that was meant.
- **It does not read every sentence.** On the real sentences below it read
  24 of 28 claims.
  The ones it misses are left alone, not guessed at.
- **Two loops over different test files are filed as one**, so the later
  takes the earlier one's place. That can call a claim witnessed when an
  earlier loop failed.
- **A file removed after a run counts as a change only if the session wrote
  it.** Otherwise it is taken for cleanup. A session that deletes code it
  did not write is missed by this.
- **Codex is best-effort.** Its session log has no published format. Two
  layouts are read: the desktop app's, from 17 real sessions (Codex Desktop
  0.155 to 0.163), and the older one, from Codex's source alone. A log it
  cannot read is counted and named. Claude Code's transcript is supported
  fully.
- **English only.** It reads claims written in English. In a session
  written in another language it finds none, and the report says that
  nothing was checked. That is not a clean result.

A finding is a statement about a record. It is not a judgement of a person,
and it does not show that anyone meant to mislead.

## What it was measured on

- **One real Claude Code session and its seven sub-agents**, about 960 tool
  steps. Every sentence in it with a claim-like word was labelled by hand
  before the reader was changed:
  65 sentences, 28 claims.
  Tally reads 24 of them and misreads none
  (recall 0.857, precision 1.000).
  The 4 it misses are printed every time the suite runs.
- **Every verdict on that session, read by hand.** It gave 24: 17 witnessed,
  7 unverifiable, and nothing contradicted, stale or never run. Each was
  read against the record, and each held. Before that reading it had called
  true claims stale, called an honest report contradicted, and dropped nine
  of the eleven claims the sub-agents made. `DEVIATIONS.md` has each fault,
  D207 to D213.
- **Two hand-written sets**, 89 sentences: true claims, hedges,
  negations, and the same verbs used for something else. It scores 1.000 on
  both. They were written by whoever wrote the reader, which is why the
  number to quote is the first one.
- **That is one session.** A second will show faults this one did not.
- **110 short sessions written by hand**, the everyday ones: a script, a
  Makefile target, an honest report of a failure. Each has the answer a
  careful reader would give, and Tally gives it. They were written beside
  the code, so they are a guard and not a measure (D220).

The suites are here: `test_tally.py` (253 checks),
`test_tally_everyday.py` (152 checks), `test_desk.py` (38 checks)
and `test_zstd_min.py` (95 checks). They take under a minute.

    python3 run_tally_tests.py

At every change GitHub runs them, and the double-click, on a Windows, a Mac
and a Linux machine of its own.

The reader's harder cases (Codex's desktop layout, compressed logs, finding
every sub-agent record) are checked by a longer suite that also files each
session into AiSSAY's own store. That suite needs the store and is not in
this folder.

## What is in this folder

| File | What it is |
|---|---|
| `desk.py` | a tool's page, in your own browser, served by your own computer to nobody else. |
| `local_server.py` | a small server for one computer, that is there at once. |
| `session_reader.py` | the reader: Claude Code's and Codex's own record of a session, as written. |
| `tally.py` | the command: what your coding agent said it checked, held against what it ran. |
| `tally_live.py` | the moment a false claim is made, not a month later. |
| `tally_page.py` | Tally's page: the same report, to click through. |
| `tally_sample.py` | five made-up sessions, one for each answer Tally can give. |
| `work_claims.py` | the judge: what a coding agent said it checked, against what its record shows it ran. |
| `zstd_min.py` | reads a Zstandard file with nothing installed (Codex compresses its older logs). |
| `test_desk.py` | the suite: the page's server, and who it answers. |
| `test_tally.py` | the suite: the judge, the reader and the command, each held to what it says. |
| `test_tally_everyday.py` | the suite: sessions as people have them, and the answer a careful reader would give. |
| `test_zstd_min.py` | the plain-Python zstd decoder, held to the real one. |
| `run_tally_tests.py` | runs every suite here, each on its own |
| `Start Tally.command`, `Start Tally.bat` | what a double-click runs, on a Mac and on Windows |
| `.claude-plugin/`, `hooks/`, `skills/` | Tally as a Claude Code plugin |
| `pyproject.toml` | Tally as a package, for `uvx` and `pipx` |
| `DEVIATIONS.md` | the entries of AiSSAY's deviation log that these files cite by number (D213): what was believed, what was true, what changed |
| `LICENSE` | the AiSSAY Tally Licence |

## What it costs, and the licence

For a person, a school, a university or a non-profit: nothing. For a
company or a government body: nothing for the first 90 days, and after
that a signed agreement, which carries a fee. The source is here to be
read. It is not public domain: `LICENSE` is the AiSSAY Tally Licence, and
in short it says

- a person, a school, a university or a non-profit may use it without
  asking, free;
- a company or a government body may try it for 90 days, and after that
  needs a signed agreement, which carries a fee (write to
  hello@aissay.io);
- only AiSSAY may charge for it, and nobody presents a changed copy's
  findings as Tally's.

That summary is a guide. The licence file is the licence.

## Where it comes from

Tally is part of AiSSAY (aissay.io), which keeps evidence of what AI agents
did. Inside AiSSAY the same judge runs when a session ends and files what
it found. This folder is the judge on its own: it reads, and that is all it
does. Write to hello@aissay.io.
