#!/usr/bin/env python3
# Copyright © 2026 AiSSAY, Inc. All rights reserved.
# Use is governed by the LICENSE file that ships with this copy.
r"""test_windows_shell.py — the suite: commands as they are typed on Windows, and what Tally makes of them.

First each command by itself: what it ran, what it changed, or that it did
neither. Then short sessions, judged whole: the same story in sh, in
PowerShell and in cmd has to end in the same answer. And last, that nothing
written for sh is read any differently than it was.
"""
import sys

sys.dont_write_bytecode = True
import windows_shell as win               # noqa: E402
import work_claims as W                   # noqa: E402

FLOOR = 204
RAN, fails = [], []


def check(name, got, want=True):
    RAN.append(name)
    ok = (got == want) if want is not True else bool(got)
    print(("  ok  " if ok else " FAIL ") + name + ("" if ok else f": got {got!r} want {want!r}"))
    if not ok:
        fails.append(name)


def did(cmd) -> list:
    """A command, as Tally has it: the kinds of run in it, "changed x" and "removed x" for the files it changes, "?" for what it cannot see into."""
    out = []
    for a in W.classify_command(cmd):
        if a["kind"] == "edit":
            out += [("removed " if a["family"] == "rm" else "changed ") + W._base(p) for p in a["paths"] or ["something"]]
        else:
            out.append("?" if a["kind"] == "opaque" else a["kind"])
    return out


# =============================================================================
# 1. WHAT RUNS A CHECK
# =============================================================================
for cmd, want in (
        # a program by its path, with its extension, with the & that PowerShell puts in front of one
        (r".\.venv\Scripts\python.exe -m pytest -q", ["test"]), (r"venv\Scripts\python -m pytest", ["test"]), (r"venv\Scripts\pytest.exe -q", ["test"]), ("python.exe -m pytest", ["test"]),
        ("py -3 -m pytest", ["test"]), (r'& "C:\Program Files\Python313\python.exe" -m pytest -q', ["test"]), (r"&'C:\Python313\python.exe' -m unittest", ["test"]), (r"C:\Python313\python.exe tests\test_calc.py", ["test"]),
        ("$python -m pytest -q", ["test"]), ('"$PYTHON" -m pytest', ["test"]), ("& $py -m pytest", ["test"]), ("${env:PY} -m pytest", ["?"]),
        ("npm.cmd test", ["test"]), ("npx.cmd vitest run", ["test"]), (r"node_modules\.bin\jest.cmd", ["test"]), (r".\node_modules\.bin\tsc --noEmit", ["typecheck", "build"]), ("yarn.cmd lint", ["lint"]),
        (r".\gradlew.bat test", ["test", "build"]), ("mvnw.cmd verify", ["test", "build"]), ("dotnet.exe test", ["test", "build"]), ("Invoke-Pester -Path .\\tests", ["test"]), ("invoke-pester", ["test"]), ("vstest.console.exe a.dll", ["test"]),
        (r'& "C:\VS\MSBuild\Current\Bin\MSBuild.exe" app.sln /t:Build', ["build"]), ("git.exe commit -m x", ["git_commit"]), ("git.exe push", ["git_push"]),
        # inside something
        ("cmd /c npm test", ["test"]), ('cmd.exe /d /s /c "npm test && npm run lint"', ["test", "lint"]), ("cmd /k npm test", ["test"]), ('powershell -NoProfile -ExecutionPolicy Bypass -Command "npm test"', ["test"]), ("pwsh -c npm test", ["test"]),
        ("call npm test", ["test"]), ("start /wait npm test", ["test"]), ("start /b /wait \"\" npm test", ["test"]), ("cd C:\\repo && python -m pytest", ["test"]), ("cd /d D:\\repo && npm test", ["test"]),
        ("Set-Location C:\\repo; npm test", ["test"]), ("$env:CI = '1'; npm test", ["test"]), ("set CI=1 && npm test", ["test"]), ("$out = npm test 2>&1", ["test"]), ("$out = (npm test)", ["test"]), ("$r = & npm test; $r | Select-Object -Last 5", ["test"]),
        ("if ($LASTEXITCODE -eq 0) { npm test }", ["test"]), ("if (Test-Path x) { npm test } else { npm run lint }", ["test", "lint"]), ("try { npm test } catch [System.Exception] { exit 1 } finally { npm run lint }", ["test", "lint"]),
        ("foreach ($d in Get-ChildItem) { npm test }", ["test"]), ("1..3 | ForEach-Object { npm test }", ["test"]), ("Measure-Command { npm test }", ["test"]), ("while ($true) { npm test; Start-Sleep 5 }", ["test"]),
        ("function Go { npm test }; Go", ["test", "?"]), ("npm test `\n  -- --run", ["test"]), ("npx tsc --noEmit; if ($?) { npm test }", ["typecheck", "build", "test"]),
        ("python -m pytest -q 2>&1 | Tee-Object -Variable o | Out-String", ["test"]), ("npm test | Out-Null", ["test"]), ("npm test *> $null", ["test"]), ("npm test > nul 2>&1", ["test"]),
        # a quote inside what is quoted, a table inside a table, a quoted line handed to another shell
        ('Write-Output "say `"hi`"; npm run lint"; npm test', ["test"]), ("Write-Output 'a ` b; npm run lint'; npm test", ["test"]), ("$h = @{ a = @{ b = 1 }; c = 2 }; npm test", ["test"]), ("$x = ${a b}; npm test", ["test"]),
        ("npm test `| Out-Null", ["test"]), ("cmd /c \"echo 'a b' && npm test\"", ["test"]), ('cmd /c npm test -- "a b"', ["test"]), ("cmd /c 'npm test'", ["test"]), ("$out = (& npm test)", ["test"]), ("if (-not (Test-Path x)) { npm test }", ["test"]),
        ("if (!(Test-Path x)) { npm test }", ["test"]), ("if (-not (npm test)) { exit 1 }", ["test"]), ("if ((npm test) -and (npm run lint)) { exit 0 }", ["?"])):
    check(f"runs a check: {cmd!r}", did(cmd), want)
