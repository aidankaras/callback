"""Suite-wide guards."""

from __future__ import annotations

import getpass
import hashlib
import os
import socket
import tempfile
from pathlib import Path

import pytest

# Windows Python has no `socket.AF_UNIX`, and no test there opens one; a
# sentinel that no socket family equals keeps the guard below identical on POSIX.
_AF_UNIX: object = getattr(socket, "AF_UNIX", object())


def folder_name(user: str, checkout: Path) -> str:
    """A folder name with no whitespace, different for each user and checkout.

    pytest empties its base folder when it starts, so two checkouts sharing
    one would delete each other's files mid-run.
    """
    mark = hashlib.sha256(str(checkout).casefold().encode()).hexdigest()[:8]
    return "_".join([*user.split(), mark])


def pytest_configure(config: pytest.Config) -> None:
    """On Windows, keep the temporary tree free of whitespace.

    The write-guard tests write paths into shell commands unquoted, as a command
    names a path with no space in it. A Windows account named "First Last" puts a
    space in every default temporary path, and a command split there is not the
    command under test. Each checkout gets a folder of its own (`folder_name`).
    POSIX, and an explicit `--basetemp`, are left alone.
    """
    if os.name != "nt" or config.option.basetemp or " " not in tempfile.gettempdir():
        return
    parent = Path(os.environ.get("PUBLIC", "C:/Users/Public")) / "callback-pytest"
    parent.mkdir(exist_ok=True)  # pytest creates the base itself, but not its parent
    checkout = Path(__file__).resolve().parent.parent
    config.option.basetemp = str(parent / folder_name(getpass.getuser(), checkout))


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test may reach the network: a passing test must not depend on a
    remote service being up, or on what it happens to return today. Local
    (Unix-domain) sockets are still allowed, and so is `socket.socketpair`:
    Windows has no native one, so Python builds it from a loopback listener
    and a `connect` to it, which asyncio's event loop does on every start."""
    real_connect = socket.socket.connect
    real_socketpair = socket.socketpair
    pairing = False

    def guarded(self: socket.socket, address: object) -> None:
        if self.family == _AF_UNIX or pairing:
            real_connect(self, address)  # type: ignore[arg-type]
            return
        raise RuntimeError(f"tests may not open network connections (tried {address!r})")

    def socketpair(*args: object, **kwargs: object) -> tuple[socket.socket, socket.socket]:
        nonlocal pairing
        pairing = True
        try:
            return real_socketpair(*args, **kwargs)  # type: ignore[arg-type]
        finally:
            pairing = False

    monkeypatch.setattr(socket.socket, "connect", guarded)
    monkeypatch.setattr(socket, "socketpair", socketpair)


@pytest.fixture(autouse=True)
def _no_real_home(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No test may read or write the machine's real data home. A test that
    forgets to set `CALLBACK_HOME` gets an empty one of its own instead of
    whatever `~/.callback` holds -- a pass that depended on it would be a
    pass on someone's personal data. A test that sets its own still wins."""
    monkeypatch.setenv("CALLBACK_HOME", str(tmp_path_factory.mktemp("unset-home") / "cb"))
