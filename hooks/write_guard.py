#!/usr/bin/env python3
r"""PreToolUse guard: an assistant may not write the fact store or a sealed document.

Claude Code runs this before every Write, Edit, MultiEdit, NotebookEdit, Bash
and PowerShell call, passing the call as JSON on stdin. Exit 2 blocks the call and
shows stderr to the model; exit 0 lets it through.

What is protected, under `$CALLBACK_HOME` (default `~/.callback`):

- `facts.yaml`, the fact store. Facts enter it only through
  `callback facts add`, which marks them unconfirmed, and become usable only
  through `callback facts confirm`, which only the candidate can answer, and
  go out of use only through `callback facts retire`, likewise theirs. A tool
  that could write the store directly could skip all three.
- `notes.yaml`, the candidate's standing preferences. An assistant may
  propose or retire a note through `callback`; only the candidate activates
  one, with `callback notes activate` at their own terminal.
- anything under an `outputs/<job>/final/` or `packet/` directory.
- `applications.yaml`, the application record the volume limits read.
- key, ledger and database files.
- and, wherever the plugin lives, this guard, its launcher `run_guard.sh` and its
  `hooks.json`.

Everything else is allowed, including files outside the data home: the hook
runs on every write in the session, and confining all writes to the data
home would stop the assistant editing anything else at all.

Every path is resolved before comparison, so `..` and symlinks cannot reach a
protected file, and a directory holding a protected file counts as protected:
removing or moving it rewrites what is inside. For Bash, the command is split
into simple commands at shell operators and line breaks; `~`, `$HOME` and
`$CALLBACK_HOME` are expanded; and every word is resolved against the
session's working directory, every `cd` or `pushd` target, and any `-C` or
`--directory` argument. A command naming a protected path is refused whether
it reads or writes it -- telling the two apart in an arbitrary command is not
reliable (`cat x | tee x`, `sed -n` against `sed -i`) and nothing needs the
raw store, which `callback facts list` reads -- except `ls`, `stat` and `du`,
which only look, unless the command substitutes another (`$(...)`, a
backtick, `<(...)`) or redirects into a file -- and the argument of a `-m`
commit message. The commands only the candidate may run, `callback facts
confirm`, `callback facts retire` and `callback notes activate`,
are refused in command position, and anywhere else in a command except as the
text a search or `git` is given; so is `callback delete-all`. A command that
removes, moves or copies over a directory above the data home (`rm -rf ~`) is
refused, since it reaches every protected file at once. Names are compared
without case, and on Windows the `\\?\` and `\\localhost\C$` spellings of a
path are folded to its drive path. A PowerShell command is rewritten into the
form the Bash rules read (`check_powershell`) and is also refused if it names
a protected file anywhere. Any payload this script cannot read
is denied: a guard that fails open would imply a guarantee it does not give.

Bash guarding is defence in depth, not containment. For the candidate-only
commands in particular, a phrase split across words (`conf''irm`, a variable
holding only `activate`) or a script written to a file and then run is not
caught, and neither is Python that imports the modules behind them under
another name; the guard stops an assistant steered into running them, not one
set on it. A shell is a general tool, and a command that builds a path at run
time -- from a variable other than `CALLBACK_HOME`, from `find`, from an
encoded string -- is not caught.
It stops an assistant *accidentally* writing a protected file, which is the
failure that matters in normal use; it does not stop one determined to.

Standard library only, so it starts quickly on every tool call and does not
depend on the package being installed.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import shlex
import sys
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
    return (Path(raw) if raw else Path.home() / ".callback").expanduser().resolve()


# `${NAME:-default}` and its kin: the variable's value if it is set (and, with
# the colon, not empty), the default otherwise. The docs' "default
# `~/.callback`" is written `${CALLBACK_HOME:-$HOME/.callback}` in a shell.
_DEFAULTED = re.compile(r"\$\{(\w+)(:?)[-=]([^{}]*)\}")


def _expand(raw: str) -> str:
    """`raw` with `~`, `$HOME` and `$CALLBACK_HOME` spelled out, as a shell would."""
    home = str(data_home())
    user_home = str(Path.home())

    def defaulted(m: re.Match[str]) -> str:
        value = os.environ.get(m[1])
        unset = value is None or (m[2] == ":" and value == "")
        return m[3] if unset else f"${{{m[1]}}}"

    # Innermost first, until nothing changes: a default may itself hold a
    # braced variable, `${CALLBACK_HOME:-${HOME}/.callback}`. Bounded, since a
    # value could in principle spell a variable again.
    for _ in range(8):
        before = raw
        for var, value in (
            ("${CALLBACK_HOME}", home),
            ("$CALLBACK_HOME", home),
            ("${HOME}", user_home),
            ("$HOME", user_home),
        ):
            raw = raw.replace(var, value)
        raw = _DEFAULTED.sub(defaulted, raw)
        if raw == before:
            break
    if raw == "~" or raw.startswith("~/"):
        raw = user_home + raw[1:]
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


def _folded(path: Path) -> tuple[str, ...]:
    return tuple(part.casefold() for part in path.parts)


def _inside_home(target: Path, home: Path) -> tuple[str, ...] | None:
    """`target`'s parts below the data home, case-folded, or None if it is not
    there. Compared without case: Windows and a default macOS volume treat
    `FACTS.YAML` and `facts.yaml` as one file. On a case-sensitive file
    system this also guards the other spelling, which costs nothing."""
    t, h = _folded(target), _folded(home)
    return t[len(h) :] if t[: len(h)] == h else None


def _holds_home(target: Path) -> bool:
    """Whether `target` is a directory above the data home: removing, moving or
    copying over it reaches every protected file inside."""
    t, h = _folded(target.resolve()), _folded(data_home())
    return len(t) < len(h) and h[: len(t)] == t


def protected(path: Path) -> str | None:
    """Why `path` may not be written, or `None` if it may.

    A directory counts as protected when anything protected lies inside it:
    deleting or moving `outputs/<job>` rewrites the `final/` beneath it.
    """
    path = Path(_canonical(str(path)))
    home = data_home()
    if _GLOB.search(path.name):
        # A wildcard is not resolvable to one file here, and expanding it
        # would only see the files that exist at this moment. Inside the data
        # home it may name any of them, `rm ~/.callback/facts.*` included.
        if _inside_home(path.parent.resolve(), home) is not None:
            return "a wildcard inside the data home may name a protected file"
        return None
    target = path.resolve()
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
    if target.is_dir() and any(
        p.name.casefold() in PROTECTED_NAMES or p.name.casefold() in SEALED_DIRS
        for p in target.rglob("*")
    ):
        return f"{target} holds protected files; use `callback delete-all` to remove your data"
    return None


def _segments(command: str) -> list[list[str]]:
    """`command` as simple commands, each a list of words, split at shell operators."""
    lexer = shlex.shlex(command.replace("\n", " ; "), posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    # Newlines became ";" above, so the whole command is one logical line and
    # shlex's default comment character would swallow everything after the
    # first unquoted "#" -- including the command on the next line. A guard
    # that reads less than the shell will run fails open, so nothing is
    # treated as a comment: a protected path named in one is checked too.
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

    `uv run`'s own flags are kept rather than skipped. Which of them take a
    value cannot be known here, and guessing cost the guard twice: consuming
    the word after every flag hid `uv run --directory <dir> rm ../facts.yaml`
    from the directory tracking below, and let a boolean flag such as
    `--locked` swallow the word that named `callback facts confirm`. Left in
    place, a flag is an unrecognised word, which every check below is safe
    against."""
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
# reads its answer from `/dev/tty`. Either can also run as text another
# command is handed, as `callback facts confirm` can:
# `script -qc "..."` gives it a pseudo-terminal, under which `/dev/tty` opens
# and confirmation succeeds with no one at the keyboard, and `bash -c`,
# `watch`, `flock`, `find -exec` or `awk`'s `system()` run it the same way.
# Listing the runners cannot be complete, so the rule is inverted: a word
# naming `facts confirm` is allowed only in a command that merely mentions
# text, and refused everywhere else. That also refuses a harmless
# `timeout 10 grep "facts confirm"`; the guard does not model what a runner
# runs.
_MENTION_ONLY = frozenset({"grep", "egrep", "fgrep", "rg", "git"})
_CANDIDATE_ONLY = (("facts", "confirm"), ("facts", "retire"), ("notes", "activate"))
# Any run of separators: the shell reads the same command however many spaces
# or tabs stand between its words, and a bound on them is a gap to step through.
_CANDIDATE_TEXT = re.compile(r"facts\W+(?:confirm|retire)|notes\W+activate", re.IGNORECASE)


