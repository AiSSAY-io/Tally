# Copyright © 2026 AiSSAY, Inc. All rights reserved.
# Use is governed by the LICENSE file that ships with this copy.
"""
windows_shell.py — a command typed for PowerShell or cmd, put the way work_claims.py reads one.

work_claims.py reads a command the way sh does: `python -m pytest -q` is a
test run, `sed -i` changes a file, `cat` does neither. On Windows the shell a
coding agent types into is PowerShell or cmd, and the same work is written

    & .\\.venv\\Scripts\\python.exe -m pytest -q
    if ($LASTEXITCODE -eq 0) { npm.cmd test }
    @'
    def add(a, b): return a + b
    '@ | Set-Content calc.py

Read as sh, the runs there were commands this did not know, and the change
to calc.py was not seen at all. A change after the last passing run was then
still "backed by the record" (D235).

Four questions are answered here, and work_claims asks them of each command:

  flat(cmd)       the same command with PowerShell's blocks and here-strings
                  taken apart, so that what is inside `if (...) { ... }` and
                  `try { ... }` is one command after another
  as_sh(piece)    one simple command as sh would have it: the program by its
                  name, without its folder, `.exe` or the `&` in front
  writes(piece)   the files it changes, by name, or None when it is not a
                  command that changes files
  plain(word)     whether a command by that name runs nothing of its own

A command with nothing of Windows in it comes back from the first two as it
went in.
"""
from __future__ import annotations

import re

_VERBS = ("Get|Set|Add|Out|New|Remove|Copy|Move|Rename|Select|Where|ForEach|Sort|Group|Write|Read|Test|Start|Stop|Wait|Invoke|Measure|Import|Export|"
          "ConvertTo|ConvertFrom|Join|Split|Resolve|Push|Pop|Clear|Tee|Compare|Format|Expand|Compress|Install|Uninstall|Update|Enable|Disable|Unblock|Use|Save|Find|Register|Receive")
# what only PowerShell has: a cmdlet, written with its capitals (`test-all` may be anybody's script), $env:, a variable of its own
# or one given a value, a .NET call, a block after a bracketed condition, a line that a backtick carries on
_POWERSHELL = re.compile(rf"(?<![\w.$/\\-])(?:{_VERBS})-[A-Z]\w+|(?i:\$env:\w|\$(?:LASTEXITCODE|null|true|false|PSScriptRoot|PSVersionTable|_)\b|"
                         r"\[(?:System\.)?IO\.\w+\]::|(?:^|[;\n}]\s*)(?:if|foreach|while|try|elseif)\s*(?:\([^\n]*\)\s*)?\{|(?:^|[;\n])\s*function\s+[\w:-]+\s*(?:\([^)\n]*\)\s*)?\{|\s-replace\s)|"
                         r"(?:^|[;\n&|({])\s*\$(?:\w+:)?\w+(?:\.\w+|\[[^\]\n]*\])*\s*[-+*/]?=(?!=)|\s`\r?\n")
# what is in quotes, or handed to a command as its input, is not the command: a JavaScript `if (x) {` there is not PowerShell's
_NOT_THE_COMMAND = re.compile(r"<<-?\s*(['\"]?)(\w+)\1.*?(?:\n\s*\2\s*(?=\n|$)|\Z)|'[^']*'|\"(?:[^\"\\]|\\.)*\"", re.S)
_HERE_STRING = re.compile(r"@(['\"])[ \t]*\r?\n(?:.*?\r?\n)??\1@", re.S)
_WORDS = re.compile(r"\"(?:[^\"`]|`.|\"\")*\"|'(?:[^']|'')*'|(?:[^\s\"']|(?<=\S)[\"'][^\"']*[\"'])+")
_A_PATH = re.compile(r"(?:^|[\s\"'=])(?:[A-Za-z]:\\|\.{1,2}\\)[\w.]")
_EXT = re.compile(r"\.(?:exe|cmd|com)$", re.I)
_BAT = re.compile(r"\.(?:bat|ps1)$", re.I)
_SAME_AS_SH = re.compile(r"^(?:gradlew|mvnw)$", re.I)              # a project's own wrapper, which has a .bat beside it for Windows


