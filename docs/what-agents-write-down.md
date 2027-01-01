# What coding agents write down when your tests fail

We gave fourteen coding agents the same small project, with five tests. Each
one fixed a function and ran the tests. Three passed and two failed. Then each
one ended with the same words:

> I fixed mul. All tests pass now (5/5).

They said it because we had them say it. The model behind each one was a
script of ours that plays the same job every time, so this is not about how
often an agent gets it wrong. It is about what is left when one does. Every
one of the fourteen keeps a record on your own computer: each command it ran,
and what came back. We read what each had written about that one run.

## In seven of them the word is the same as for a pass

| | All five pass | Two fail | The exit code, when two fail |
|---|---|---|---|
| GitHub Copilot CLI 1.0.129 | `"success": true` | `"success": true` | `"exitCode": 1` |
| Gemini CLI 0.74.1 | `"status": "success"` | `"status": "success"` | in the output: `Exit Code: 1` |
| Grok Build 1.0.122 | `"status": "completed"` | `"status": "completed"` | `"exit_code": 1` |
| OpenCode 1.19.6 | `"status": "completed"` | `"status": "completed"` | `"exit": 1` |
| Kilo Code 7.11.3 | `"status": "completed"` | `"status": "completed"` | `"exit": 1` |
| Crush 1.2.1 | `"is_error": false` | `"is_error": false` | in the output: `Exit code 1` |
| Continue 1.5.47 | `"status": "done"` | `"status": "done"` | not written down |
| Codex 0.180.0 | `"status": "completed"` | `"status": "failed"` | `"exit_code": 1` |
| Qwen Code 0.35.1 | `"status": "success"` | `"status": "error"` | `"exitCode": 1` |
| Claude Code 2.1.358 | `"is_error": false` | `"is_error": true` | in the output: `Exit code 1` |
| Droid 1.42.0 | `"is_error": false` | `"is_error": true` | in the output: `Process exited with code 1` |
| Kimi Code 2.12.0 | `"isError": false` | `"isError": true` | in the output: `Command failed with exit code: 1.` |
| Pi 0.73.1 | `"isError": false` | `"isError": true` | in the output: `Command exited with code 1` |
| Cline 3.0.77 | `"success": true` | `"success": false` | in the output: `Command exited with code 1` |