# The modules that can change what only the candidate decides, named as Python
# imports them: `python -c "from core.notes import activate; ..."` can hand
# `activate` a fake terminal, and `core.profile.store` can save a confirmed
# fact, without the words the pattern above looks for. Refused on the same
# terms. Paths (`core/notes.py`) are not matched: naming the file runs nothing.
_CANDIDATE_CODE = re.compile(
    r"\bcore\.(?:notes|factscmd|profile\.store)\b"
    r"|\bfrom\s+core(?:\.profile)?\s+import\b[^;]*\b(?:notes|factscmd|store)\b"
)


_DELETE_ALL = re.compile(r"\bdelete-all\b", re.IGNORECASE)
# Words that run the command after them, skipped to find what actually runs.
_WRAPPERS = frozenset({"sudo", "doas", "xargs", "env", "command", "exec", "nohup", "time", "nice"})


def _command_name(words: list[str]) -> str:
    """The case-folded basename of the command `words` run, past any wrapper."""
    rest = list(words)
    while rest and Path(rest[0]).name.casefold() in _WRAPPERS:
        rest = rest[1:]
    return Path(rest[0]).name.casefold() if rest else ""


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
    """Whether `words` redirect output into a file. Any word holding `>` counts
    -- `;>` and `>(` included -- except a descriptor duplication (`2>&1`) and a
    redirect into /dev/null, which write nothing."""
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
# included. Named with a directory above the data home (`rm -rf ~`), each
# reaches every protected file at once, which naming the files never shows.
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