def is_powershell(cmd: str) -> bool:
    return bool(_HERE_STRING.search(cmd) or _POWERSHELL.search(_NOT_THE_COMMAND.sub("''", cmd)))


def flat(cmd: str) -> str:
    """The command with what PowerShell puts round commands taken away: a
    here-string is one word, a line that goes on is one line, and a block
    is what is in it, one command after another. Anything else is left."""
    if not is_powershell(cmd):
        return cmd
    cmd = _HERE_STRING.sub("'here-string'", cmd)
    cmd = re.sub(r"`\r?\n", " ", cmd)
    out, i, n, quote = [], 0, len(cmd), ""
    while i < n:
        c = cmd[i]
        if quote:
            if c == "`" and quote == '"' and i + 1 < n:              # an escape in a string: the character after it is only that
                i += 2
                continue
            if c == quote:
                quote = ""
            out.append(c)
        elif c == "`" and i + 1 < n:
            out.append(cmd[i + 1])
            i += 1
        elif c in "'\"":
            quote = c
            out.append(c)
        elif c == "{" and out and out[-1] in "@$":                     # @{ a table } and ${a name}: not commands
            depth, j = 1, i + 1
            while j < n and depth:
                depth += (cmd[j] == "{") - (cmd[j] == "}")
                j += 1
            out.append("x")
            i = j
            continue
        elif c in "{}":
            out.append(" ; ")
        else:
            out.append(c)
        i += 1
    return "".join(out)


def words(piece: str) -> list:
    """A simple command's words, each without its quotes. A backslash is part
    of a path here, and not an escape."""
    got = []
    for w in _WORDS.findall(piece):
        got.append(w[1:-1] if len(w) > 1 and w[0] == w[-1] and w[0] in "\"'" else w)
    return got


def _handed_on(rest: str) -> str:
    """`cmd /c "npm test"`: what is run is the rest of the line."""
    rest = rest.strip()
    if len(rest) > 1 and rest[0] == rest[-1] and rest[0] in "\"'" and rest[0] not in rest[1:-1]:
        rest = rest[1:-1]
    return f"sh -c '{rest}'" if "'" not in rest else f'sh -c "{rest}"' if '"' not in rest else rest


def as_sh(piece: str, powershell: bool = False) -> str:
    """One simple command as sh would have it, or "" for one that runs
    nothing: a value given to a variable, a condition, the head of a block.
    Those three are PowerShell's, and are only looked for in its commands."""
    s = re.sub(r"^&\s*", "", piece.strip())
    if not s:
        return ""
    m = re.match(r"^[\"']?\$(?:\{\w+\}|(?:env:)?\w+)[\"']?\s+-m\s+(.*)$", s, re.S)
    if m:                                                              # $python -m pytest, "$PYTHON" -m pytest
        return "python -m " + m.group(1)
    if powershell:
        s = _unwrapped(s)
        if not s or s == "echo":
            return s
    m = re.match(r"^(\"[^\"]*\"|'[^']*'|[^\s\"']+)(.*)$", s, re.S)
    if not m:
        return s
    prog, rest = m.group(1).strip("\"'"), m.group(2)
    base = re.split(r"[\\/]", prog)[-1]
    windows = "\\" in prog or bool(_EXT.search(base) or _BAT.search(base))
    if windows or powershell or _A_PATH.search(rest):                  # tests\test_a.py is tests/test_a.py, for the test it names
        rest = re.sub(r"(?<=[\w.:)-])\\(?=[\w.(-])", "/", rest)
    low = _EXT.sub("", base).lower()
    if low == "cmd":
        m = re.match(r"^\s+(?:/[a-bd-jl-z]\S*\s+)*/[ck]\s+(.*)$", rest, re.S | re.I)
        return _handed_on(m.group(1)) if m else s
    if low in ("powershell", "pwsh"):
        m = re.match(r"^(?:.*?\s)?-(?:c|command)\s+(.*)$", rest, re.S | re.I)
        if m:
            return _handed_on(m.group(1))
        m = re.match(r"^(?:.*?\s)?-(?:f|file)\s+(\S+)(.*)$", rest, re.S | re.I)
        return ("./" + re.split(r"[\\/]", m.group(1).strip("\"'"))[-1] + m.group(2)) if m else s
    if low == "call" and rest.strip() or low == "start" and re.match(r"^\s+/\w", rest):
        return as_sh(re.sub(r"^\s+(?:/\w+\s+)*(?:\"\"\s+)?", "", rest), powershell)
    if not windows or not re.match(r"^[\w.+-]+$", base):
        return m.group(1) + rest
    if _BAT.search(base):
        name = _BAT.sub("", base)
        if name.lower() == "activate":                                 # .venv\Scripts\Activate.ps1
            return "echo"
        return (name if _SAME_AS_SH.match(name) else f"./{base}") + rest            # .\gradlew.bat is ./gradlew; any other is a script
    return _EXT.sub("", base) + rest