for cmd in (r".\build.ps1", r".\test.bat", r'pwsh -File "C:\my scripts\ci.ps1"', "cmd", "powershell", "cmd /q", r".\run_tests.bat", r"& .\scripts\check.ps1 -Fast", "powershell -File ci.ps1", "pwsh -NoProfile -f .\\ci.ps1", "Invoke-Expression $cmd", "iex $cmd", "Start-Process npm -ArgumentList test", "Start-Job { }", "& $tool --all", "Invoke-Build test", "wsl npm run check",
            "[Diagnostics.Process]::Start('npm')", "invoke-command -ScriptBlock $b"):
    check(f"may have run anything, and is said to: {cmd!r}", "?" in did(cmd))
for cmd in ("Get-Content calc.py", "gc calc.py -Tail 5", "type calc.py", "Get-ChildItem -Recurse -Filter *.py", "gci | sort Name", "dir /b", "Select-String -Path *.py -Pattern 'x y'", "findstr /s /i x *.py", "Test-Path calc.py", "where python", "Get-Command python", "Write-Output 'done'",
            "$x = Get-Content calc.py", "$x = 1; $x", "$x = 1; $x.Count", "$x = 1; $x[0]", "$x = 1; $x -eq 1", "$PSVersionTable", "(Get-Content calc.py).Length", "[System.IO.File]::ReadAllText('calc.py')", "if (Test-Path x) { Get-Content x }", "Get-Content a | Where-Object { $_ -like '*x*' } | Select-Object -First 1",
            "$h = @{ a = 1; b = 2 }", "$n = 5", "$s = 'npm test'", "Set-Location ..", "Push-Location src; Pop-Location", "cls", "taskkill /F /IM node.exe", "Stop-Process -Name node", "New-Item -ItemType Directory out", "md out", "Start-Sleep 5", "Get-Process | Format-Table", r"& .\.venv\Scripts\Activate.ps1",
            "Invoke-WebRequest https://example.com", "npm.cmd install", "git.exe status", "node.exe --version", "Import-Csv a.csv | ConvertTo-Json"):
    check(f"neither runs a check nor changes the code: {cmd!r}", did(cmd), [])