def _reaches_home(named: Path, *, into: bool) -> str | None:
    """Why a destructive command given `named` reaches the data home, if it does.

    A directory above the data home reaches all of it, unless `into` says the
    command only puts things inside that directory. A wildcard there reaches
    it only if the pattern can match the data home's own directory name under
    it (a shell's `*` skips a leading dot), so `rm ~/*.tmp` is not refused.
    """
    home = _folded(data_home())
    if _GLOB.search(named.name):
        here = _folded(named.parent.resolve())
        if len(here) < len(home) and home[: len(here)] == here:
            below, pattern = home[len(here)], named.name.casefold()
            dotted = pattern.startswith(".") or not below.startswith(".")
            if "{" in pattern or (fnmatch.fnmatchcase(below, pattern) and dotted):
                return "the wildcard can name the directory that holds the data home"
        return None
    if into or not _holds_home(named):
        return None
    return (
        "it is a directory above the data home, so the command reaches every protected file in it"
    )


def _check_paths(words: list[str], bases: list[Path], *, command: str = "") -> None:
    local = list(bases)
    checked: list[str] = []
    skip_next = False
    for n, word in enumerate(words):
        if skip_next:
            skip_next = False
            continue
        # A message is text, unless the shell runs part of it first.
        if word in _MESSAGE_FLAGS and not (
            n + 1 < len(words) and _SUBSTITUTION.search(words[n + 1])
        ):
            skip_next = True
            continue
        if word in {"-C", "--directory"} and n + 1 < len(words):
            local += [base / _expand(words[n + 1]) for base in bases]
        elif word.startswith("--directory="):
            local += [base / _expand(word.split("=", 1)[1]) for base in bases]
        checked.append(word)
    destructive = command in _DESTRUCTIVE and (
        command != "find" or any(w in _FIND_ACTIONS for w in words)
    )
    positional = [w for w in checked[1:] if not w.startswith("-")]
    recursive = any(_RECURSIVE.fullmatch(w) for w in words)
    destination = (
        positional[-1] if command in _COPIES and len(positional) >= 2 and not recursive else None
    )
    for word in checked:
        # A word may carry a path inside quotes or code, e.g. open('<path>','w').
        candidates = {word, *_PATH_IN_WORD.findall(word)}
        for candidate in candidates:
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
                if destructive and not reason:
                    named = Path(_canonical(str(base / expanded)))
                    reason = _reaches_home(named, into=word == destination)
                if reason:
                    deny(
                        f"command names a protected path ({candidate}): {reason}; "
                        "read facts with `callback facts list`"
                    )


