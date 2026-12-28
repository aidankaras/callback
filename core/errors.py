"""Saying what went wrong and what to do about it, without quoting what was parsed.

pydantic's and PyYAML's own messages reprint the input: a field's value, the
offending line with a caret beneath it. A document handed to a callback tool
may be any file on the machine, so a message that reached the model with its
contents would read files the session was never allowed to open. These keep
where the problem is and what kind it is, which is what fixing it needs.

`explain` is the one place a failure becomes a sentence, for the command line
and the MCP tools alike. A system error says only what the system calls it
("[Errno 13] Permission denied"), so `os_problem` adds the next step.
"""

from __future__ import annotations

import errno
import re
from typing import Any

import yaml
from pydantic import ValidationError
from pydantic_core import ErrorDetails


class RecordMended(UserWarning):
    """Something callback stored was out of order and is read as it must have been. The
    command line prints it; the message says what was put right."""


def validation_problems(exc: ValidationError) -> str:
    """Each error as `location: message`, without the input it rejected.

    A key the model does not define is shown as `<key>`: it came from the
    file, and a file's keys can be as private as its values.
    """

    def where(error: ErrorDetails) -> str:
        parts = [str(p) for p in error["loc"]]
        if error["type"] == "extra_forbidden" and parts:
            parts[-1] = "<key>"
        return ".".join(parts) or "(document)"

    return "; ".join(
        f"{where(error)}: {error['msg']}"
        for error in exc.errors(include_input=False, include_url=False)
    )


def load_yaml(text: str, loader: type[yaml.SafeLoader] = yaml.SafeLoader) -> Any:
    """`text` parsed as YAML; every way that can fail is a `yaml.YAMLError`.

    PyYAML builds a date from anything shaped like one, so an unquoted
    `2024-02-30` escapes it as a bare `ValueError`. It reads nested lists by
    calling itself, so thousands of them escape as a `RecursionError`.
    """
    try:
        return yaml.load(text, Loader=loader)  # a SafeLoader, by the parameter's type
    except ValueError as exc:
        raise yaml.MarkedYAMLError(
            problem="it holds a date or number that does not exist, such as 2024-02-30"
        ) from exc
    except RecursionError:
        # Without its cause: that is a traceback a thousand calls long.
        raise yaml.MarkedYAMLError(
            problem="it has lists or brackets nested too deeply to read"
        ) from None


def yaml_problem(exc: yaml.YAMLError) -> str:
    """Where a YAML document fails to parse and why, without its text.

    `problem` can quote a name from the file ("found undefined alias 'x'"), so
    quoted parts go.
    """
    if not isinstance(exc, yaml.MarkedYAMLError):
        return "not valid YAML"
    where = ""
    if exc.problem_mark is not None:
        where = f" at line {exc.problem_mark.line + 1}, column {exc.problem_mark.column + 1}"
    problem = re.sub(r"'[^']*'", "'...'", exc.problem or "")
    return f"not valid YAML{where}" + (f": {problem}" if problem else "")


# Windows' own numbers for "another program has this file open".
_IN_USE = frozenset({32, 33})
_NO_ROOM = frozenset({errno.ENOSPC, errno.EDQUOT})


def os_problem(exc: OSError) -> str:
    """What a system error means for the person, and what to do next."""
    # A failed rename names the temporary file first and the real one second.
    named = exc.filename2 or exc.filename
    where = str(named) if named is not None else "a file"
    if isinstance(exc, FileNotFoundError):
        return f"there is no file at {where}: check the path, and give the whole of it"
    if isinstance(exc, IsADirectoryError):
        return f"{where} is a folder: give the path of the file in it"
    if getattr(exc, "winerror", None) in _IN_USE:
        return f"{where} is open in another program: close it there, then run this again"
    if isinstance(exc, PermissionError):
        return (
            f"no permission to use {where}: close it if another program has it open, check that it "
            "is a file of yours and not a folder, then run this again"
        )
    if exc.errno in _NO_ROOM:
        return f"the disk is full, so {where} was not written: free some space, then run this again"
    return f"{where} could not be used ({exc.strerror or type(exc).__name__}): check it, then retry"


def explain(exc: BaseException) -> str:
    """`exc` as the person or the model should read it.

    callback's own errors carry their message; any parse or validation error
    inside one is described by location and kind rather than by the input it
    quoted, and any system error inside one by what to do about it.
    """
    message = str(exc)
    link: BaseException | None = exc
    while link is not None:
        if isinstance(link, ValidationError):
            clean = validation_problems(link)
        elif isinstance(link, yaml.YAMLError):
            clean = yaml_problem(link)
        elif isinstance(link, UnicodeDecodeError):
            clean = "it is not a text file saved as UTF-8: save it again as UTF-8 text"
        elif isinstance(link, OSError) and not type(link).__module__.startswith("core."):
            clean = os_problem(link)
        else:
            clean = None
        if clean is not None:
            raw = str(link)
            message = message.replace(raw, clean) if raw and raw in message else message
        link = link.__cause__ or link.__context__
    return message


def unparsed(origin: object, exc: yaml.YAMLError | UnicodeDecodeError) -> str:
    """Why the YAML file at `origin` could not be read, and how such a file is usually fixed."""
    if isinstance(exc, UnicodeDecodeError):
        return f"{origin} is not a text file saved as UTF-8: save it again as UTF-8 text"
    if isinstance(exc, yaml.MarkedYAMLError) and exc.problem_mark is None:
        return f"{origin} is {yaml_problem(exc)}. Correct it, then run this again"
    return (
        f"{origin} is {yaml_problem(exc)}. Look at that line and the one above it: a value "
        "holding a colon, a # or a comma needs double quotes around it. Then run this again"
    )
