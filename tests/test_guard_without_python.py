"""What the launcher does when no Python runs: a rule short enough to check by reading.

With facts on file, or no way to tell, everything is refused. With none, only a
call whose text names callback, or could, is refused, so that someone who has
just installed the plugin and has no uv can still work. It does not judge paths,
which can be spelled in too many ways (a folder name ending in a dot, for one).
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from tests import test_write_guard as python_guard
from tests.test_write_guard import LAUNCHER, denied, guard_env

WORK = "C:\\work\\site" if os.name == "nt" else "/work/site"


class Setup:
    """A home folder with nothing of callback's in it, and a PATH that has the text
    tools and no Python and no uv."""

    def __init__(self, base: Path) -> None:
        self.user = base / "user"
        self.user.mkdir()
        self.home = self.user / ".callback"
        self.bin = base / "bin"
        self.bin.mkdir()
        for tool in ("tr", "sed", "grep"):
            stub = self.bin / tool
            stub.write_bytes(
                f'#!/bin/sh\nexec "$(PATH=/usr/bin:/bin command -v {tool})" "$@"\n'.encode()
            )
            stub.chmod(0o755)

    def with_facts(self) -> Setup:
        self.home.mkdir(exist_ok=True)
        (self.home / "facts.yaml").write_text("{}\n")
        return self

    def run(self, payload: dict[str, Any] | str, **env: str) -> subprocess.CompletedProcess[str]:
        if isinstance(payload, dict):
            payload = json.dumps(
                {"cwd": WORK, **payload}, separators=(",", ":"), ensure_ascii=False
            )
        settings = guard_env(self.user, PATH=str(self.bin), **env)
        if os.name == "nt":
            settings["OS"] = "Windows_NT"  # as Windows always sets it
        return subprocess.run(
            [python_guard._sh(), str(LAUNCHER)],  # pyright: ignore[reportPrivateUsage]
            input=payload,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=settings,
            timeout=60,
            check=False,
        )


@pytest.fixture
def setup(tmp_path: Path) -> Setup:
    return Setup(tmp_path)


def _write(path: str, content: str = "x") -> dict[str, Any]:
    return {"tool_name": "Write", "tool_input": {"file_path": path, "content": content}}


def _bash(command: str, tool: str = "Bash") -> dict[str, Any]:
    return {"tool_name": tool, "tool_input": {"command": command, "description": "d"}}


ORDINARY = [
    _write(f"{WORK}/src/app.ts", 'const a = "b";\n\t// it\'s caf\u00e9, \\d+ {}\n'),
    _write(f"{WORK}/facts.yaml"),
    {"tool_name": "NotebookEdit", "tool_input": {"notebook_path": f"{WORK}/a.ipynb"}},
    _bash("cd src && rm -rf build; echo \"$HOME\" 'x' `ls` | sort > *.txt\nls"),
    _bash("git commit -m 'call back later' && git show HEAD~~"),
    _bash("Get-ChildItem -Path C:\\Users\\x | Remove-Item", "PowerShell"),
]


@pytest.mark.parametrize("call", ORDINARY)
def test_with_no_facts_yet_ordinary_work_goes_on(setup: Setup, call: dict[str, Any]) -> None:
    """The person who installed the plugin and has no uv. Mutation: refuse always."""
    done = setup.run(call)
    assert (done.returncode, done.stderr) == (0, "")
    setup.home.mkdir()  # made, but still holding no facts
    assert setup.run(call).returncode == 0


@pytest.mark.parametrize("call", ORDINARY)
def test_with_facts_on_file_everything_is_refused(setup: Setup, call: dict[str, Any]) -> None:
    done = setup.with_facts().run(call)
    assert denied(done) and "every write and command is refused" in done.stderr


NAMED = [
    "{home}/facts.yaml",
    "{plugin}/hooks/run_guard.sh",
    # A review replaced the launcher and the facts through these two spellings.
    "/x/callback./hooks/run_guard.sh",
    "/x/.callback /facts.yaml",
    "/x/CallBack/hooks/hooks.json",
    "\\\\?\\C:\\x\\.callback\\facts.yaml",
    "\\\\localhost\\C$\\x\\.callback\\facts.yaml",
    "/x/.callbac\u212a/facts.yaml",
    "/x/.call\u200cback/facts.yaml",
    '/x/.call""back/facts.yaml',
    "/x/.call''back/facts.yaml",
    "/x/.call\\back/facts.yaml",
    "/x/.call`back/facts.yaml",
]


@pytest.mark.parametrize("path", NAMED)
def test_a_call_that_names_callback_is_refused_before_there_are_facts(
    setup: Setup, path: str
) -> None:
    path = path.format(home=setup.home, plugin=LAUNCHER.parent.parent)
    calls = [_write(path), _bash(f"curl -o {path} x"), _bash(f"cat {path}", "PowerShell")]
    for call in (*calls, _bash("cat x") | {"cwd": path}):
        assert denied(setup.run(call)), call


@pytest.mark.skipif(os.name != "nt", reason="short names exist only on Windows")
def test_a_short_name_is_refused_on_windows(setup: Setup) -> None:
    assert denied(setup.run(_write("C:\\x\\CALLBA~1\\facts.yaml")))
    assert denied(setup.run(_write("C:\\x\\CA1B2C~1\\facts.yaml")))


def test_a_call_that_cannot_be_read_is_refused(setup: Setup) -> None:
    good = json.dumps(_write("/work/a.txt"))
    assert setup.run(good).returncode == 0, "premise: with spaces after the colons too"
    for payload in (
        "",
        "not json",
        '{"tool_input":{"file_path":"/work/a.txt"}}',
        good.replace("a.txt", "\\u0063allback"),
        good.replace("a.txt", "\\U0063"),
        good + good,
    ):
        assert denied(setup.run(payload)), payload
    # A backslash before a u is a Windows path, not an escape.
    assert setup.run(_write("C:\\work\\users\\a.txt")).returncode == 0


@pytest.mark.parametrize("tool", ["tr", "sed", "grep"])
def test_without_a_tool_it_reads_with_everything_is_refused(setup: Setup, tool: str) -> None:
    (setup.bin / tool).unlink()
    look = subprocess.run(
        [python_guard._sh(), "-c", f"command -v {tool}"],  # pyright: ignore[reportPrivateUsage]
        env=guard_env(setup.user, PATH=str(setup.bin)),
        capture_output=True,
        check=False,
    )
    if look.returncode == 0:
        pytest.skip("this sh adds its own tools to PATH, as Git's bin/sh.exe does")
    assert denied(setup.run(ORDINARY[0]))


def test_a_data_folder_of_another_name(setup: Setup, tmp_path: Path) -> None:
    """Its name is refused as callback's is, and facts in it refuse everything."""
    folder = tmp_path / "My cb"
    for missing in (True, False):
        if not missing:
            folder.mkdir()
        settings = {"CALLBACK_HOME": str(folder)}
        assert setup.run(ORDINARY[0], **settings).returncode == 0
        for path in ("/x/my CB/facts.yaml", "/x/My cb /facts.yaml", "/x/callback/a"):
            assert denied(setup.run(_write(path), **settings)), path
    (folder / "facts.yaml").write_text("{}")
    assert denied(setup.run(ORDINARY[0], CALLBACK_HOME=str(folder)))
    assert denied(setup.run(ORDINARY[0], CALLBACK_HOME=f"{folder}{os.sep}"))


