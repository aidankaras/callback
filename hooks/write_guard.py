#!/usr/bin/env python3
r"""PreToolUse guard: an assistant may not write the fact store or a sealed document.

Claude Code runs this before every Write, Edit, MultiEdit, NotebookEdit, Bash
and PowerShell call, passing the call as JSON on stdin. Exit 2 blocks the call and
shows stderr to the model; exit 0 lets it through.

What is protected, under `$CALLBACK_HOME` (default `~/.callback`):

- `facts.yaml`, the fact store. Facts enter it unconfirmed, through
  `callback facts add`. Only the candidate can make one usable, with
  `callback facts confirm`, or take one out of use, with `callback facts retire`.
  A tool that could write the store could skip all three.
- `notes.yaml`, the candidate's standing preferences. An assistant may
  propose or retire a note through `callback`; only the candidate activates
  one, with `callback notes activate` at their own terminal.
- anything under an `outputs/<job>/final/` or `packet/` directory.
- in an `outputs/<job>/draft/` directory, the records of what callback found
  (`DRAFT_RECORDS`). `callback copy` and `callback apply` go by them, so whoever
  edits one decides what counts as checked. The documents beside them stay
  writable: a changed one no longer matches its record.
- `applications.yaml`, the application record the volume limits read.
- key, ledger and database files.
- and, wherever the plugin lives, this guard, its launcher `run_guard.sh` and its
  `hooks.json`.

Everything else is allowed, files outside the data home included: the hook runs
on every write in the session.

How a path is judged:

- It is resolved first, so `..` and symlinks don't hide a protected file.
- A directory that holds a protected file is protected too: removing or moving
  it changes what is inside.
- Names are compared without case. On Windows the `\\?\` and `\\localhost\C$`
  spellings of a path are folded to its drive path.

How a Bash command is judged:

- It is split into simple commands at shell operators and line breaks. `~`,
  `$HOME` and `$CALLBACK_HOME` are expanded. Every word is resolved against the
  session's working directory, every `cd` or `pushd` target, and any `-C` or
  `--directory` argument.
- Naming a protected path is refused for reading too: a command that reads can't
  be told reliably from one that writes (`cat x | tee x`, `sed -n` against
  `sed -i`), and `callback facts list` reads the store. Two things are exempt.
  `ls`, `stat` and `du` only look, unless the command substitutes another
  (`$(...)`, a backtick, `<(...)`) or redirects into a file. The argument of a
  `-m` commit message is text, unless it substitutes a command.
- A file named like a draft's record, in a command that also names or runs in a
  draft folder, is taken for that record: `cp /tmp/report.json <draft>/`.
- `callback facts confirm`, `callback facts retire`, `callback notes activate`
  and `callback delete-all` are the candidate's to run. They are refused anywhere
  in a command, except as text given to a search or `git`.
- A command that removes, moves or copies over a directory above the data home
  (`rm -rf ~`) is refused, since it reaches every protected file at once. What
  stands before it doesn't hide it: `nice -n 5`, `sudo -u x`, `env A=1` and the
  like are read by their options (`_started`). An option this guard doesn't know,
  or a program it doesn't know that is given such a command, is refused where a
  directory above the data home is named. The text after a shell's `-c`, and what
  `eval` is given, are judged as commands of their own.

A PowerShell command is rewritten into the form the Bash rules read
(`check_powershell`), and is also refused if it names a protected file anywhere.
A payload this script can't read is denied.

This is defence in depth, not containment. It stops an assistant that writes a
protected file by accident, or is steered into running a candidate-only command.
It does not stop one determined to. Not caught (docs/limitations.md has more):

- a folder copied over a draft, records and all (`cp -r x/. <draft>/`);
- a command that builds a path at run time: from a variable other than
  `CALLBACK_HOME`, from `find`, from an encoded string;
- a candidate-only command split across words (`conf''irm`, a variable holding
  only `activate`), or run from a script written to a file first;
- Python that imports the modules behind those commands under another name.

Standard library only, so it starts quickly on every tool call and does not
depend on the package being installed.
"""

from __future__ import annotations

import fnmatch
import functools
import getopt
import json
import os
import re
import shlex
import sys
from collections.abc import Iterator
from itertools import pairwise
from pathlib import Path

WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
PROTECTED_NAMES = {
    "facts.yaml",
    "notes.yaml",
    "applications.yaml",
    "ledger.log",
    "ledger.head",
    ".key",
    "callback.db",
    "callback.db-wal",
}
SEALED_DIRS = {"final", "packet"}
# What callback found in a draft: the build, the second reading, the letter, the answers.
DRAFT_RECORDS = {
    "report.json",
    "reading.json",
    "letter-report.json",
    "answers-report.json",
}
GUARD_FILES = {
    Path(__file__).resolve(),
    Path(__file__).resolve().with_name("hooks.json"),
    Path(__file__).resolve().with_name("run_guard.sh"),
}

_OPERATORS = {";", "&&", "||", "|", "&", "(", ")"}
# Commands that only look: naming a protected path to one of these is not a
# write. `echo` and `printf` are not among them: what they print can be piped
# into `xargs rm`.
_LOOK_ONLY = {"ls", "stat", "du"}
# Text that runs a command wherever it appears, quoted or not: `$(...)`, a
# backtick, and process substitution `<(...)` and `>(...)`.
_SUBSTITUTION = re.compile(r"`|[$<>]\(")
_MESSAGE_FLAGS = {"-m", "--message"}
_MAX_BASES = 64