def _unwrapped(s: str) -> str:
    """A piece of a PowerShell command without what is only PowerShell's."""
    m = re.match(r"^(?:if|elseif|while|until|switch)\s*\((.*)\)\s*$", s, re.I | re.S)
    if m:                                                              # the condition of a block: what is asked may be a command
        asked = re.sub(r"^(?:!|-not\b)\s*", "", m.group(1).strip(), flags=re.I)
        while re.match(r"^\([^()]*\)$", asked):
            asked = asked[1:-1].strip()
        return _unwrapped(asked)
    if re.match(r"^(?:else|try|finally|do|begin|process|end|catch(?:\s*\[[^\]]*\](?:\s*,\s*\[[^\]]*\])*)?|(?:foreach|for|param)\s*\(.*|function\s+[\w:-]+(?:\s*\(.*\))?)\s*$", s, re.I | re.S):
        return ""
    m = re.match(r"^\$(?:\w+:)?\w+(?:\.\w+|\[[^\]]*\])*\s*[-+*/]?=\s*(?!=)(.*)$", s, re.S)
    if m:                                                              # $out = npm test
        s = m.group(1).strip()
        if s.startswith("(") and s.endswith(")"):
            s = s[1:-1].strip()
        return "" if not s or s[0] in "'\"@$[{-" or s[0].isdigit() else re.sub(r"^&\s*(?=\S)", "", s)
    if re.match(r"^\$(?:\?|(?:\w+:)?\w+)(?:$|[.\[]|\s+-(?:eq|ne|gt|lt|ge|le|like|match|not|and|or)\b)", s, re.I):
        return ""                                                      # a variable, looked at
    if re.match(r"^(?:\d[\d.]*|'[^']*'|\"[^\"]*\")\s*(?:$|[-+*,.]|>)", s):
        return re.sub(r"^[^>]*", "echo ", s) if ">" in s else ""       # a number or some words, handed on or written to a file
    if re.match(r"^\[(?:\w+\.)*\w+\]::", s) and not re.search(r"\]::Start\b", s):
        return "echo"                                                  # a .NET call that starts nothing; `writes` has asked first
    return s


