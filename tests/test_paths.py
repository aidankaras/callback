from __future__ import annotations

import os
import threading
from pathlib import Path

import pytest

from core.paths import (
    FILE_MODE,
    BusyError,
    OutsideHomeError,
    callback_home,
    delete_all,
    ensure_home,
    job_lock,
    locked,
    resolve_inside,
    write_private,
)
from tests._platform import expected_mode, mode_of


def test_home_honours_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CALLBACK_HOME", str(tmp_path / "cb"))
    assert callback_home() == tmp_path / "cb"


def test_ensure_home_creates_private_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CALLBACK_HOME", str(tmp_path / "cb"))
    home = ensure_home()
    mode = mode_of(home)
    assert mode == expected_mode(home, 0o700), f"expected 0700, got {mode:o}"


def test_ensure_home_creates_missing_parents_privately(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Intermediate parents that `ensure_home` has to create must also land at 0700.

    A pre-existing parent is a different case: it belongs to whoever put it there,
    so `ensure_home` must leave its mode exactly as it found it.
    """
    existing = tmp_path / "existing"
    existing.mkdir(mode=0o755)
    existing.chmod(0o755)  # mkdir's mode is subject to umask; set it explicitly.
    home = existing / "level1" / "level2" / "cb"
    monkeypatch.setenv("CALLBACK_HOME", str(home))

    ensure_home()

    for created in (existing / "level1", existing / "level1" / "level2", home):
        mode = mode_of(created)
        assert mode == expected_mode(created, 0o700), f"expected 0700 for {created}, got {mode:o}"
    existing_mode = mode_of(existing)
    assert existing_mode == expected_mode(existing, 0o755), (
        f"pre-existing parent must be untouched, got {existing_mode:o}"
    )


def test_resolve_inside_rejects_escape(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CALLBACK_HOME", str(tmp_path / "cb"))
    ensure_home()
    with pytest.raises(OutsideHomeError):
        resolve_inside("../escaped.yaml")


def test_resolve_inside_rejects_symlink_escape(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CALLBACK_HOME", str(tmp_path / "cb"))
    home = ensure_home()
    outside = tmp_path / "outside"
    outside.mkdir()
    (home / "sneaky").symlink_to(outside)
    with pytest.raises(OutsideHomeError):
        resolve_inside("sneaky/file.yaml")


def test_write_private_sets_file_mode(tmp_path: Path) -> None:
    target = tmp_path / "secret.txt"
    write_private(target, "hello")
    mode = mode_of(target)
    assert mode == expected_mode(target, FILE_MODE), f"expected {FILE_MODE:o}, got {mode:o}"


def test_write_private_preserves_existing_content_on_failed_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A write that fails must never truncate what was already on disk.

    The old implementation wrote directly to the target, so a failure partway
    through could lose every previously stored fact, not just the one being
    added. Simulating the failure on the temp file, rather than the target,
    is what proves the fix: the target is never opened for writing at all.
    """
    target = tmp_path / "facts.yaml"
    target.write_text("original", encoding="utf-8")
    target.chmod(FILE_MODE)

    real_fdopen = os.fdopen

    class _FailingHandle:
        def __init__(self, fd: int) -> None:
            self._handle = real_fdopen(fd, "wb")

        def __enter__(self) -> _FailingHandle:
            return self

        def __exit__(self, *_exc: object) -> None:
            self._handle.close()

        def write(self, _data: bytes) -> int:
            raise OSError("simulated disk failure")

    def _fdopen(fd: int, _mode: str) -> _FailingHandle:
        return _FailingHandle(fd)

    monkeypatch.setattr("core.paths.os.fdopen", _fdopen)

    with pytest.raises(OSError, match="simulated disk failure"):
        write_private(target, "replacement")

    assert target.read_text(encoding="utf-8") == "original"
    assert [p.name for p in tmp_path.iterdir()] == ["facts.yaml"], "temporary file left behind"
    assert list(tmp_path.iterdir()) == [target], "no leftover temp file should remain"


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="Windows has no FIFOs to leave behind")
def test_delete_all_unlinks_a_fifo_instead_of_skipping_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A FIFO (or a socket) is neither a plain file, a directory nor a
    symlink, so the old three-way dispatch in `_walk` left it on disk with
    no error and no mention in what was removed -- a silent skip on a
    command whose whole job is deleting personal data. Every non-directory
    entry must be unlinked, whatever kind it is."""
    monkeypatch.setenv("CALLBACK_HOME", str(tmp_path / "cb"))
    home = ensure_home()
    fifo = home / "leftover.fifo"
    os.mkfifo(fifo)  # type: ignore[attr-defined]  # POSIX only; skipped on Windows

    removed = list(delete_all())

    assert fifo in removed
    assert not fifo.exists()
    assert list(home.iterdir()) == []


def test_delete_all_yields_each_removal_as_it_happens_not_after_the_walk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`delete_all` must report what it already removed even when a later
    removal fails partway through -- the old implementation built the full
    removed-list before returning it, so a mid-walk exception left the
    caller with nothing to show for what had already vanished. Simulating
    the failure on the second unlink call proves removals already made are
    visible to the caller before the failure propagates.
    """
    monkeypatch.setenv("CALLBACK_HOME", str(tmp_path / "cb"))
    home = ensure_home()
    (home / "a.txt").write_text("a")
    (home / "b.txt").write_text("b")

    calls = {"count": 0}
    original_unlink = Path.unlink

    def _flaky_unlink(self: Path, missing_ok: bool = False) -> None:
        calls["count"] += 1
        if calls["count"] == 2:
            raise OSError("simulated failure")
        original_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", _flaky_unlink)

    already_removed: list[Path] = []
    with pytest.raises(OSError):
        for removed in delete_all():
            already_removed.append(removed)

    assert len(already_removed) == 1, "the first successful removal must already be visible"