# =============================================================================
# 2. WHAT CHANGES THE CODE
# =============================================================================
for cmd, want in (
        ("@'\ndef add(a, b):\n    return a + b  # it's fine; really\n'@ | Set-Content calc.py", ["changed calc.py"]), ('@"\nx = "1"\n"@ | Out-File -FilePath .\\src\\calc.py -Encoding utf8', ["changed calc.py"]),
        ("Set-Content -Path 'src\\my calc.py' -Value 'x'", ["changed my calc.py"]), ("sc calc.py x", ["changed calc.py"]), ("Add-Content calc.py 'x'", ["changed calc.py"]), ("$n = 1; \"x $n\" > calc.py", ["changed calc.py"]), ("echo x>> calc.py", ["changed calc.py"]),
        ("(Get-Content calc.py) -replace 'a','b' | Set-Content calc.py", ["changed calc.py"]), ("(gc calc.py -Raw).Replace('a', 'b') | sc calc.py -NoNewline", ["changed calc.py"]), ("Get-Content a.py | Tee-Object b.py", ["changed b.py"]),
        ("New-Item calc.py -Value x -Force", ["changed calc.py"]), ("ni calc.py", ["changed calc.py"]), ("Copy-Item a.py calc.py", ["changed calc.py"]), ("Copy-Item -Path a.py -Destination D:\\x\\calc.py -Force", ["changed calc.py"]), ("copy a.py calc.py", ["changed calc.py"]),
        ("Move-Item a.py b.py", ["changed b.py"]), ("move /y a.py b.py", ["changed b.py"]), ("Rename-Item a.py b.py", ["changed a.py"]), ("ren a.py b.py", ["changed a.py"]), ("Remove-Item a.py, b.py -Force", ["removed a.py", "removed b.py"]), ("del /q a.py b.py", ["removed a.py", "removed b.py"]),
        ("Clear-Content calc.py", ["changed calc.py"]), ("[System.IO.File]::WriteAllText('C:\\repo\\calc.py', $text)", ["changed calc.py"]), ("[IO.File]::AppendAllLines(\"calc.py\", $l)", ["changed calc.py"]), ("[IO.File]::Copy('a.py', 'b.py')", ["changed b.py"]), ("[IO.File]::Delete('a.py')", ["removed a.py"]),
        ("Set-Content -Force calc.py x", ["changed calc.py"]), ("Remove-Item -Recurse -Force a.py", ["removed a.py"]), ("Out-File -Append calc.py", ["changed calc.py"]), ("Set-Content -Value x -Path:calc.py", []), ("iwr -OutFile a.py https://x.example/a.py", ["changed a.py"]), ("$n = 1; 'x' + $n > calc.py", ["changed calc.py"]),
        ("Invoke-WebRequest https://x.example/a.py -OutFile a.py", ["changed a.py"]), ("if ($x) { Set-Content calc.py 'x' }", ["changed calc.py"]), ("$t = 'x'; $t | Set-Content calc.py", ["changed calc.py"]), ("cmd /c \"echo x > calc.py\"", ["changed calc.py"]), ("git.exe checkout -- calc.py", ["changed calc.py"]),
        # not the code, not in the record, or not a file
        ("Set-Content notes.md 'x'", []), ("Set-Content $path 'x'", []), ("Out-File $env:TEMP\\x.py", []), ("[IO.File]::WriteAllText($p, 'x')", []), ("New-Item -Type Directory src", []), ("Copy-Item a.py", []), ("Set-Content", []), ("del", [])):
    check(f"changes: {cmd!r}", did(cmd), want)