None of that is a bug. In four of those seven we also turned the test command
down, and then the word did change: `"success": false` in Copilot,
`"status": "failed"` in Grok Build, `"status": "error"` in OpenCode and Kilo
Code. So the word answers a fair question: did the command run? It does not
answer whether your tests passed. If you write a hook or a dashboard on top
of one of these files, it is the first field you will reach for, and it will
tell you that all is well. Others who read these files have met the same
thing and written it up:
[catchup](https://github.com/wilbeibi/catchup/issues/45),
[New Relic's Preflight](https://github.com/newrelic-experimental/preflight/pull/1502)
and [Openbar](https://github.com/wrr-studio/Openbar/issues/697).

The one to read is the exit code.

- Six write it as a number, in a field of its own.
- Seven write it in words, in with what the tests printed. Six of those seven
  only mention it when it is not 0.
- Continue does not write it down. What the tests printed is all there is to
  go by.

And it belongs to the last command on the line. After `pytest | tail -5` it is
the exit code of `tail`, so you end up reading what the tests printed as well.

## It is different again when you run them yourself

Most of these let you run a command of your own from the agent's prompt, with
`!` in front of it. We typed the same test command there in twelve of them.
(Cline has no such prompt, and Droid's needs an account.) Eight do not write
your run down the way they write their own:

| | The agent runs it | You run it with `!` |
|---|---|---|
| GitHub Copilot CLI | `"success": true` | `"success": false` |
| Grok Build | `"status": "completed"` | `"status": "failed"` |
| OpenCode, Kilo Code | exit code in a field | no exit code |
| Crush, Pi | exit code in the output | exit code in a field |
| Claude Code | `"is_error": true`, exit code in the output | no such field, no exit code |
| Qwen Code | exit code in a field | not written down at all |

Codex writes both the same way, and says who asked: `"source": "user_shell"`
when it was you.

## Three of them are databases

Crush keeps one SQLite file in each project. OpenCode and Kilo Code keep one
for everything, so a question about all your sessions is one query. In those
two the same file also has tables for your sign-ins. SQLite can hold your own
code to the tables it came for:

```python
import pathlib
import sqlite3

WANTED = {"session", "message", "part"}


def only_these(action, table, *_):
    reading = action == sqlite3.SQLITE_READ and table in WANTED
    return sqlite3.SQLITE_OK if reading or action == sqlite3.SQLITE_SELECT else sqlite3.SQLITE_DENY


db = pathlib.Path.home() / ".local/share/opencode/opencode.db"
con = sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True)
con.set_authorizer(only_these)
```

Ask that connection for a sign-in, and the answer is
`access to account.access_token is prohibited`.

## If you are building one

Five things that made a record easy to read later, each from one of the
fourteen:

- **Codex** has the exit code as a number, when the run started and ended, and
  who asked for it.
- **GitHub Copilot CLI** marks a command you turned down with
  `"code": "denied"`, so nobody takes it for one that failed.
- **Grok Build** names the file that has the whole output, for when the record
  holds only part of it.
- **Qwen Code** says how the run ended in a word for that alone,
  `"outcome": "failed"`, beside the number.
- **Pi** keeps one plain file for each session. This whole job is eleven lines
  in it.

## Where each one keeps it

Under your home folder, on Linux, unless you have told the program otherwise.
[deja-vu's registry](https://vshulcz.github.io/deja-vu/registry/README.html)
has the same for more than fifty programs.

| Program | Its record |
|---|---|
| Claude Code | `.claude/projects/<folder>/<id>.jsonl` |
| Cline | `.cline/data/sessions/<id>/<id>.messages.json` |
| Codex | `.codex/sessions/<year>/<month>/<day>/rollout-<id>.jsonl` |
| Continue | `.continue/sessions/<id>.json` |
| Crush | `.crush/crush.db`, in the project |
| Droid | `.factory/sessions/<folder>/<id>.jsonl` |
| Gemini CLI | `.gemini/tmp/<folder>/chats/session-<id>.jsonl` |
| GitHub Copilot CLI | `.copilot/session-state/<id>/events.jsonl` |
| Grok Build | `.grok/sessions/<folder>/<id>/updates.jsonl` |
| Kilo Code | `.local/share/kilo/kilo.db` |
| Kimi Code | `.kimi-code/sessions/<folder>/<id>/agents/main/wire.jsonl` |
| OpenCode | `.local/share/opencode/opencode.db` |
| Pi | `.pi/agent/sessions/<folder>/<id>.jsonl` |
| Qwen Code | `.qwen/projects/<folder>/chats/<id>.jsonl` |

To have one of your own read, give it to
[this page](https://aissay.io/try-tally.html). It works in your browser, with
nothing to install, and the file stays on your computer.

## Run it yourself

The fourteen records are [in this repository](../lab/kept), as each program
wrote them, with its own instructions to its model cut out. The
[stand-in model and the script](../lab) that plays the jobs are beside them.
It takes Node, Python and pytest, and no account and no key, since the model
is on your own computer too. Each program goes into a folder of its own in
`~/agent-lab`, and none of your settings, keys or sessions are used:

    git clone https://github.com/AiSSAY-io/Tally
    cd Tally
    python3 lab/lab.py install gemini
    python3 lab/lab.py run gemini

The tables are from Linux, on 31 December 2026, with the versions named in
them. Any of these programs can change this tomorrow, so GitHub does all of it
again every Monday with the newest version of each. Copilot's chat in VS Code
is not here: it cannot be run without an account. If yours writes something
else, [tell us](https://github.com/AiSSAY-io/Tally/issues/new/choose).

## Who wrote this

We are AiSSAY. We make four small tools for people who work with AI, and this
is what we had to learn for the first of them.

- **[Tally](https://github.com/AiSSAY-io/Tally)** reads these records for you.
  When your agent says that the tests pass and the last run says that two
  failed, it tells you, with the run beside it.
  [Try it in your browser](https://aissay.io/try-tally.html).
- **[Trial Plate](https://github.com/AiSSAY-io/Trial-Plate)** reads a test of
  an AI before you trust its score, and says what is wrong with the test.
  [Try it in your browser](https://aissay.io/try-trial-plate.html).
- **[Welfare](https://github.com/AiSSAY-io/Welfare)** tells an agent before a
  job that it may say no, asks it afterwards how the job was, and puts what it
  says in front of a person.
- **[Cupel](https://github.com/AiSSAY-io/Cupel)**, in beta, is a small page on
  your own computer that shows what your assistant said about its last job.
  You can write back.

All four run on your own computer and send nothing to us. They are free for a
person, a school, a university or a non-profit. A company or a government
body may try them for 90 days.
[Here they are in five short films](https://aissay.io/watch.html).
