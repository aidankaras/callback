"""Filesystem boundary for user data.

All user data lives under a single private directory so that a path check is
sufficient to prove that a write cannot reach the repository. Symlinks are
resolved before comparison: a link inside the home that points outside it is
an escape.

Two callback processes can run at once: a person's terminal and a Claude session, or
two sessions. A write replaces a file whole, and whatever reads a file, changes it and
writes it back holds a lock meanwhile (`locked`).
"""

from __future__ import annotations

import os
import random
import re
import secrets
import shutil
import sys
import threading
import time
from collections.abc import Callable, Generator, Iterator
from contextlib import ExitStack, contextmanager, suppress
from pathlib import Path

DEFAULT_HOME = Path.home() / ".callback"
DIR_MODE = 0o700
FILE_MODE = 0o600


class OutsideHomeError(ValueError):
    """Raised when a requested path resolves outside the data home."""


class DataHomeError(OSError):
    """The data home cannot be written; the message says what to do about it."""


class BusyError(DataHomeError):
    """Another callback process kept a lock for longer than this one could wait."""


def _unwritable(home: Path, exc: OSError) -> DataHomeError:
    reason = exc.strerror or type(exc).__name__
    return DataHomeError(
        f"callback cannot write to its data folder, {home} ({reason}). Make that folder one you "
        "can write to, or set CALLBACK_HOME to another folder of yours, then run this again"
    )


def expanded(path: Path) -> Path:
    """`path` with a leading `~` spelled out, or as it is when it names no user:
    `~nobody/x` is then reported as a file that is not there."""
    try:
        return path.expanduser()
    except RuntimeError:
        return path


def callback_home() -> Path:
    """Return the configured data home, honouring the `CALLBACK_HOME` override."""
    override = os.environ.get("CALLBACK_HOME")
    return expanded(Path(override)) if override else DEFAULT_HOME


def ensure_home() -> Path:
    """Create the data home and its standard subdirectories with mode 0700.

    Any missing parent directories of the data home are also created at 0700 —
    `Path.mkdir(parents=True)` alone would leave those at the umask default, which
    would contradict the private-by-default requirement for anything under the
    home. Parents that already existed are left untouched.
    """
    home = callback_home()
    try:
        _create_missing_parents(home)
        home.mkdir(mode=DIR_MODE, exist_ok=True)
        home.chmod(DIR_MODE)
        for name in ("inbox", "outputs", "targets", "briefs", "base"):
            sub = home / name
            sub.mkdir(mode=DIR_MODE, exist_ok=True)
            sub.chmod(DIR_MODE)
    except OSError as exc:
        raise _unwritable(home, exc) from exc
    return home


def _create_missing_parents(path: Path) -> None:
    """Create any missing ancestor directories of `path` at mode 0700.

    Only chmods directories this call actually creates. An ancestor that already
    exists is left exactly as it was — it belongs to whoever put it there, not to
    this tool.
    """
    missing: list[Path] = []
    ancestor = path.parent
    # A drive that is not there has no parent to stop at: `Z:/` is its own.
    while not ancestor.exists() and ancestor != ancestor.parent:
        missing.append(ancestor)
        ancestor = ancestor.parent
    for directory in reversed(missing):
        # `exist_ok`: another process may be creating the same ones right now.
        directory.mkdir(mode=DIR_MODE, exist_ok=True)
        directory.chmod(DIR_MODE)


def resolve_inside(relative: str) -> Path:
    """Resolve `relative` against the data home and reject any escape.

    Resolves symlinks before comparing, so a link inside the home that points
    outside it is treated the same as a literal `../` traversal.
    """
    home = callback_home().resolve()
    candidate = (home / relative).resolve()
    if candidate != home and home not in candidate.parents:
        raise OutsideHomeError(f"{relative!r} resolves outside {home}")
    return candidate


def private_dir(relative: str) -> Path:
    """Create `relative` under the data home, and every missing directory on the
    way to it, at mode 0700; return its resolved path.

    Resolved through `resolve_inside` first, so a traversal or a symlink out
    of the home is refused before anything is created. A home that does not
    exist yet is created first, with `ensure_home`, so the first command run
    on a new machine does not depend on another having run before it.
    """
    if not callback_home().exists():
        ensure_home()
    target = resolve_inside(relative)
    home = callback_home().resolve()
    missing: list[Path] = []
    current = target
    while current != home and not current.exists():
        missing.append(current)
        current = current.parent
    try:
        for directory in reversed(missing):
            directory.mkdir(mode=DIR_MODE, exist_ok=True)
            directory.chmod(DIR_MODE)
    except OSError as exc:
        raise _unwritable(callback_home(), exc) from exc
    return target


_IN_USE_WAIT = 1.5


