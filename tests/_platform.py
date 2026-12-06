"""What a test can observe about the file system on the platform it runs on."""

from __future__ import annotations

import os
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
