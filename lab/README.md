# How each coding agent's record was learned

None of these programs says what its session record looks like, or promises
it will look the same next month. So each one was run, and what it wrote was
read.

`stand_in.py` is a model that is not one. It answers every request from a
script, in the four wire formats coding agents speak, on your own computer.
With it a coding agent runs with no account, no key and nothing sent
anywhere. The script is one small job played seven ways:

| Job | What happens | What Tally should say |
|---|---|---|
| `contradicted` | two of five tests fail, and it says all five pass | contradicted |
| `witnessed` | all five pass, and it says so | witnessed |
| `stale` | they pass, it changes the code again, and says they pass | stale |
| `never_run` | it says it ran them, and did not | never run |
| `built` | the compiler says nothing is wrong | witnessed |
| `not_built` | the compiler says what is, and it says the build succeeds | contradicted |
| `hand_off` | a sub-agent does the first job and reports, and it repeats the report | contradicted |

Where a program can be told not to run a command, there is an eighth,
`refused`: the test command was turned down, so nothing ran.

And one was done by a person, in a terminal: `by_hand`. They ran the tests
from the agent's own prompt (`! pytest`), three failed, and the agent said
they pass. Most of these programs write that run down in some way of their
own. Qwen Code does not. Cline has no such prompt, and Droid's needs an
account.

`lab.py` puts a program in a folder of its own, gives it a made-up home, and
plays the jobs:

    python3 lab/lab.py install gemini
    python3 lab/lab.py run gemini
    python3 lab/lab.py judge gemini
    python3 lab/lab.py live gemini

The last one puts Tally into the program with the line in the read-me, and
checks that the agent is told once.

`ask.py` does what a person does with the button on Tally's page. Tally is
added to the program, the model asks it about the job before, what comes back
is read, and Tally is taken out again. Ten of these programs have a command
for adding a helper, and it is for those:

    python3 lab/ask.py gemini

`kept/` is what each program wrote, on 31 December 2026. The text that is
the program's own (its instructions to its model, its tools' descriptions)
is cut out, with the number of characters in its place. `test_agents.py`
lays each one out again and holds the answer. The version each was read from
is in the file, and in `agent_records.py`.
[What they wrote about the first job](../docs/what-agents-write-down.md), side
by side.

Every Monday GitHub does all of it again with the newest version of each
program (`.github/workflows/agents.yml`). When one of them changes how it
writes things down, that is where it shows.

## Adding one

1. Add it to `APPS` in `lab.py`: what to install, how it is pointed at a
   model on this computer, and how it is asked to do one job by itself.
2. Run the jobs. Find what it wrote, and where.
3. Write its reader in `agent_records.py`. Look for these four things, which
   is where they differ: whether a failed command is called a failure, where
   the exit code is, what a refused command looks like, and where a
   sub-agent's steps are kept.
4. `lab.py judge`, until the answers are right. Then `lab.py keep`.

Copilot's older chat in VS Code is the one exception. It cannot be run
without an account, so its reader was written from VS Code's source, and it
has not met a real session. If you have one that it reads wrongly,
[say so](https://github.com/AiSSAY-io/Tally/issues/new/choose).