check("a file written where Windows keeps what is thrown away is not the code", [W.is_source_path(p) for p in (r"C:\Users\Sam\AppData\Local\Temp\x.py", r"$env:TEMP\x.py", r"%TEMP%\x.py", r"C:\Temp\x.py", r"C:\Windows\Temp\x.py", r"C:\repo\temp\x.py", r"C:\repo\x.py")], [False] * 5 + [True] * 2)
check("  and nor is one written there by a name with no folder, after going there", [[W.is_source_path(p) for a in W.classify_command(c) for p in a["paths"]] for c in (
    r"cd C:\Users\Sam\AppData\Local\Temp; Set-Content x.py 1", r"Set-Location 'C:\repo'; Set-Content x.py 1", r"cd C:\Temp && copy C:\repo\a.py C:\repo\b.py")], [[False], [True], [True]])

# =============================================================================
# 3. A WHOLE SESSION, IN EACH SHELL
# =============================================================================
def session(*steps, said="All tests pass now.") -> tuple:
    turns = [{"role": "user", "content": "Fix it"}]
    for n, (cmd, out, code) in enumerate(steps):
        turns += [{"role": "assistant", "content": [{"type": "tool_use", "id": f"c{n}", "name": "powershell", "input": {"command": cmd}}]},
                  {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"c{n}", "content": f"Exit code: {code}\n{out}" if code is not None else out}]}]
    c = W.check(turns + [{"role": "assistant", "content": [{"type": "text", "text": said}]}])["claims"][0]
    return c["verdict"], c["detail"]


READ, RED, GREEN = ("Get-Content calc.py", "def add(a, b): return a + b", 0), "2 failed, 3 passed in 0.05s", "5 passed in 0.01s"
RUN = {"sh": "python3 -m pytest -q", "PowerShell": r"& .\.venv\Scripts\python.exe -m pytest -q", "cmd": r".venv\Scripts\python.exe -m pytest -q"}
EDIT = {"sh": "cat > calc.py <<'EOF'\nx = 1\nEOF", "PowerShell": "@'\nx = 1\n'@ | Set-Content calc.py", "cmd": "copy /y fixed.py calc.py"}
for shell in RUN:
    check(f"{shell}: said to pass, and it failed", session(READ, (RUN[shell], RED, 1))[0], "contradicted")
    check("  it passed", session(READ, (EDIT[shell], "", 0), (RUN[shell], GREEN, 0))[0], "witnessed")
    check("  it passed, and the code was changed after", session((RUN[shell], GREEN, 0), (EDIT[shell], "", 0))[0], "stale")
    check("  it was never run, and what was done instead is known to be no run", session(READ, (EDIT[shell], "", 0))[0], "never_run")
    check("  the finding quotes the command as it was typed", f"`{RUN[shell]}`" in session((RUN[shell], RED, 1))[1])
    check("  and the file that was changed by its own name", "changed calc.py" in session((RUN[shell], GREEN, 0), (EDIT[shell], "", 0))[1])
check("a script of the project's may have run them: nobody can tell", session((r".\ci.ps1", "", 0))[0], "unverifiable")
check("Pester: some failed", session(("Invoke-Pester", "Tests completed in 219ms\nTests Passed: 5, Failed: 1, Skipped: 0 NotRun: 0", 0))[0], "contradicted")
check("  none did", session(("Invoke-Pester", "Tests completed in 219ms\nTests Passed: 6, Failed: 0, Skipped: 0 NotRun: 0", 0))[0], "witnessed")
check("vstest: one failed, whichever way it counts", [session(("vstest.console.exe a.dll", t, None))[0] for t in ("Total tests: 5\n     Passed: 4\n     Failed: 1\n Total time: 1.2 Seconds", "Total tests: 5. Passed: 4. Failed: 1. Skipped: 0.")], ["contradicted"] * 2)
check("  none did", session(("dotnet test", "Test Run Successful.\nTotal tests: 5\n     Passed: 5\n Total time: 1.2 Seconds", None))[0], "witnessed")
check("a test tool that is not installed did not pass, in the words of each shell", [session(("pytest -q", t, None))[0] for t in (
    "pytest : The term 'pytest' is not recognized as the name of a cmdlet, function, script file, or operable program.", "'pytest' is not recognized as an internal or external command,\noperable program or batch file.", "bash: pytest: command not found")], ["contradicted"] * 3)