def test_private_dir_is_0700_even_under_a_umask_that_strips_owner_bits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`mkdir(mode=0o700)` is masked by the umask, so under one that removes
    owner write the directory would be created 0500. Mutation: drop the
    explicit chmod -- this test fails."""
    from core.paths import private_dir

    monkeypatch.setenv("CALLBACK_HOME", str(tmp_path / "cb"))
    ensure_home()
    previous = os.umask(0o277)
    try:
        created = private_dir("outputs/job/draft")
    finally:
        os.umask(previous)
    for directory in (created, created.parent):
        assert mode_of(directory) == expected_mode(directory, 0o700), directory


def test_private_dir_creates_a_home_that_does_not_exist_yet(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first command on a new machine may be `build`, which calls
    `private_dir` without `ensure_home`. Mutation: drop the home check --
    this raises FileNotFoundError."""
    from core.paths import private_dir

    monkeypatch.setenv("CALLBACK_HOME", str(tmp_path / "new" / "cb"))
    created = private_dir("outputs/job/draft")
    assert created.is_dir()
    for directory in (tmp_path / "new", tmp_path / "new" / "cb"):
        assert mode_of(directory) == expected_mode(directory, 0o700), directory


def test_private_dir_refuses_to_leave_the_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from core.paths import OutsideHomeError, private_dir

    monkeypatch.setenv("CALLBACK_HOME", str(tmp_path / "cb"))
    ensure_home()
    with pytest.raises(OutsideHomeError):
        private_dir("../escape")
    assert not (tmp_path / "escape").exists()


def test_write_private_replaces_a_symlink_instead_of_writing_through_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from core.paths import write_private

    monkeypatch.setenv("CALLBACK_HOME", str(tmp_path / "cb"))
    home = ensure_home()
    victim = tmp_path / "outside.txt"
    victim.write_text("SECRET", encoding="utf-8")
    link = home / "report.md"
    link.symlink_to(victim)

    write_private(link, "# PASS")
    assert victim.read_text(encoding="utf-8") == "SECRET"
    assert not link.is_symlink() and link.read_text(encoding="utf-8") == "# PASS"
    assert mode_of(link) == expected_mode(link, 0o600)


def test_write_private_uses_an_unpredictable_temporary_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A temp name derived from the pid can be planted as a symlink in advance."""
    from core.paths import write_private

    monkeypatch.setenv("CALLBACK_HOME", str(tmp_path / "cb"))
    home = ensure_home()
    victim = tmp_path / "outside.txt"
    victim.write_text("SECRET", encoding="utf-8")
    (home / f".report.md.{os.getpid()}.tmp").symlink_to(victim)

    write_private(home / "report.md", "# PASS")
    assert victim.read_text(encoding="utf-8") == "SECRET"


def test_a_lock_is_one_at_a_time_and_free_to_take_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CALLBACK_HOME", str(tmp_path / "cb"))
    with locked("facts", "your facts"):
        assert not (tmp_path / "cb").exists(), "nothing to protect, so nothing is created"
    ensure_home()
    refused: list[str] = []

    def another() -> None:
        try:
            with locked("facts", "your facts", wait=0):
                pass
        except BusyError as exc:
            refused.append(str(exc))

    with locked("facts", "your facts"), locked("facts", "your facts"):
        thread = threading.Thread(target=another)
        thread.start()
        thread.join()
        with locked("other", "something else", wait=0):
            pass
    assert len(refused) == 1 and "still changing your facts" in refused[0]
    another()
    assert len(refused) == 1


def test_everything_can_be_deleted_after_a_lock_was_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CALLBACK_HOME", str(tmp_path / "cb"))
    home = ensure_home()
    with locked("facts", "your facts"):
        pass
    list(delete_all())
    assert list(home.iterdir()) == []
    with locked("facts", "your facts", wait=0):
        pass


def test_nothing_is_deleted_while_another_command_is_writing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mutation: remove without the locks -- the key is gone and the facts are not."""
    monkeypatch.setenv("CALLBACK_HOME", str(tmp_path / "cb"))
    monkeypatch.setattr("core.paths._LOCK_WAIT", 0)
    home = ensure_home()
    (home / ".key").write_text("k")
    refused: list[BusyError] = []

    def delete() -> None:
        try:
            list(delete_all())
        except BusyError as exc:
            refused.append(exc)

    for lock in (locked("facts", "your facts"), job_lock("acme")):
        with lock:
            before = sorted(p for p in home.rglob("*") if p.suffix != ".lock")
            thread = threading.Thread(target=delete)
            thread.start()
            thread.join()
            assert sorted(p for p in home.rglob("*") if p.suffix != ".lock") == before
    assert len(refused) == 2 and "changed nothing" in str(refused[0])
    delete()
    assert list(home.iterdir()) == []