def check_bash(command: str, cwd: Path) -> None:
    # Every directory any part of the command may run in, gathered before any
    # path is checked: `echo facts.yaml | (cd ~/.callback && xargs rm)` names
    # the file before the `cd` that it is relative to. Each `cd` may or may not
    # have run, so it doubles the candidates; past a few, checking them all
    # outlasts the hook's timeout, and a hook that times out does not block.
    segments = _segments(command)
    bases = [cwd]
    for segment in segments:
        target = _cd_target(_command_words(segment))
        if target is not None:
            bases += [base / _expand(target) for base in bases]
            if len(bases) > _MAX_BASES:
                deny("too many directory changes in one command to check; run them separately")
    for segment in segments:
        words = _command_words(segment)
        # The raw segment, assignments included: `C='callback facts confirm';
        # script -qc "$C"` carries the command in a variable, and a leading
        # `GIT_EDITOR=...` runs it. `git` is exempt as a place to mention the
        # text (a commit message, a log search) but not through `-c`, whose
        # aliases, editor and pager run commands.
        leading = segment[: len(segment) - len(words)] if words else segment
        # Searched across the words as well as in each: an unquoted backtick
        # splits `` `callback facts confirm` `` into three.
        joined = " ".join(segment)
        named = joined if _CANDIDATE_TEXT.search(joined) else None
        code = joined if _CANDIDATE_CODE.search(joined) else None
        # A search mentions text; a substitution inside its arguments runs it.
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
        # candidate's step too; named anywhere but in a search, it is refused.
        if _DELETE_ALL.search(joined) and not mention_only:
            deny(
                "`callback delete-all` erases the data home with no undo; the candidate "
                "runs it in their own terminal"
            )
        # A redirect turns any command into a write: `ls > facts.yaml` truncates
        # the file as surely as `echo`.
        redirects = _writes(words)
        # A substitution runs a command inside the argument: `ls "$(rm x)"` is
        # an `rm`, whatever runs first.
        substitutes = any(_SUBSTITUTION.search(w) for w in segment)
        if _cd_target(words) is not None and not redirects and not substitutes:
            continue
        if words[0] in _LOOK_ONLY and not redirects and not substitutes:
            continue
        _check_paths(words, bases, command=_command_name(words))


_PS_VARIABLE = re.compile(r"\$env:(CALLBACK_HOME|USERPROFILE|HOME)\b", re.IGNORECASE)
_PS_LOCATION = re.compile(r"(?i)(?<![\w-])(?:set-location|push-location|sl)(?![\w-])")


def check_powershell(command: str, cwd: Path) -> None:
    """Claude Code's PowerShell tool, read through the Bash rules and one more.

    The command is rewritten into the form `check_bash` reads: `$env:` paths
    spelled out, backslashes turned into the forward slashes Windows also
    accepts, and `Set-Location` read as `cd`. PowerShell has more ways to
    reach a path than those rules model (`-LiteralPath:`, provider paths,
    `Get-ChildItem | Remove-Item`), so in addition any word naming a
    protected file is refused wherever it stands, as a search or a commit
    message too. The cost is that a PowerShell command may not mention
    `facts.yaml` at all; the Grep and Read tools can.
    """

    # Rewritten to the variables `_expand` spells out after the command is
    # split into words, never to the path itself: a home path with a space
    # in it (`C:/Users/A B`) would be split into two harmless-looking words.
    def renamed(m: re.Match[str]) -> str:
        return "$CALLBACK_HOME" if m[1].upper() == "CALLBACK_HOME" else "$HOME"

    text = _PS_LOCATION.sub("cd", _PS_VARIABLE.sub(renamed, command).replace("\\", "/"))
    folded = text.casefold()
    for name in sorted(PROTECTED_NAMES):
        if re.search(rf"(?:^|[/\s'\"`(,=:]){re.escape(name)}(?![\w.-])", folded):
            deny(f"a PowerShell command names {name}; read facts with `callback facts list`")
    check_bash(text, cwd)


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        tool = str(payload["tool_name"])
        tool_input = payload.get("tool_input") or {}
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
        check_bash(str(tool_input.get("command", "")), cwd)
    elif tool == "PowerShell":
        check_powershell(str(tool_input.get("command", "")), cwd)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