def deny(reason: str) -> None:
    print(f"blocked by callback write guard: {reason}", file=sys.stderr)
    raise SystemExit(2)


def data_home() -> Path:
    raw = os.environ.get("CALLBACK_HOME")
    return _resolved((Path(raw) if raw else Path.home() / ".callback").expanduser())


# `${NAME:-default}` and its kin: the variable's value if it is set (and, with
# the colon, not empty), the default otherwise. The docs' "default
# `~/.callback`" is written `${CALLBACK_HOME:-$HOME/.callback}` in a shell.
_CHECKED_HOME = re.compile(r"\$\{(HOME|CALLBACK_HOME)(?::?\?[^{}]*|%%?/)\}")
_DEFAULTED = re.compile(r"\$\{(\w+)(:?)[-=]([^{}]*)\}")


def _expand(raw: str) -> str:
    """`raw` with `~`, `$HOME` and `$CALLBACK_HOME` spelled out, as a shell would."""
    home = str(data_home())
    user_home = str(Path.home())

    def defaulted(m: re.Match[str]) -> str:
        value = os.environ.get(m[1])
        unset = value is None or (m[2] == ":" and value == "")
        return m[3] if unset else f"${{{m[1]}}}"

    # `${HOME:?}` and `${HOME%/}` are `$HOME` with a check or without a last slash.
    raw = _CHECKED_HOME.sub(r"${\1}", raw)
    variables = [
        ("${CALLBACK_HOME}", home),
        ("$CALLBACK_HOME", home),
        ("${HOME}", user_home),
        ("$HOME", user_home),
    ]
    if os.name == "nt":
        variables += [("${USERPROFILE}", user_home), ("$USERPROFILE", user_home)]
    # Innermost first, until nothing changes: a default may itself hold a
    # braced variable, `${CALLBACK_HOME:-${HOME}/.callback}`. Bounded, since a
    # value could spell a variable again.
    for _ in range(8):
        before = raw
        for var, value in variables:
            raw = raw.replace(var, value)
        raw = _DEFAULTED.sub(defaulted, raw)
        if raw == before:
            break
    # `~` and, for the person's own account, `~name`.
    tilde, slash, below = raw.partition("/")
    if tilde == "~" or tilde.casefold() == f"~{Path.home().name}".casefold():
        raw = user_home + slash + below
    if os.name == "nt":
        # Claude Code runs Bash commands in Git Bash, which spells `C:/x` as
        # `/c/x`. Read literally on Windows that is `C:/c/x`, a different file.
        raw = _MSYS_DRIVE.sub(lambda m: f"{m[1].upper()}:/", raw, count=1)
    return raw


_MSYS_DRIVE = re.compile(r"^/([A-Za-z])(?:/|$)")

# The path-like runs inside a word, e.g. the path in `open('<path>','w')`. On
# Windows a run may open with a drive letter: without it, `C:/x/facts.yaml`
# would be read as `/x/facts.yaml` on the working directory's drive.
_PATH_IN_WORD = re.compile(
    r"(?:[A-Za-z]:)?[\w~$./@+{}*?-]+" if os.name == "nt" else r"[\w~$./@+{}*?-]+"
)


# A brace expands to several names, as a wildcard does: `rm x/{facts,y}.yaml`.
_GLOB = re.compile(r"[*?\[{]")

# Windows spells one file several ways that `Path.resolve` leaves distinct: the
# `\\?\` and `\\.\` device prefixes, and an administrative share on this
# machine (`\\localhost\C$\...`). Each is folded to the plain drive path.
_DEVICE_PREFIX = re.compile(r"^[\\/]{2}[?.][\\/]")
_LOCAL_SHARE = re.compile(
    r"^[\\/]{2}(?:localhost|127\.0\.0\.1|\[?::1\]?)[\\/]([A-Za-z])\$(?=[\\/]|$)", re.IGNORECASE
)


def _canonical(raw: str) -> str:
    """`raw` with Windows device prefixes and local administrative shares
    folded to a drive path; unchanged elsewhere."""
    if os.name != "nt":
        return raw
    unc = re.match(r"^[\\/]{2}[?.][\\/]UNC[\\/]", raw, re.IGNORECASE)
    raw = "//" + raw[unc.end() :] if unc else _DEVICE_PREFIX.sub("", raw)
    return _LOCAL_SHARE.sub(lambda m: f"{m[1].upper()}:", raw)


@functools.cache
def _resolved(path: Path) -> Path:
    """`path` without `..` and symlinks. A path the system can't look up, such as a
    quoted text longer than a path may be, is only tidied: a crash here would exit 1,
    which older versions of Claude Code take as an allowed call. Remembered, since a long
    command names the same few paths many times and the hook has 10 seconds."""
    try:
        return path.resolve()
    except (OSError, RuntimeError, ValueError):
        return Path(os.path.abspath(path))  # noqa: PTH100


def _folded(path: Path) -> tuple[str, ...]:
    return tuple(part.casefold() for part in path.parts)


def _inside_home(target: Path, home: Path) -> tuple[str, ...] | None:
    """`target`'s parts below the data home, case-folded, or None if it is not
    there. Compared without case, since Windows and a default macOS volume treat
    `FACTS.YAML` and `facts.yaml` as one file. A case-sensitive file system gets
    the other spelling guarded too."""
    t, h = _folded(target), _folded(home)
    return t[len(h) :] if t[: len(h)] == h else None