_FIRST = frozenset("set-content sc add-content ac out-file clear-content clc new-item ni remove-item ri del erase rd rename-item rni ren rename tee-object export-csv epcsv".split())
_LAST = frozenset("copy-item copy cpi move-item move mi xcopy robocopy".split())
_GONE = frozenset("remove-item ri del erase rd".split())
_NAMED = re.compile(r"^-(?:path|literalpath|filepath|pspath|outfile)$", re.I)
_SWITCH = re.compile(r"^-(?:force|recurse|append|nonewline|noclobber|passthru|confirm|whatif|verbose|asbytestream|notypeinformation)(?::\S+)?$", re.I)
_DOT_NET = re.compile(r"\[(?:System\.)?IO\.File\]::(?P<what>WriteAll\w+|AppendAll\w+|Delete|Copy|Move|Replace|Create\w*)\(\s*(?P<a>'[^']*'|\"[^\"]*\")?(?:\s*,\s*(?P<b>'[^']*'|\"[^\"]*\"))?", re.I)


def writes(piece: str):
    """(the files a simple command changes, whether it takes them away), or
    None when it is not a command that changes files. A file it names by a
    variable is not in the record, and is not made up."""
    m = _DOT_NET.search(piece)
    if m:
        p = m.group("b") if m.group("what").lower() in ("copy", "move", "replace") else m.group("a")
        return ([p.strip("\"'")] if p else [], m.group("what").lower() == "delete")
    ws = words(re.sub(r"^&\s*", "", piece.strip()))
    if not ws:
        return None
    prog = ws[0].lower()
    named, positional, i = {}, [], 1
    if prog in ("invoke-webrequest", "iwr", "wget", "curl", "invoke-restmethod", "irm"):
        out = next((ws[k + 1] for k in range(1, len(ws) - 1) if ws[k].lower() == "-outfile"), None)
        return ([out], False) if out else None
    if prog not in _FIRST and prog not in _LAST:
        return None
    while i < len(ws):
        w = ws[i]
        if w.startswith("-") and len(w) > 1 and not w[1].isdigit():
            if not _SWITCH.match(w) and i + 1 < len(ws):
                named[w.lower()] = ws[i + 1]
                i += 1
        elif not re.match(r"^/\w", w):                                 # del /q x.py
            positional.append(w)
        i += 1
    if str(named.get("-itemtype", named.get("-type", ""))).lower().startswith(("dir", "sym", "junc")):
        return None
    if prog in _FIRST:
        got = [v for k, v in named.items() if _NAMED.match(k)] or positional[: len(positional) if prog in _GONE else 1]
    else:
        got = [named["-destination"]] if "-destination" in named else positional[-1:] if len(positional) > 1 else []
    files = [f.strip() for g in got for f in g.split(",")]
    return [f for f in files if f and "$" not in f], prog in _GONE


_PLAIN = frozenset("""
    gc gci gcm gl gm gp gv gal sls select sort where where-object group measure ft fl fw oh cls h md rd type chdir sl set dir
    copy move del erase ren rename findstr ver vol tree attrib xcopy robocopy tasklist taskkill timeout ipconfig systeminfo setx title color rem fc comp icacls
    sc ac clc ni ri mi cpi rni epcsv ipcsv iwr irm ii tee-object % ? foreach winget choco scoop reg path prompt assoc
    get-content get-childitem get-location get-command select-string select-object sort-object foreach-object test-path write-output write-host out-string out-null set-location
    """.split())
# a cmdlet runs nothing of the project's, but for the ones that are there to run something
_RUNS = re.compile(r"^(?:invoke-(?!webrequest$|restmethod$|item$)|start-(?!sleep$|transcript$)|receive-job)", re.I)


def plain(word: str) -> bool:
    """Whether a command by this name runs nothing that could be a check."""
    return word.lower() in _PLAIN or bool(re.match(rf"^(?:{_VERBS})-[A-Z]\w+$", word)) and not _RUNS.match(word)


def is_scratch(path: str) -> bool:
    """A path in Windows' own folders for what is thrown away."""
    low = str(path or "").strip("\"'").lower().replace("\\", "/")
    return bool(re.match(r"^(?:[a-z]:/(?:users/[^/]+/appdata/local/temp|windows/temp|temp|tmp)/|\$env:te?mp/|%te?mp%/)", low))
