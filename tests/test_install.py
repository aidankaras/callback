"""What a person gets who installs the plugin and has nothing else set up.

`scripts/try_install.py` does the install for real. These tests hold the parts it
depends on, and the cases a real run cannot arrange on every machine: no `uv`,
and no Python.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

from core import __version__
from core.discovery.fetch import USER_AGENT

ROOT = Path(__file__).resolve().parent.parent
WINGET = "winget install --id=astral-sh.uv -e"
CURL = "curl -LsSf https://astral.sh/uv/install.sh | sh"


def _json(name: str) -> dict[str, Any]:
    return cast("dict[str, Any]", json.loads((ROOT / name).read_text(encoding="utf-8")))


def test_the_marketplace_offers_this_repository_as_the_plugin() -> None:
    plugin = _json(".claude-plugin/plugin.json")
    (entry,) = _json(".claude-plugin/marketplace.json")["plugins"]
    assert entry["name"] == plugin["name"] == "callback"
    assert entry["source"] == "./"
    # plugin.json's version is the one Claude Code reads; a second one can only disagree.
    assert "version" not in entry


def test_every_file_gives_the_same_version() -> None:
    """Claude Code updates the plugin only when plugin.json's version changes, and `callback
    --version` prints the package's. Mutation: change the version in any one of the files."""
    package = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    locked = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))["package"]
    citation = yaml.safe_load((ROOT / "CITATION.cff").read_text(encoding="utf-8"))
    notes = (ROOT / "RELEASE_NOTES.md").read_text(encoding="utf-8")
    newest = re.search(r"^## (\S+) \((.+)\)$", notes, re.MULTILINE)
    assert newest
    versions = {
        "plugin.json": _json(".claude-plugin/plugin.json")["version"],
        "pyproject.toml": package["version"],
        "uv.lock": next(p["version"] for p in locked if p["name"] == "callback"),
        "core": __version__,
        "what job boards are told": USER_AGENT.split()[0].removeprefix("callback/"),
        "CITATION.cff": citation["version"],
        "RELEASE_NOTES.md": newest[1],
    }
    assert set(versions.values()) == {__version__}, versions
    # An untagged version has no release date yet, and a tagged one has the same in both.
    dated = str(citation.get("date-released", "not yet tagged"))
    assert dated == newest[2]


def test_the_server_starts_from_the_lockfile_without_the_development_tools() -> None:
    server = _json(".mcp.json")["mcpServers"]["callback"]
    assert server["command"] == "uv"
    options = server["args"][: server["args"].index("callback-mcp")]
    assert options == ["run", "--locked", "--no-dev", "--project", "${CLAUDE_PLUGIN_ROOT}"]


def test_a_guard_that_crashes_or_times_out_blocks_the_write() -> None:
    hooks = _json("hooks/hooks.json")["hooks"]
    assert hooks["PreToolUse"][0]["hooks"][0]["onFailure"] == "block"
    (start,) = hooks["SessionStart"][0]["hooks"]
    assert start["command"] == 'sh "${CLAUDE_PLUGIN_ROOT}/hooks/run_guard.sh" setup'


class Machine:
    """A copy of the plugin's hooks, and a PATH holding only what a test puts there."""

    def __init__(self, base: Path) -> None:
        self.plugin = base / "plugin"
        shutil.copytree(ROOT / "hooks", self.plugin / "hooks")
        self.home = base / "home"
        self.bin = base / "bin"
        self.log = base / "uv-calls.txt"
        self.python = ""
        self.home.mkdir()
        self.bin.mkdir()

    def add_uv(self, python: str = "") -> None:
        """A `uv` that writes down how it was called and knows of `python`."""
        stub = self.bin / "uv"
        stub.write_bytes(
            b'#!/bin/sh\necho "$@" >> "$UV_LOG"\n'
            b'if [ "$1 $2" = "python find" ]; then printf "%s\\n" "$UV_FINDS"; fi\n'
        )
        stub.chmod(0o755)
        self.python = python

    def run(self, *args: str, payload: str = "", system: str = "") -> tuple[int, str, str]:
        sh = shutil.which("sh")
        assert sh, "no sh on PATH: these tests cannot run, and must not pass silently"
        env = {
            "PATH": str(self.bin),
            "HOME": str(self.home),
            "USERPROFILE": str(self.home),
            "CALLBACK_HOME": str(self.home / ".callback"),
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
            "OS": system,
            "UV_LOG": self.log.as_posix(),
            "UV_FINDS": self.python,
        }
        done = subprocess.run(
            [sh, str(self.plugin / "hooks" / "run_guard.sh"), *args],
            input=payload,
            capture_output=True,
            text=True,
            env=env,
            timeout=60,
            check=False,
        )
        return done.returncode, done.stdout, done.stderr

    def write(self, name: str) -> tuple[int, str, str]:
        path = self.home / ".callback" / name
        call = {"tool_name": "Write", "tool_input": {"file_path": str(path), "content": "x"}}
        return self.run(payload=json.dumps(call))


@pytest.fixture
def machine(tmp_path: Path) -> Machine:
    return Machine(tmp_path)


@pytest.mark.parametrize(
    ("system", "wanted", "other"), [("Windows_NT", WINGET, CURL), ("", CURL, WINGET)]
)
def test_without_uv_the_session_says_how_to_install_it(
    machine: Machine, system: str, wanted: str, other: str
) -> None:
    code, out, _ = machine.run("setup", system=system)
    assert code == 0
    said = json.loads(out)
    message = said["systemMessage"]
    assert message.count(wanted) == 1 and other not in message
    assert "do not need to install Python" in message
    # A failed server start is remembered for 15 minutes, a new session included.
    assert "Reconnect" in message
    told = said["hookSpecificOutput"]
    assert told["hookEventName"] == "SessionStart" and message in told["additionalContext"]


def test_uv_that_was_installed_after_claude_code_was_opened_is_recognised(
    machine: Machine,
) -> None:
    installed = machine.home / ".local" / "bin" / "uv"
    installed.parent.mkdir(parents=True)
    installed.write_bytes(b"#!/bin/sh\n")
    installed.chmod(0o755)
    message = json.loads(machine.run("setup")[1])["systemMessage"]
    assert "uv is installed" in message and "open a new terminal" in message
    assert CURL not in message


def test_the_first_start_says_it_is_downloading_and_later_ones_say_nothing(
    machine: Machine,
) -> None:
    machine.add_uv()
    code, out, _ = machine.run("setup")
    assert code == 0 and "first time" in json.loads(out)["systemMessage"]
    server = machine.plugin / ".venv" / "bin" / "callback-mcp"
    server.parent.mkdir(parents=True)
    server.touch()
    assert machine.run("setup") == (0, "", "")


@pytest.mark.parametrize("name", ["facts.yaml", "inbox/acme.md"])
def test_without_uv_or_python_a_write_is_refused_with_the_same_message(
    machine: Machine, name: str
) -> None:
    code, _, err = machine.write(name)
    assert code == 2, err
    assert "blocked by callback write guard" in err
    assert err.count(CURL) == 1


def test_a_python_only_uv_knows_of_runs_the_guard(machine: Machine) -> None:
    """Someone with uv has a Python that is on no PATH. Mutation: drop the uv
    lookup -- every write in every session is refused."""
    machine.add_uv(sys.executable)
    code, _, err = machine.write("facts.yaml")
    assert code == 2 and "callback facts add" in err, err  # the guard's own reason
    code, _, err = machine.write("inbox/acme.md")
    assert code == 0, err


def test_while_uv_has_no_python_yet_a_write_is_refused_without_a_download(
    machine: Machine,
) -> None:
    """A download can outlast the hook's timeout, so the guard never starts one."""
    machine.add_uv()
    code, _, err = machine.write("facts.yaml")
    assert code == 2 and "uv is getting one" in err, err
    assert CURL not in err
    (asked,) = machine.log.read_text(encoding="utf-8").splitlines()
    assert "--no-python-downloads" in asked
    # Without it uv offers the `.venv` of whatever folder the session works in.
    assert "--system" in asked


def test_the_install_page_quotes_the_messages_and_commands_a_person_sees() -> None:
    page = " ".join((ROOT / "docs/install.md").read_text(encoding="utf-8").split())
    launcher = (ROOT / "hooks/run_guard.sh").read_text(encoding="utf-8")
    for text in (
        WINGET,
        CURL,
        "it needs uv, a free tool that runs it, and uv is not installed",
        "Claude Code was opened before it was",
        "callback is setting itself up for the first time",
        "uv is getting one for callback",
        "uv python install 3.12",
    ):
        assert text in launcher, text
        assert text in page, text


def test_the_readme_and_the_install_page_name_what_claude_code_asks_on_the_way() -> None:
    """The words as Claude Code 2.1.358 shows them, read off its screens."""
    for name in ("README.md", "docs/install.md"):
        page = " ".join((ROOT / name).read_text(encoding="utf-8").split())
        for text in (
            "Trust this folder?",
            "No, exit",
            "down arrow",
            "Add marketplace?",
            "Install for you (user scope)",
        ):
            assert text in page, (name, text)