def _holds_home(target: Path) -> bool:
    """Whether `target` is a directory above the data home: removing, moving or
    copying over it reaches every protected file inside."""
    t, h = _folded(_resolved(target)), _folded(data_home())
    return len(t) < len(h) and h[: len(t)] == t


def _is_draft(inside: tuple[str, ...] | None) -> bool:
    """Whether these parts below the data home are a job's draft folder."""
    return inside is not None and len(inside) == 3 and inside[::2] == ("outputs", "draft")


def protected(path: Path) -> str | None:
    """Why `path` may not be written, or `None` if it may.

    A directory counts as protected when anything protected lies inside it:
    deleting or moving `outputs/<job>` rewrites the `final/` beneath it.
    """
    path = Path(_canonical(str(path)))
    home = data_home()
    if _GLOB.search(path.name):
        # A wildcard names no single file, and expanding it would only see the
        # files that exist now. Inside the data home it may name a protected
        # one, as `rm ~/.callback/facts.*` does.
        if _inside_home(_resolved(path.parent), home) is not None:
            return "a wildcard inside the data home may name a protected file"
        return None
    target = _resolved(path)
    if target in GUARD_FILES or _folded(target) in {_folded(g) for g in GUARD_FILES}:
        return "the write guard is not writable by a tool"
    inside = _inside_home(target, home)
    if inside is None:
        return None
    if inside == ("facts.yaml",):
        return (
            "the fact store changes only through `callback facts add`, and through "
            "`callback facts confirm` and `callback facts retire`, which the candidate runs"
        )
    if inside == ("notes.yaml",):
        return "notes change only through `callback notes`, and only the candidate activates one"
    if target.name.casefold() in PROTECTED_NAMES:
        return f"{target.name} is written only by callback itself"
    if SEALED_DIRS & set(inside):
        return "a finalised document is never rewritten"
    if _is_draft(inside[:-1]) and inside[-1] in DRAFT_RECORDS:
        return (
            f"{target.name} records what callback found, and only callback writes it; "
            "report.md beside it and the Read tool show what it says"
        )
    # `os.path.isdir` says no where `Path.is_dir` raises: on a name too long to exist.
    if os.path.isdir(target) and any(  # noqa: PTH112
        p.name.casefold() in PROTECTED_NAMES or p.name.casefold() in SEALED_DIRS
        for p in target.rglob("*")
    ):
        return f"{target} holds protected files; use `callback delete-all` to remove your data"
    return None