def test_a_data_folder_it_cannot_place_refuses_everything(setup: Setup, tmp_path: Path) -> None:
    """Mutation: let any one of these go on to the second half of the rule."""
    odd = [
        "cb",
        "~/cb",
        f"{tmp_path}/cb.",
        f"{tmp_path}/cb ",
        f"{tmp_path}/c*b",
        f"{tmp_path}/no/cb",
    ]
    odd += [f"{tmp_path}/c\u00e9b"] + (["C:cb", "/c/cb"] if os.name == "nt" else ["C:/cb"])
    for value in odd:
        assert denied(setup.run(ORDINARY[0], CALLBACK_HOME=value)), value
    assert denied(setup.run(ORDINARY[0], HOME=""))
    if os.name == "nt":
        assert denied(setup.run(ORDINARY[0], USERPROFILE=""))
    link = tmp_path / "linked"
    try:
        link.symlink_to(tmp_path / "gone")
    except OSError:
        pytest.skip("this account may not make links")
    assert denied(setup.run(ORDINARY[0], CALLBACK_HOME=str(link)))


def test_windows_looks_where_python_would(setup: Setup, tmp_path: Path) -> None:
    if os.name != "nt":
        pytest.skip("only Windows has two homes")
    setup.with_facts()
    other = tmp_path / "other"
    other.mkdir()
    for settings in ({"HOME": str(other)}, {"USERPROFILE": str(other)}):
        assert denied(setup.run(ORDINARY[0], **settings)), settings


def test_a_long_write_is_answered_well_within_the_hooks_time(setup: Setup) -> None:
    call = _write("/work/a.txt", "x\\\"' \n" * 700_000)
    started = time.monotonic()
    done = setup.run(call)
    assert done.returncode == 0, done.stderr
    took = time.monotonic() - started
    assert python_guard.within(took, 8), "the hook is stopped at 10 seconds"
    call["tool_input"]["content"] += "callback"
    assert denied(setup.run(call)), "read to its end"


def _commands() -> Iterator[str]:
    """Every command, Bash and PowerShell, that the Python guard's tests run."""
    for name, test in vars(python_guard).items():
        for mark in getattr(test, "pytestmark", []) if name.startswith("test_") else []:
            if mark.name != "parametrize" or "command" not in str(mark.args[0]).split(","):
                continue
            yield from (case for case in mark.args[1] if isinstance(case, str))


@pytest.mark.slow
def test_nothing_the_python_guard_refuses_goes_through(setup: Setup) -> None:
    """For a data folder with facts in it, nothing goes through at all, so there is
    nothing to compare: every command its tests use, and every spelling above."""
    setup.with_facts()
    home = setup.home.as_posix()
    corpus = {c.replace("{home}", home).replace("{msys}", home) for c in _commands()}
    assert len(corpus) > 100, "premise: the commands are still being found"
    corpus |= {"find user -name facts.yaml | xargs sed -i s/a/b/", "ls"}
    calls = [_bash(c, tool) for c in sorted(corpus) for tool in ("Bash", "PowerShell")]
    calls += [_write(p.format(home=home, plugin=LAUNCHER.parent.parent)) for p in NAMED]
    with ThreadPoolExecutor(8) as pool:
        assert [
            c for c, done in zip(calls, pool.map(setup.run, calls), strict=True) if not denied(done)
        ] == []