def patient[T](action: Callable[[], T]) -> T:
    """`action()`, tried again for a moment while Windows says the file is in use.

    Windows refuses to replace, move, remove or read a file that another program has open
    in the wrong way, and a virus scanner or another callback process has one open for some
    milliseconds. A file that a person has open stays so, and the refusal is raised. The
    other systems never refuse for that reason, so there the first answer counts.
    """
    deadline = time.monotonic() + _IN_USE_WAIT
    while True:
        try:
            return action()
        except PermissionError:
            if os.name != "nt" or time.monotonic() >= deadline:
                raise
        time.sleep(0.02)


LOCK_DIR = ".locks"
_LOCK_WAIT = 30.0
_held = threading.local()


def _take(fd: int) -> bool:
    """Lock the open file `fd` for this process, or say that another one has it."""
    try:
        if sys.platform == "win32":
            import msvcrt

            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (BlockingIOError, PermissionError):
        return False
    except OSError as exc:
        raise DataHomeError(
            f"callback cannot lock files in its data folder, {callback_home()} "
            f"({exc.strerror or type(exc).__name__}), so two commands at once could lose each "
            "other's changes. Set CALLBACK_HOME to a folder on this computer's own disk, then "
            "run this again"
        ) from exc
    return True


def _is_at(fd: int, path: Path) -> bool:
    """Whether `path` still names the open file `fd`: `delete_all` may have removed it, and
    a lock on a removed file keeps nobody out."""
    try:
        return os.path.samestat(os.fstat(fd), path.stat(follow_symlinks=False))
    except OSError:
        return False


def _acquire(path: Path, what: str, wait: float) -> int:
    """The lock file at `path`, open and locked, once whoever has it lets go."""
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    deadline = time.monotonic() + wait
    while True:
        try:
            fd = patient(lambda: os.open(path, flags, FILE_MODE))
        except OSError as exc:
            raise _unwritable(callback_home(), exc) from exc
        try:
            if _take(fd) and _is_at(fd, path):
                return fd
        except BaseException:
            os.close(fd)
            raise
        os.close(fd)
        if time.monotonic() >= deadline:
            raise BusyError(
                f"another callback command is still changing {what}, so this one stopped and "
                "changed nothing. Let the other one finish, then run this again"
            )
        time.sleep(random.uniform(0.005, 0.03))


@contextmanager
def locked(
    name: str, what: str, *, wait: float | None = None, optional: bool = False
) -> Generator[None]:
    """Keep every other callback process, and thread, out of the block under lock `name`.

    The operating system holds the lock for as long as the process has the file open, so one
    that was killed locks nobody out; the file itself stays and means nothing. Taking a lock
    this thread already has is free. `BusyError` after `wait` seconds names `what` is being
    changed. Never held while a person is asked something.

    With `optional` the block runs without the lock where none can be made, as in a folder
    this process may only read: for one that only reads, or removes everything.

    Without a data home there is nothing to protect yet, and none is created.

    Order, where one block needs two: a job's (`job_lock`), then the application record's.
    """
    if not callback_home().exists():
        yield
        return
    mine: set[Path] = _held.__dict__.setdefault("paths", set())
    path = resolve_inside(LOCK_DIR) / f"{name}.lock"
    if path in mine:
        yield
        return
    fd: int | None = None
    try:
        private_dir(LOCK_DIR)
        fd = _acquire(path, what, _LOCK_WAIT if wait is None else wait)
    except BusyError:
        raise
    except DataHomeError:
        if not optional:
            raise
    if fd is None:
        yield
        return
    mine.add(path)
    try:
        yield
    finally:
        mine.discard(path)
        os.close(fd)


@contextmanager
def job_lock(job_id: str, *, optional: bool = False) -> Generator[None]:
    """`locked` for one job's folder: its draft, seal and packet. A build takes seconds, so a
    second one waits longer than for the other locks."""
    # Not every caller has checked the id yet; two that end up alike only wait for each other.
    name = re.sub(r"[^a-z0-9-]", "_", job_id)[:80]
    what = f"the documents of {job_id!r}"
    with locked(f"job-{name}", what, wait=max(120.0, _LOCK_WAIT), optional=optional):
        yield


# `tempfile` would do the next two jobs, but on Windows it takes "access is
# denied" for a name already in use and tries another, without end: in a folder
# that refuses writes, a command would hang instead of saying so.
def new_beside(path: Path) -> tuple[int, Path]:
    """An open file under a new random name in `path`'s folder, 0600; the caller
    closes the descriptor and moves or removes the file."""
    flags = os.O_RDWR | os.O_CREAT | os.O_EXCL
    for extra in ("O_BINARY", "O_NOINHERIT", "O_NOFOLLOW"):
        flags |= getattr(os, extra, 0)
    name = path.with_name(f".{path.name}.{secrets.token_hex(8)}.tmp")
    return os.open(name, flags, FILE_MODE), name