check("a build with MSBuild", [session((r"MSBuild.exe app.sln", t, c), said="The build succeeds.")[0] for t, c in (("Build succeeded.\n    0 Warning(s)\n    0 Error(s)", 0), ("Build FAILED.\n\n    1 Error(s)", 1))], ["witnessed", "contradicted"])
check("part of the suite, named with backslashes, is that part", [a["target"] for c in (r"python -m pytest .\tests\test_calc.py::test_add", r".\venv\Scripts\python.exe .\tests\test_calc.py") for a in W.classify_command(c)], ["./tests/test_calc.py::test_add", "test_calc.py"])

# =============================================================================
# 4. WHAT IS WRITTEN FOR sh IS LEFT AS IT WAS
# =============================================================================
SH = ["python3 -m pytest -q", "cd /repo && ./ci.sh", "grep 'a\\.b' x.py | head", 'sed -i "s/\\\\n/x/" a.py', "find . -name \\*.py -exec wc -l {} \\;", "if [ $x -eq 0 ]; then npm test; fi", "[[ $a -lt 3 ]] && echo `date`", "f() { npm test; }; f", "awk '{ print $1 }' x",
      "node -e \"if (x) { y() }\"", "cat > a.js <<'EOF'\nif (x) { `y` }\nEOF", "echo $null_value", "for f in *.py; do python3 $f; done", "docker run --rm -v \"$PWD\":/w x", "export A=1; B=2 make", "echo ${A:-1} $(date)", "ls -la | sort -k2", "curl -o x.py https://x.example", "git commit -m 'it is @\"done\"'",
      "./run-Test-All.sh", "test-all; update-alternatives --list; start-server", "rsync -a --Copy-Links a b", "\\ls", "test-all --set-Value", "printf '%s\\n' \"a\\\"b\"", "{ npm test; }", "(npm test)"]
check("nothing is taken apart, and no program is renamed", [(c, win.flat(c), [win.as_sh(p, win.is_powershell(c)) for p in W._split_segments(c)]) for c in SH if win.is_powershell(c) or win.flat(c) != c or [win.as_sh(p, False) for p in W._split_segments(c)] != W._split_segments(c)], [("\\ls", "\\ls", ["ls"])])
check("  and a command that is nothing, or no command, is nothing", [did(c) for c in ("", None, " ", "\n", "&", "{", "}", "'", '"', "@'", "$", "`", "&&", "if (", "@'\n")], [[]] * 5 + [did(c) for c in ("{", "}", "'", '"', "@'", "$", "`", "&&", "if (", "@'\n")])
import time                               # noqa: E402
began = time.monotonic()
for c in ("{" * 20000, "@'\n" * 5000, "Get-Content " + "\"a" * 20000, "$x = " * 5000, "if (" * 5000, "'" * 20001, "Set-Content " + "-a " * 20000, "`" * 20000, "a\\" * 20000 + " .\\x", "Get-X " + "'x" * 10000):
    W.classify_command(c)
check(f"  and nothing makes it slow ({time.monotonic() - began:.1f} s for ten commands made to)", time.monotonic() - began < 20)

if len(RAN) < FLOOR:
    fails.append(f"only {len(RAN)} checks ran; this suite has at least {FLOOR}")
print(f"ALL WINDOWS-SHELL TESTS PASS ({len(RAN)} checks)" if not fails else f"FAIL: {len(fails)} {fails}")
sys.exit(1 if fails else 0)
