"""What a test can observe about the file system on the platform it runs on."""

from __future__ import annotations

import os
import shutil
import stat
import time
from collections.abc import Callable
from pathlib import Path

WINDOWS = os.name == "nt"

# Re-reads `TZ` into the running process's local zone. POSIX only: Windows
# cannot switch a running process's zone, so a test that pins one skips there.
TZSET: Callable[[], None] | None = getattr(time, "tzset", None)

# Root reads a file whatever its mode; Windows has no root and no `geteuid`.
_GETEUID: Callable[[], int] | None = getattr(os, "geteuid", None)
ROOT = _GETEUID is not None and _GETEUID() == 0


def bash() -> str:
    """The full path of a real bash, to run a repository script with.

    A bare `"bash"` handed to `subprocess` on Windows is looked up in the system
    directory before PATH, and on a GitHub-hosted runner that finds
    `System32\\bash.exe`, the WSL launcher, which fails with no Linux
    distribution installed. So on Windows the first `bash.exe` on PATH outside
    the system directory and the Store's app aliases is used: Git Bash, which
    Claude Code itself needs there.
    """
    if not WINDOWS:
        found = shutil.which("bash")
        assert found, "no bash on PATH"
        return found
    system = Path(os.environ.get("SYSTEMROOT", "C:/Windows")).resolve()
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        if not entry:
            continue
        candidate = Path(entry) / "bash.exe"
        resolved = candidate.resolve()
        if not candidate.is_file() or "windowsapps" in str(resolved).casefold():
            continue
        if resolved.is_relative_to(system):
            continue
        return str(candidate)
    raise AssertionError("no bash.exe on PATH outside the system directory (install Git Bash)")


def expected_mode(path: Path, posix: int) -> int:
    """The permission bits `path` reads back with when it was set to `posix`.

    On POSIX that is `posix` itself, compared exactly. Windows keeps no
    owner/group/other bits: `chmod` sets only the read-only attribute from the
    owner-write bit, and `stat` reports every file as 0o666 or 0o444 and every
    directory as 0o777. Privacy there comes from the profile directory's
    access-control list, which these bits do not describe. What is still
    checked on Windows is the one bit it keeps: whether the file is writable.
    """
    if not WINDOWS:
        return posix
    if path.is_dir():
        return 0o777
    return 0o666 if posix & stat.S_IWUSR else 0o444


def mode_of(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)