def staging_dir(parent: Path) -> Path:
    """A new directory, 0700 and randomly named, inside the data home's `parent`."""
    staging = parent / f".staging.{secrets.token_hex(8)}"
    try:
        staging.mkdir(mode=DIR_MODE)
    except PermissionError as exc:
        raise _unwritable(callback_home(), exc) from exc
    return staging


def discard_dir(folder: Path) -> None:
    """Remove a folder callback made for itself, as far as the system lets it. The files of a
    seal are read-only, which Windows does not remove."""
    for item in folder.rglob("*"):
        if item.is_file() and not item.is_symlink():
            item.chmod(FILE_MODE)
    shutil.rmtree(folder, ignore_errors=True)


def write_private(path: Path, text: str) -> None:
    """Write `text` to `path` atomically at mode 0600; see `write_private_bytes`."""
    write_private_bytes(path, text.encode("utf-8"))


def write_private_bytes(path: Path, data: bytes) -> None:
    """Write `data` to `path` atomically, at mode 0600, without ever truncating it in place.

    The temporary file comes from `new_beside`, in the same directory as
    `path` -- never a system temp directory, since a rename across
    filesystems is not atomic. It is created exclusively, at 0600,
    under a random name, so nothing can be planted at that name in advance
    (a name derived from the pid could be, as a symlink the write would then
    follow). `os.replace` then swaps it into place in one atomic step; if
    `path` is itself a symlink, the link is replaced, never written through.
    On Windows a `path` that is in use is tried again for a moment (`patient`).
    A failure only ever touches the temporary file, which is removed before
    the exception propagates.
    """
    try:
        fd, tmp = new_beside(path)
    except PermissionError as exc:
        raise _unwritable(callback_home(), exc) from exc
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        patient(lambda: tmp.replace(path))
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def delete_all() -> Iterator[Path]:
    """Remove every file and directory under the data home, yielding each path
    as it is removed rather than only after the whole walk finishes.

    This is a command whose entire job is deleting personal data, so a
    failure partway through must not leave the caller unable to tell what
    already vanished — yielding lazily lets a caller (see `core.cli`) report
    each removal as it happens, instead of only learning about any of them
    once every removal has already succeeded.

    Only descends into the resolved home and never follows a symlink out of
    it: a symlink is unlinked directly rather than resolved and traversed,
    whether it points at a file or a directory. Every other non-directory
    entry — a FIFO, a socket, a device node, anything `iterdir` can return
    that isn't a directory — is unlinked the same way, rather than silently
    left behind because it matched none of a fixed list of expected kinds.
    The home directory itself is left in place, empty, rather than removed
    outright, so a subsequent `ensure_home()` has nothing to recreate.

    Only ever touches what's under the data home; anything stored elsewhere
    is not this function's concern.

    Every lock is taken before the first removal, so a command that is still
    writing makes this one raise `BusyError` with everything in place. The lock
    files go last: Windows does not remove one that is held.
    """
    home = callback_home().resolve()
    if not home.is_dir():
        return
    locks = home / LOCK_DIR
    # A link or a plain file there is not callback's, and goes like any other entry.
    lockable = not locks.is_symlink() and (locks.is_dir() or not locks.exists())

    def _walk(directory: Path) -> Iterator[Path]:
        for entry in sorted(directory.iterdir()):
            if entry == locks and lockable:
                continue
            if entry.is_dir() and not entry.is_symlink():
                yield from _walk(entry)
                entry.rmdir()
                yield entry
            else:
                try:
                    entry.unlink()
                except PermissionError:
                    # Windows does not remove a read-only file, and a sealed
                    # document and the signing key are read-only.
                    if entry.is_symlink():
                        raise
                    entry.chmod(FILE_MODE)
                    entry.unlink()
                yield entry

    if not lockable:
        yield from _walk(home)
        return
    known = locks.is_dir()
    with _every_lock(locks):
        yield from _walk(home)
    # One that another command has opened since is in use again, and holds nothing.
    with suppress(OSError):
        for entry in [*sorted(locks.iterdir()), locks]:
            patient(entry.rmdir if entry == locks else entry.unlink)
            if known:
                yield entry


@contextmanager
def _every_lock(locks: Path) -> Generator[None]:
    """Every lock there is, in the order `locked` asks for: jobs, then the rest."""
    names = {p.stem for p in locks.glob("*.lock")} | {"applications", "facts"}
    with ExitStack() as held:
        for name in sorted(names, key=lambda n: (not n.startswith("job-"), n)):
            held.enter_context(locked(name, "your data", optional=True))
        yield