def _segments(command: str) -> list[list[str]]:
    """`command` as simple commands, each a list of words, split at shell operators."""
    lexer = shlex.shlex(command.replace("\n", " ; "), posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    # Nothing is treated as a comment, so a protected path named in one is
    # refused too. Newlines became ";" above, so shlex's comment character "#"
    # would also swallow the commands on the lines after it.
    lexer.commenters = ""
    try:
        words = list(lexer)
    except ValueError:
        words = command.split()
    segments: list[list[str]] = [[]]
    for word in words:
        if word in _OPERATORS or set(word) <= set(";&|()"):
            segments.append([])
        else:
            segments[-1].append(word)
    return [s for s in segments if s]


def _command_words(segment: list[str]) -> list[str]:
    """`segment` without leading `VAR=value` assignments and a leading `uv run`.

    `uv run`'s own flags are kept. Which of them take a value isn't known here:
    skipping the word after each would hide the directory in
    `uv run --directory <dir> rm ../facts.yaml`, or the `callback` after
    `--locked`. A flag left in place is a word the checks don't recognise, and
    they allow for that."""
    words = list(segment)
    while words and re.fullmatch(r"[A-Za-z_]\w*=.*", words[0]):
        words.pop(0)
    return words[2:] if words[:2] == ["uv", "run"] else words


# Words that may precede a command in the same simple command.
_KEYWORDS = {"if", "then", "elif", "else", "while", "until", "do", "!", "time", "{"}


def _cd_target(words: list[str]) -> str | None:
    """The directory a `cd` or `pushd` in `words` moves to, or None if there is none.

    A keyword before it does not hide it (`if cd x; then ...`), its flags,
    clustered or not, are not its directory (`cd -P x`, `cd -LP x`, `cd -- x`),
    and a bare `cd` goes home.
    """
    while words and words[0] in _KEYWORDS:
        words = words[1:]
    if not words or words[0] not in {"cd", "pushd"}:
        return None
    rest = words[1:]
    while rest and re.fullmatch(r"-[A-Za-z@]+", rest[0]):
        rest = rest[1:]
    if rest and rest[0] == "--":
        rest = rest[1:]
    return rest[0] if rest else "~"


def _runs(words: list[str], wanted: list[str]) -> bool:
    """Whether `wanted` appears in `words` as consecutive words, anywhere: a
    wrapper's flags may precede the command, and `uv run --locked callback ...`
    names the same command as `callback ...`."""
    return any(words[i : i + len(wanted)] == wanted for i in range(len(words) - len(wanted) + 1))


# The commands only the candidate may run, as the words after `callback`. Each
# reads its answer from the terminal (`core.terminal`), and another command can
# supply a fake one: `script -qc "callback facts confirm"` succeeds with no one
# at the keyboard. `bash -c`, `watch`, `flock`, `find -exec` and `awk`'s
# `system()` also run text they are handed. A list of such runners can't be
# complete, so the text is refused everywhere except in the commands named here,
# which only mention it. That also refuses a harmless
# `timeout 10 grep "facts confirm"`: the guard does not model what a runner runs.
_MENTION_ONLY = frozenset({"grep", "egrep", "fgrep", "rg", "git"})
_CANDIDATE_ONLY = (("facts", "confirm"), ("facts", "retire"), ("notes", "activate"))
# Any run of separators, unbounded: the shell reads the same command however many
# spaces or tabs stand between its words.
_CANDIDATE_TEXT = re.compile(r"facts\W+(?:confirm|retire)|notes\W+activate", re.IGNORECASE)


# The modules that can change what only the candidate decides, as Python imports
# them, refused on the same terms. `python -c "from core.notes import activate; ..."`
# can hand `activate` a fake terminal, and `core.profile.store` can save a
# confirmed fact, without the words the pattern above looks for. Paths
# (`core/notes.py`) are not matched: naming the file runs nothing.
_CANDIDATE_CODE = re.compile(
    r"\bcore\.(?:notes|factscmd|profile\.store)\b"
    r"|\bfrom\s+core(?:\.profile)?\s+import\b[^;]*\b(?:notes|factscmd|store)\b"
)


_DELETE_ALL = re.compile(r"\bdelete-all\b", re.IGNORECASE)
# Programs that run the command after their own options, each with those options as
# `getopt` spells them (":" and "=" mark the ones that take a value) and the number of
# words between the options and the command (`timeout 5 mv ...` has one).
_PREFIXES: dict[str, tuple[str, str, int]] = {
    "builtin": ("", "", 0),
    "command": ("pvV", "", 0),
    "doas": ("Lnsa:C:u:", "", 0),
    "env": (
        "i0vu:C:S:P:a:",
        "ignore-environment null debug unset= chdir= split-string= argv0=",
        0,
    ),
    "exec": ("cla:", "", 0),
    "nice": ("n:", "adjustment=", 0),
    "nohup": ("", "", 0),
    "sudo": (
        "ABbEHiKklNnPSsVva:C:c:D:g:p:R:r:T:t:U:u:",
        "askpass bell background close-from= chdir= preserve-env group= set-home host= login "
        "remove-timestamp reset-timestamp list no-update non-interactive preserve-groups prompt= "
        "chroot= role= stdin shell command-timeout= type= other-user= user= validate",
        0,
    ),
    "time": ("pavqf:o:", "portability append verbose quiet format= output=", 0),
    "timeout": ("fpvk:s:", "foreground preserve-status verbose kill-after= signal=", 1),
    # As `uv run`.
    "uv": (
        "mqvsnp:w:f:i:C:P:",
        "module script gui-script quiet verbose locked frozen isolated active offline no-sync "
        "no-project no-dev only-dev dev all-extras all-groups all-packages exact no-editable "
        "no-env-file no-config no-cache no-index no-progress no-build no-binary refresh reinstall "
        "upgrade managed-python no-managed-python no-python-downloads with= with-editable= "
        "with-requirements= extra= no-extra= group= no-group= only-group= env-file= python= "
        "package= project= directory= index= default-index= index-url= extra-index-url= "
        "find-links= cache-dir= config-file= color= resolution= prerelease= link-mode=",
        0,
    ),
    "xargs": (
        "0rtpxoa:d:E:I:J:L:n:P:R:S:s:",
        "null no-run-if-empty verbose interactive exit open-tty show-limits arg-file= delimiter= "
        "max-args= max-procs= max-chars= process-slot-var=",
        0,
    ),
}
# Their options that name the directory the command runs in.
_FOLDER_OPTIONS = {
    ("env", "-C"), ("env", "--chdir"), ("sudo", "-D"), ("sudo", "--chdir"), ("uv", "--directory"),
}  # fmt: skip
_ASSIGNMENT = re.compile(r"[A-Za-z_]\w*\+?=.*", re.DOTALL)
# Programs whose arguments are text, files or a script's own words, never a command
# to run. For any other program the guard doesn't know, `x mv ~ y` may run `mv`.
_NOT_PREFIXES = (
    _MENTION_ONLY
    | _LOOK_ONLY
    | {"echo", "printf", "man", "which", "type", "for", "case", "gh"}
    | {"python", "python3", "py", "node"}
    # What these run, they run in a container or on another machine.
    | {"docker", "docker-compose", "podman", "kubectl", "ssh"}
    # Its `-c` names a file.
    | {"curl"}
)


def _program(word: str) -> str:
    """The case-folded name of the program `word` starts, without its folder or `.exe`."""
    return Path(word).name.casefold().removesuffix(".exe")


def _moved(bases: list[Path], folder: str) -> list[Path]:
    """`bases`, and each of them after a change into `folder`."""
    moved = bases + [base / _expand(folder) for base in bases]
    if len(moved) > _MAX_BASES:
        deny("too many directory changes in one command to check; run them separately")
    return moved


def _started(segment: list[str], bases: list[Path]) -> tuple[list[str], list[Path], str | None]:
    """The command that `segment` starts, past every prefix; where it may run; and the
    prefix that can't be read, if there is one.

    A prefix is a shell keyword, an assignment, or a program in `_PREFIXES` with its
    options. At an option not listed there the guard can't tell where the command
    begins, so the words from that program on are returned with its name.
    """
    rest = list(segment)
    while rest:
        name = _program(rest[0])
        if name not in _PREFIXES or (name == "uv" and rest[1:2] != ["run"]):
            if rest[0] in _KEYWORDS or rest[0] == "coproc" or _ASSIGNMENT.fullmatch(rest[0]):
                rest = rest[1:]
                continue
            break
        short, long, operands = _PREFIXES[name]
        given = rest[2:] if name == "uv" else rest[1:]
        # `nice -5` and `nice --5`, the old spellings, and `env -`, which is `env -i`.
        while given and (
            (name == "nice" and re.fullmatch(r"-[-+]?\d+", given[0]))
            or (name == "env" and given[0] == "-")
        ):
            given = given[1:]
        try:
            options, after = getopt.getopt(given, short, long.split())
        except getopt.GetoptError as exc:
            option = f"{'-' if len(exc.opt) == 1 else '--'}{exc.opt}"
            return rest, bases, f"{name} {option}"
        if name == "command" and {"-v", "-V"} & {option for option, _ in options}:
            return [], bases, None  # It only says what the name stands for.
        for option, value in options:
            if (name, option) in _FOLDER_OPTIONS:
                bases = _moved(bases, value)
            elif name == "env" and option in {"-S", "--split-string"}:
                # `env -S "A=1 mv x y"`: the string is split into further arguments of env.
                try:
                    after = ["env", *shlex.split(value), *after]
                except ValueError:
                    after = ["env", *value.split(), *after]
        rest = after[operands:]
    return rest, bases, None


def _named(text: str) -> str:
    """The candidate-only command `text` names, as its words after `callback`."""
    found = _CANDIDATE_TEXT.search(text)
    return " ".join(re.findall(r"[a-z]+", found.group(0).casefold())) if found else "facts confirm"


def _names_candidate_only(text: str) -> bool:
    """Whether `text` names a candidate-only command or module."""
    return bool(_CANDIDATE_TEXT.search(text) or _CANDIDATE_CODE.search(text))


def _git_config_runs(words: list[str]) -> bool:
    """Whether a `git` command sets config that names a candidate-only command
    or module (`-c alias.x=!...`)."""
    return Path(words[0]).name == "git" and any(
        w in {"-c", "--config-env"} and _names_candidate_only(nxt) for w, nxt in pairwise(words)
    )


def _writes(words: list[str]) -> bool:
    """Whether `words` redirect output into a file. Any word holding `>` counts,
    `;>` and `>(` included. A descriptor duplication (`2>&1`) and a redirect into
    /dev/null do not: they write nothing."""
    for n, word in enumerate(words):
        if ">" not in word:
            continue
        target = words[n + 1] if n + 1 < len(words) else ""
        if word == ">&" and (target.isdigit() or target == "-"):
            continue
        if target == "/dev/null":
            continue
        return True
    return False


# Commands that remove, move, copy over or change the permissions of what they
# are given, by basename and case-folded, PowerShell's cmdlets and aliases
# included. Given a directory above the data home (`rm -rf ~`), each reaches
# every protected file without naming one.
_DESTRUCTIVE = frozenset(
    {
        "rm", "rmdir", "unlink", "shred", "mv", "cp", "rsync", "ln", "chmod", "chown",
        "find", "tar", "truncate", "dd",
        "remove-item", "ri", "del", "erase", "rd", "move-item", "mi", "move",
        "copy-item", "cpi", "copy", "rename-item", "rni", "ren", "set-content", "sc",
        "clear-content", "clc", "out-file",
    }
)  # fmt: skip
# `find` only looks unless it is told to act; then it reaches all it walks.
_FIND_ACTIONS = frozenset({"-delete", "-exec", "-execdir", "-ok", "-okdir"})
# Commands whose last argument is where things go: copying *into* a directory
# above the data home (`cp notes.txt ~`) writes beside it, not over it, unless
# the copy is recursive (`cp -r evil/. ~` can carry a `.callback/` with it).
_COPIES = frozenset(
    {"cp", "mv", "rsync", "ln", "copy-item", "cpi", "copy", "move-item", "mi", "move"}
)
_RECURSIVE = re.compile(r"-[A-Za-z]*[rRa][A-Za-z]*|--recursive|--archive|-recurse", re.IGNORECASE)


def _reaches_home(named: Path, *, into: bool, dots: bool) -> str | None:
    """Why a destructive command given `named` reaches the data home, if it does.

    A directory above the data home reaches all of it, unless `into` says the
    command only puts things inside that directory. A wildcard there reaches
    it only if the pattern can match the data home's own directory name under
    it, so `rm ~/*.tmp` is not refused. A shell's `*` skips a leading dot;
    PowerShell's doesn't, which `dots` says.
    """
    home = _folded(data_home())
    if _GLOB.search(named.name):
        here = _folded(_resolved(named.parent))
        if len(here) < len(home) and home[: len(here)] == here:
            below, pattern = home[len(here)], named.name.casefold()
            dotted = dots or pattern.startswith(".") or not below.startswith(".")
            if "{" in pattern or (fnmatch.fnmatchcase(below, pattern) and dotted):
                return "the wildcard can name the directory that holds the data home"
        return None
    if into or not _holds_home(named):
        return None
    return (
        "it is a directory above the data home, so the command reaches every protected file in it"
    )


def _without_messages(words: list[str]) -> list[str]:
    """`words` without the text of a `-m` message, unless the shell runs part of it first."""
    kept: list[str] = []
    skip_next = False
    for n, word in enumerate(words):
        if skip_next:
            skip_next = False
        elif word in _MESSAGE_FLAGS and not (
            n + 1 < len(words) and _SUBSTITUTION.search(words[n + 1])
        ):
            skip_next = True
        else:
            kept.append(word)
    return kept


def _with_named_folders(words: list[str], bases: list[Path]) -> list[Path]:
    """`bases`, and the directories that a `-C` or `--directory` in `words` names."""
    local = list(bases)
    for n, word in enumerate(words):
        if word in {"-C", "--directory"} and n + 1 < len(words):
            local += [base / _expand(words[n + 1]) for base in bases]
        elif word.startswith("--directory="):
            local += [base / _expand(word.split("=", 1)[1]) for base in bases]
    return local


def _candidates(word: str) -> set[str]:
    """The paths `word` may name. It may carry one inside quotes or code, e.g.
    `open('<path>','w')`."""
    return {word, *_PATH_IN_WORD.findall(word)}


def _check_draft_records(words: list[str], local: list[Path]) -> None:
    """Refuse `words` if one names a file like a draft's record and the command names a draft
    folder or runs in one: a copy or a move puts the file there under its own name."""
    named = {Path(c).name.casefold() for w in words for c in _candidates(w)} & DRAFT_RECORDS
    if not named:
        return
    home = data_home()
    places = {_resolved(base) for base in local}
    places |= {
        _resolved(Path(_canonical(str(base / _expand(c)))))
        for w in words
        for c in _candidates(w)
        for base in local
        if not _GLOB.search(c)
    }
    if any(_is_draft(_inside_home(place, home)) for place in places):
        deny(
            f"command names {sorted(named)[0]} and a draft folder: that file records what "
            "callback found there, and only callback writes it. To read it, use the Read tool"
        )


def _check_paths(words: list[str], bases: list[Path]) -> None:
    """Refuse `words` if one of them names a protected path."""
    local = _with_named_folders(words, bases)
    _check_draft_records(_without_messages(words), local)
    for word in _without_messages(words):
        for candidate in _candidates(word):
            expanded = _expand(candidate)
            # A variable left unexpanded names a directory this guard cannot
            # know; before a protected file name, refuse rather than guess.
            if "$" in expanded and Path(expanded).name in PROTECTED_NAMES:
                deny(
                    f"command names {Path(expanded).name} behind a variable the guard "
                    f"cannot expand ({candidate})"
                )
            for base in local:
                reason = protected(base / expanded)
                if reason:
                    deny(
                        f"command names a protected path ({candidate}): {reason}; "
                        "read facts with `callback facts list`"
                    )


def _above_home(
    words: list[str], bases: list[Path], *, dots: bool, destination: str | None = None
) -> Iterator[tuple[str, str]]:
    """Each path in `words` by which a destructive command reaches the data home, and why."""
    for word in _without_messages(words):
        for candidate in _candidates(word):
            for base in bases:
                named = Path(_canonical(str(base / _expand(candidate))))
                if reason := _reaches_home(named, into=word == destination, dots=dots):
                    yield candidate, reason


def _is_destructive(words: list[str]) -> bool:
    """Whether the command `words` removes, moves or copies over what it is given."""
    name = _program(words[0])
    return name in _DESTRUCTIVE and (name != "find" or any(w in _FIND_ACTIONS for w in words))


# `mv -t DIR x`, and `Move-Item -Destination DIR x`: the target is named by an option,
# whose name may be shortened, so the last word can be something that moves.
# `mv -T` is another option, so case counts.
_TARGET_OPTION = re.compile(r"-[A-Za-z]*t|--t[a-z-]*|-(?i:des[a-z]*)")
_TARGET_ATTACHED = re.compile(r"-t.+|--t[a-z-]*=.*", re.DOTALL)


def _destination(words: list[str]) -> str | None:
    """Where a command that copies or moves puts things, if it only adds them there."""
    if _program(words[0]) not in _COPIES or any(_RECURSIVE.fullmatch(w) for w in words):
        return None
    words = _without_messages(words)
    positional = [n for n, w in enumerate(words) if n and not w.startswith("-")]
    if not positional:
        return None
    last = positional[-1]
    if _program(words[0]) != "rsync":  # Its `-t` keeps the files' times.
        if any(_TARGET_ATTACHED.fullmatch(w) for w in words):
            return None
        named = [n + 1 for n, w in enumerate(words) if _TARGET_OPTION.fullmatch(w)]
        if named:
            return words[last] if last in named else None
    return words[last] if len(positional) >= 2 else None


def _check_reach(
    started: list[str], bases: list[Path], *, unread: str | None, is_text: bool, dots: bool
) -> None:
    """Refuse a command that removes, moves or copies over a directory above the data home.

    `started` and `unread` come from `_started`. `is_text` says that the words stand in a
    here-document, which may be prose: "we copy / move files" starts no program `we`.
    `dots` is `_reaches_home`'s.
    """
    while started and started[-1] == "}":
        started = started[:-1]
    if not started:
        return
    if unread is None and _is_destructive(started):
        for candidate, reason in _above_home(
            started, bases, dots=dots, destination=_destination(started)
        ):
            deny(
                f"command names a protected path ({candidate}): {reason}; "
                "read facts with `callback facts list`"
            )
        return
    if unread is None:
        if is_text or _program(started[0]) in _NOT_PREFIXES:
            return
        comment = next((n for n, w in enumerate(started) if w.startswith("#")), len(started))
        started = started[:comment]
        acts = max((n for n, w in enumerate(started) if w in _FIND_ACTIONS), default=0)
        at = next(
            (
                n
                for n, w in enumerate(started)
                if n and _program(w) in _DESTRUCTIVE and (_program(w) != "find" or n < acts)
            ),
            None,
        )
        if at is None:
            return
        unread, started = _program(started[0]), started[at:]
        found = _above_home(started, bases, dots=dots, destination=_destination(started))
    else:
        found = _above_home(started, bases, dots=dots)
    for candidate, _ in found:
        deny(
            f"the guard can't read `{unread}`, which stands before a command that names "
            f"{candidate}, a directory above the data home. Write the command without "
            f"`{unread}`, or name the exact files or folders it is for"
        )


# An option after which a shell, `su`, `script` or `cmd` takes a command as text.
# A shell takes it anywhere in a cluster: `sh -ce '...'`.
_COMMAND_OPTION = re.compile(r"-[a-z]{0,6}c[a-z]{0,6}|--command|//?c", re.IGNORECASE)
_MAX_NESTED = 8


def _command_texts(started: list[str]) -> list[str]:
    """The texts that the command `started` runs as commands: what `eval` is given, and
    what follows `-c`. Options may stand between `-c` and its text (`bash -c -e '...'`),
    so every later word with a space in it counts."""
    if not started or _program(started[0]) in _NOT_PREFIXES:
        return []
    if started[0] == "eval":
        return [" ".join(started[1:])]
    if _program(started[0]) in {"powershell", "pwsh"}:  # These need no option.
        return [w for w in started[1:] if re.search(r"\s", w)]
    texts = [w.split("=", 1)[1] for w in started if w.startswith("--command=")]
    at = next((n for n, w in enumerate(started) if _COMMAND_OPTION.fullmatch(w)), len(started))
    return texts + [w for w in started[at + 1 :] if re.search(r"\s", w)]


# A here-document: the line that opens it, kept, and its text up to the closing word.
_HERE_DOCUMENT = re.compile(
    r"((?<!<)<<-?[ \t]*(['\"]?)([\w-]+)\2[^\n]*)\n.*?^[ \t]*\3$", re.DOTALL | re.MULTILINE
)


_CONTINUED = re.compile(r"\\\r?\n")


def check_bash(
    command: str, bases: list[Path], *, nested: int = 0, powershell: bool = False
) -> None:
    """Refuse `command`, run in one of `bases`, if it breaks a rule of the module docstring.
    `powershell` says that it was rewritten from PowerShell or cmd (`_as_bash`)."""
    if nested > _MAX_NESTED:
        deny("commands nested too deeply to check; run the inner one by itself")
    # Every directory any part of the command may run in, gathered before any
    # path is checked: `echo facts.yaml | (cd ~/.callback && xargs rm)` names
    # the file before the `cd` that it is relative to. Each `cd` may or may not
    # have run, so it doubles the candidates. They are capped because checking
    # too many outlasts the hook's timeout, and a hook that times out does not
    # block.
    if _CONTINUED.search(command):
        # A backslash at the end of a line joins it to the next one. Judged that way
        # first, then line by line too, since in quoted text it may join nothing.
        joined_lines = _CONTINUED.sub("", command)
        check_bash(joined_lines, bases, nested=nested + 1, powershell=powershell)
    segments = _segments(command)
    for segment in segments:
        target = _cd_target(_command_words(segment))
        if target is None:
            # `command cd x`
            target = _cd_target(_started(segment, bases)[0])
        if target is not None:
            bases = _moved(bases, target)
    # Bounded, since the pattern reads to the end for every `<<` that nothing closes.
    outside = _HERE_DOCUMENT.sub(r"\1", command) if command.count("<<") <= 20 else command
    commands = {tuple(s) for s in _segments(outside)} if outside != command else None
    for segment in segments:
        words = _command_words(segment)
        # Assignments count too: `C='callback facts confirm'; script -qc "$C"`
        # carries the command in a variable, and a leading `GIT_EDITOR=...` runs it.
        leading = segment[: len(segment) - len(words)] if words else segment
        # Joined, because an unquoted backtick splits
        # `` `callback facts confirm` `` into three words.
        joined = " ".join(segment)
        named = joined if _CANDIDATE_TEXT.search(joined) else None
        code = joined if _CANDIDATE_CODE.search(joined) else None
        # A search or `git` may mention the text (a commit message, a log
        # search). It may not run it, through a substitution or through `git -c`,
        # whose aliases, editor and pager run commands.
        mention_only = (
            bool(words)
            and Path(words[0]).name in _MENTION_ONLY
            and not _git_config_runs(words)
            and not any(_names_candidate_only(w) for w in leading)
            and not any(_SUBSTITUTION.search(w) for w in segment)
        )
        if named is not None and not mention_only:
            deny(
                f"`callback {_named(named)}` must be typed by the candidate in their own "
                "terminal, not run through another command"
            )
        if code is not None and not mention_only:
            deny(
                "code that confirms facts or activates notes runs only as `callback`, "
                "typed by the candidate; read with `callback facts list` or `notes list`"
            )
        # An assignment runs what it substitutes: `A="$(rm facts.yaml)"`. One
        # that only names a path, `CALLBACK_HOME=~/.callback`, writes nothing.
        _check_paths([w for w in leading if _SUBSTITUTION.search(w)], bases)
        if not words:
            continue
        # By basename: `.venv/bin/callback` is the same command as `callback`.
        names = [Path(w).name for w in words]
        for sub in _CANDIDATE_ONLY:
            if _runs(names, ["callback", *sub]) or _runs(names, ["-m", "core.cli", *sub]):
                deny(
                    f"`callback {' '.join(sub)}` must be typed by the candidate "
                    "in their own terminal"
                )
        # Erasing the data home asks nothing and cannot be undone, so it is the
        # candidate's step too, refused on the same terms.
        if _DELETE_ALL.search(joined) and not mention_only:
            deny(
                "`callback delete-all` erases the data home with no undo; the candidate "
                "runs it in their own terminal"
            )
        # A redirect turns any command into a write: `ls > facts.yaml` truncates
        # the file.
        redirects = _writes(words)
        # A substitution runs a command inside the argument: `ls "$(rm x)"` is
        # an `rm`.
        substitutes = any(_SUBSTITUTION.search(w) for w in segment)
        if _cd_target(words) is not None and not redirects and not substitutes:
            continue
        if words[0] in _LOOK_ONLY and not redirects and not substitutes:
            continue
        started, inside, unread = _started(segment, bases)
        _check_paths(words, inside)
        if any(_program(w) == "xargs" for w in segment) and any(
            w.startswith(("-I", "-i", "--replace")) for w in segment
        ):
            # `xargs -I{} mv {} logs/`: there `{}` stands for a name xargs reads, and is
            # not a brace that may expand to the data home's.
            started = [w.replace("{}", "xargs-item") for w in started]
        if segment[0] in _KEYWORDS - {"time"}:
            # `do mv "$f" "${f%.txt}.md"`: nor is what is left of a `${...}` such a brace.
            # Not after `time`, a program like `nice`: `time rm -rf ~/${D}` stays refused.
            started = [re.sub(r"\$\{[^{}]*\}", "value", _expand(w)) for w in started]
        _check_reach(
            started,
            _with_named_folders(words, inside),
            unread=unread,
            is_text=commands is not None and tuple(segment) not in commands,
            dots=powershell,
        )
        for text in _command_texts(started):
            if started and _program(started[0]) in {"powershell", "pwsh", "cmd"}:
                check_bash(_as_bash(text), inside, nested=nested + 1, powershell=True)
            else:
                check_bash(text, inside, nested=nested + 1, powershell=powershell)


# `$env:HOME`, `${env:HOME}`, `$home` in any case, and cmd's `%USERPROFILE%`.
_PS_VARIABLE = re.compile(r"\$\{env:(\w+)\}|\$env:(\w+)|%(\w+)%|\$(home)\b", re.IGNORECASE)
_PS_LOCATION = re.compile(r"(?i)(?<![\w-])(?:set-location|push-location|sl)(?![\w-])")


def _as_bash(command: str) -> str:
    """A PowerShell or cmd `command` in the form `check_bash` reads."""

    # To the variables, which `_expand` spells out after the command is split
    # into words, and not to the path: a home with a space in it
    # (`C:/Users/A B`) would be split in two.
    def renamed(m: re.Match[str]) -> str:
        name = next(filter(None, m.groups())).upper()
        if name in {"HOME", "USERPROFILE"}:
            return "$HOME"
        return "$CALLBACK_HOME" if name == "CALLBACK_HOME" else m[0]

    return _PS_LOCATION.sub("cd", _PS_VARIABLE.sub(renamed, command).replace("\\", "/")).replace(
        "`\n",
        "\\\n",  # PowerShell continues a line after a backtick.
    )


def check_powershell(command: str, cwd: Path) -> None:
    """Claude Code's PowerShell tool, read through the Bash rules and one more.

    The command is rewritten into the form `check_bash` reads: `$env:` paths
    spelled out, backslashes turned into the forward slashes Windows also
    accepts, and `Set-Location` read as `cd`. PowerShell has more ways to
    reach a path than those rules model (`-LiteralPath:`, provider paths,
    `Get-ChildItem | Remove-Item`), so a protected file name is also refused
    wherever it stands, in a search or a commit message too. A PowerShell
    command therefore can't mention `facts.yaml` at all; the Grep and Read
    tools can.
    """
    text = _as_bash(command)
    folded = text.casefold()
    for name in sorted(PROTECTED_NAMES):
        if re.search(rf"(?:^|[/\s'\"`(,=:]){re.escape(name)}(?![\w.-])", folded):
            deny(f"a PowerShell command names {name}; read facts with `callback facts list`")
    check_bash(text, [cwd], powershell=True)


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        tool = str(payload["tool_name"])
        tool_input = dict(payload.get("tool_input") or {})
        cwd = Path(str(payload.get("cwd") or Path.cwd()))
    except Exception as exc:
        deny(f"unreadable hook payload ({type(exc).__name__})")
        return 2
    if tool in WRITE_TOOLS:
        raw = tool_input.get("file_path") or tool_input.get("notebook_path")
        if not raw:
            deny(f"{tool} call with no path")
        reason = protected(cwd / _expand(_canonical(str(raw))))
        if reason:
            deny(reason)
    elif tool == "Bash":
        check_bash(str(tool_input.get("command", "")), [cwd])
    elif tool == "PowerShell":
        check_powershell(str(tool_input.get("command", "")), cwd)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
