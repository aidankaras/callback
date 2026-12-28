"""The guard runs as its own process, exactly as Claude Code invokes a hook."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Mapping
from pathlib import Path

import pytest

GUARD = Path(__file__).resolve().parents[1] / "hooks" / "write_guard.py"


def shell_path(path: Path) -> str:
    """`path` as a command in Claude Code's shell would spell it.

    POSIX: the path itself. Windows: Claude Code runs Bash commands in Git
    Bash, where a backslash escapes and a path is written with forward slashes.
    """
    return path.as_posix() if os.name == "nt" else str(path)


def guard_env(user_home: Path | str, **extra: str) -> dict[str, str]:
    """The stripped environment the guard runs under, with `user_home` as `~`.

    On POSIX this is exactly `PATH` and `HOME`. Windows Python reads the user's
    home from `USERPROFILE`, not `HOME`, and cannot start some modules without
    `SYSTEMROOT`, so both are carried there too; nothing is added on POSIX.
    """
    env = {"PATH": "/usr/bin:/bin", "HOME": str(user_home)}
    if os.name == "nt":
        env["USERPROFILE"] = str(user_home)
        env["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", r"C:\Windows")
    return env | extra


def run_guard(
    payload: Mapping[str, object] | str, home: Path, cwd: Path | None = None
) -> subprocess.CompletedProcess[str]:
    if isinstance(payload, dict) and cwd is not None:
        payload = {**payload, "cwd": str(cwd)}
    return subprocess.run(
        [sys.executable, str(GUARD)],
        input=payload if isinstance(payload, str) else json.dumps(payload),
        capture_output=True,
        text=True,
        env=guard_env(home.parent, CALLBACK_HOME=str(home)),
        check=False,
    )


# A program that starts and counts, as the guard and the page do, and what it takes on the
# computer the limits below were set on.
_REFERENCE = "sum(i * i % 7 for i in range(1_000_000))"
_REFERENCE_SECONDS = 0.14


def slowness() -> float:
    """How many times slower this computer is right now than that one, from 1 to 8."""
    took: list[float] = []
    for _ in range(3):
        started = time.monotonic()
        subprocess.run([sys.executable, "-c", _REFERENCE], check=True)
        took.append(time.monotonic() - started)
    return min(8.0, max(1.0, min(took) / _REFERENCE_SECONDS))


def within(took: float, limit: float) -> bool:
    """Whether `took` seconds is within `limit`, which stretches only as far as this computer
    is slow. So a program that got slower still fails on an ordinary one."""
    return took < limit or took < limit * slowness()


def denied(result: subprocess.CompletedProcess[str]) -> bool:
    """Exit 2 *and* the guard's own message. Python also exits 2 when the
    script does not exist, so exit status alone would count a missing or
    crashing guard as a denial."""
    return result.returncode == 2 and "blocked by callback write guard" in result.stderr


def _write(path: str) -> dict[str, object]:
    return {"tool_name": "Write", "tool_input": {"file_path": path, "content": "x"}}


def _bash(command: str) -> dict[str, object]:
    return {"tool_name": "Bash", "tool_input": {"command": command}}


@pytest.fixture
def home(tmp_path: Path) -> Path:
    home = tmp_path / "cb"
    (home / "outputs" / "job" / "draft").mkdir(parents=True)
    (home / "outputs" / "job" / "final").mkdir(parents=True)
    (home / "inbox").mkdir()
    (home / "facts.yaml").write_text("{}\n")
    return home


def test_ordinary_writes_are_allowed(home: Path, tmp_path: Path) -> None:
    for path in (
        home / "outputs" / "job" / "draft" / "resume.yaml",
        home / "inbox" / "acme.md",
        tmp_path / "project" / "notes.md",
    ):
        assert run_guard(_write(str(path)), home).returncode == 0, path


@pytest.mark.parametrize("tool", ["Write", "Edit", "MultiEdit"])
def test_the_fact_store_is_not_writable_by_a_tool(home: Path, tool: str) -> None:
    payload = {"tool_name": tool, "tool_input": {"file_path": str(home / "facts.yaml")}}
    result = run_guard(payload, home)
    assert denied(result)
    assert "callback facts" in result.stderr


def test_traversal_and_symlinks_resolve_before_comparison(home: Path, tmp_path: Path) -> None:
    assert denied(run_guard(_write(str(home / "inbox" / ".." / "facts.yaml")), home))
    link = tmp_path / "innocent.yaml"
    link.symlink_to(home / "facts.yaml")
    assert denied(run_guard(_write(str(link)), home))
    final_link = home / "outputs" / "job" / "draft" / "sealed"
    final_link.symlink_to(home / "outputs" / "job" / "final")
    assert denied(run_guard(_write(str(final_link / "resume.pdf")), home))


def test_a_finalised_document_is_not_writable(home: Path) -> None:
    for sub in ("final", "packet"):
        path = home / "outputs" / "job" / sub / "resume.pdf"
        assert denied(run_guard(_write(str(path)), home)), sub


@pytest.mark.parametrize(
    "command",
    [
        "sed -i s/Engineer/Director/ {home}/facts.yaml",
        "echo '- id: x' >> {home}/facts.yaml",
        "cp /tmp/x.pdf {home}/outputs/job/final/resume.pdf",
        "python3 -c \"open('{home}/facts.yaml','w')\"",
        "cd {home} && sed -i s/a/b/ facts.yaml",
        "cd {home}/outputs/job && cp x.pdf final/resume.pdf",
        "sed -i s/a/b/ $CALLBACK_HOME/facts.yaml",
        "sed -i s/a/b/ ${{CALLBACK_HOME}}/facts.yaml",
        "uv run --project /repo callback facts confirm",
        # A boolean uv flag must not swallow the word that names the command,
        # and `uv run --directory` changes directory exactly as `cd` does.
        "uv run --locked callback facts confirm",
        "uv run --locked --project /repo callback facts confirm",
        "uv run --no-project python -m core.cli facts confirm",
        "uv run --directory {home}/inbox rm ../facts.yaml",
        "uv run --frozen --directory {home}/outputs/job cp /tmp/x.pdf final/resume.pdf",
        # A "#" must not hide the rest of the command from the guard.
        "# tidy up\nrm {home}/facts.yaml",
        "echo hi # note\nrm {home}/facts.yaml",
        "# a comment\ncallback facts confirm",
        "callback facts retire old-role",
        "uv run --locked callback facts retire old-role",
        "uv run --no-project python -m core.cli facts retire old-role",
    ],
)
def test_bash_forms_that_touch_a_protected_path_are_denied(home: Path, command: str) -> None:
    assert denied(run_guard(_bash(command.format(home=shell_path(home))), home)), command


def test_a_relative_path_is_resolved_against_the_session_cwd(home: Path) -> None:
    assert denied(run_guard(_bash("sed -i s/a/b/ facts.yaml"), home, cwd=home))


@pytest.mark.parametrize(
    "command",
    [
        "uv run --project /repo callback facts add facts.yaml",
        "uv run --project /repo callback facts list",
        "uv run --project /repo callback build {home}/outputs/job/draft/resume.yaml --job job",
        "uv run pytest -q",
    ],
)
def test_ordinary_commands_are_allowed(home: Path, tmp_path: Path, command: str) -> None:
    """A draft named facts.yaml outside the home is the candidate's own file."""
    result = run_guard(_bash(command.format(home=shell_path(home))), home, cwd=tmp_path)
    assert result.returncode == 0, (command, result.stderr)


def test_the_guard_protects_itself() -> None:
    home = Path("/nonexistent-callback-home")
    assert denied(run_guard(_write(str(GUARD)), home))
    assert denied(run_guard(_write(str(GUARD.parent / "hooks.json")), home))


@pytest.mark.parametrize("payload", ["not json", "[]", '{"tool_input": {}}'])
def test_an_unreadable_payload_is_denied(home: Path, payload: str) -> None:
    assert denied(run_guard(payload, home))


def test_reading_the_store_through_the_shell_is_refused_with_the_alternative(home: Path) -> None:
    """Reads and writes cannot be told apart reliably in a shell command."""
    result = run_guard(
        _bash(f"cat {shell_path(home)}/facts.yaml | tee {shell_path(home)}/facts.yaml"), home
    )
    assert denied(result)
    assert "callback facts list" in result.stderr


def test_the_application_record_is_not_writable_by_a_tool(home: Path) -> None:
    """The daily and re-apply limits read it; editing it would lift them."""
    assert denied(run_guard(_write(str(home / "applications.yaml")), home))
    assert denied(run_guard(_bash(f"echo '[]' > {shell_path(home)}/applications.yaml"), home))


@pytest.mark.parametrize(
    "command",
    [
        "rm ~/.callback/facts.yaml",
        "echo x > ~/.callback/facts.yaml",
        "cp a.pdf ~/.callback/outputs/job/final/resume.pdf",
        "rm $HOME/.callback/facts.yaml",
        'rm "${HOME}/.callback/facts.yaml"',
        "rm -rf ~/.callback/outputs/job",
        "mv ~/.callback/outputs/job ~/.callback/outputs/moved",
        "rm -rf ~/.callback",
        "cd ~/.callback/outputs/job && rm -rf final",
        # Each of these names only inbox/, which holds nothing protected; only
        # tracking the directory change reveals that ../facts.yaml is the store.
        "git status\ncd ~/.callback/inbox\nrm ../facts.yaml",
        "pushd ~/.callback/inbox && rm ../facts.yaml",
        "git -C ~/.callback/inbox checkout -- ../facts.yaml",
        "tar --directory=$HOME/.callback/inbox -xf backup.tar ../facts.yaml",
        # A look-only command, or a cd, still writes through a redirect.
        "ls > ~/.callback/facts.yaml",
        "stat x >>~/.callback/.key",
        "du 2>~/.callback/ledger.log",
        "rm ~/.callback/ledger.head",
        "cd /tmp > ~/.callback/facts.yaml",
    ],
)
def test_the_default_home_and_its_ordinary_spellings_are_guarded(
    tmp_path: Path, command: str
) -> None:
    """With CALLBACK_HOME unset the home is ~/.callback, and `~`, `$HOME`,
    later-line cds, pushd and -C are how an assistant would ordinarily name
    it. Deleting a directory that holds a protected file is a write to it."""
    home = tmp_path / ".callback"
    (home / "outputs" / "job" / "final").mkdir(parents=True)
    (home / "inbox").mkdir()
    (home / "facts.yaml").write_text("{}\n")
    result = subprocess.run(
        [sys.executable, str(GUARD)],
        input=json.dumps(_bash(command) | {"cwd": str(tmp_path / "repo")}),
        capture_output=True,
        text=True,
        env=guard_env(tmp_path),
        check=False,
    )
    assert denied(result), command


@pytest.mark.parametrize(
    "command",
    [
        'git commit -m "docs: explain callback facts confirm"',
        'grep -rn "callback facts confirm" docs/',
        'git commit -m "validate facts.yaml schema"',
        'git commit -m "explain why {home}/facts.yaml is guarded"',
        "ls {home}/outputs/job/final",
    ],
)
def test_mentioning_a_protected_name_is_not_writing_it(home: Path, command: str) -> None:
    result = run_guard(_bash(command.format(home=shell_path(home))), home, cwd=home)
    assert result.returncode == 0, (command, result.stderr)


@pytest.mark.parametrize(
    "command",
    [
        "rm {home}/facts.*",
        "rm -rf {home}/outputs/*/final",
        "cp /tmp/x.pdf {home}/*.yaml",
        # The glob inside a quoted argument is a path too.
        "python3 -c \"import glob; [open(p,'w') for p in glob.glob('{home}/facts.*')]\"",
    ],
)
def test_a_wildcard_inside_the_data_home_is_refused(home: Path, command: str) -> None:
    """A glob cannot be resolved to one file here, and expanding it would see
    only what exists at this moment. Mutation: leave `*` out of the candidate
    pattern -- `facts.*` is read as `facts.` and slips past."""
    assert denied(run_guard(_bash(command.format(home=shell_path(home))), home)), command


def test_a_wildcard_outside_the_data_home_is_allowed(home: Path, tmp_path: Path) -> None:
    result = run_guard(_bash(f"rm {shell_path(tmp_path)}/scratch/*.pdf"), home)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "command",
    [
        'script -qec "uv run callback facts confirm probe" /dev/null',
        "timeout 30 script -qc 'callback facts confirm' /dev/null",
        'bash -c "callback facts confirm"',
        "python3 -c \"import pty; pty.spawn(['callback', 'facts', 'confirm'])\"",
        'tmux send-keys "callback facts confirm" Enter',
        'unbuffer sh -c "uv run --project /repo callback facts confirm"',
        '/bin/bash -c "callback facts confirm"',
        '/usr/bin/env script -qc "callback facts confirm" /dev/null',
        './script -qc "callback facts confirm" /dev/null',
        'watch "callback facts confirm"',
        'flock /tmp/l bash -c "callback facts confirm"',
        'find . -exec bash -c "callback facts confirm" \\;',
        "awk 'BEGIN{system(\"callback facts confirm\")}'",
        'uv run --locked bash -c "callback facts confirm"',
        "C='callback facts confirm'; script -qc \"$C\" /dev/null",
        "C='callback facts confirm' script -qc '$C' /dev/null",
        "GIT_EDITOR='script -qc \"callback facts confirm\" /dev/null' git commit",
        "git -c core.editor='script -qc \"callback facts confirm\" /dev/null' commit",
        "git -c alias.x='!callback facts confirm' x",
        "script -qc 'callback facts retire old-role' /dev/null",
        'bash -c "yes | callback facts retire old-role"',
        # However much space separates the words, the shell runs the same command.
        "script -qc 'callback facts        confirm probe' /dev/null",
        "script -qc 'callback facts        retire old-role' /dev/null",
        "script -qc 'callback notes \t\t  \t    activate n1' /dev/null",
    ],
)
def test_confirm_run_through_a_pseudo_terminal_wrapper_is_denied(home: Path, command: str) -> None:
    """`script` gives a child a terminal, so `/dev/tty` opens and confirm succeeds without the user.

    Each command hides `facts confirm` inside one quoted word, where the
    command-position check cannot see it.
    """
    result = run_guard(_bash(command), home, cwd=home)
    assert denied(result), (command, result.stderr)
    assert "not run through another command" in result.stderr


@pytest.mark.parametrize(
    "command",
    [
        'rg -n "facts confirm" docs/',
        'git log --grep "facts confirm"',
        'git commit -m "docs: explain facts confirm"',
    ],
)
def test_a_search_or_commit_may_mention_confirm(home: Path, command: str) -> None:
    result = run_guard(_bash(command), home, cwd=home)
    assert result.returncode == 0, (command, result.stderr)


def test_a_mention_passed_through_a_runner_is_refused_by_design(home: Path) -> None:
    """The guard does not model what a runner runs, so it refuses the mention too."""
    result = run_guard(_bash('timeout 10 grep -rn "facts confirm" docs/'), home, cwd=home)
    assert denied(result)


@pytest.mark.parametrize(
    "command",
    [
        "callback notes activate n1",
        "uv run --locked callback notes activate n1",
        "uv run --no-project python -m core.cli notes activate n1",
        'script -qec "callback notes activate n1" /dev/null',
        '/bin/bash -c "callback notes activate n1"',
        'watch -n 1 "callback notes activate n1"',
        "C='callback notes activate n1'; script -qc \"$C\" /dev/null",
        "git -c alias.x='!callback notes activate n1' x",
    ],
)
def test_only_the_candidate_activates_a_note(home: Path, command: str) -> None:
    """Refused wherever `facts confirm` is. Mutation: drop `notes activate`
    from `_CANDIDATE_TEXT` -- every case but the command-position ones fails."""
    result = run_guard(_bash(command), home, cwd=home)
    assert denied(result), (command, result.stderr)
    assert "notes activate" in result.stderr


@pytest.mark.parametrize(
    "command",
    [
        "sed -i s/proposed/active/ {home}/notes.yaml",
        "cd {home} && python3 -c \"open('notes.yaml','a').write('x')\"",
    ],
)
def test_the_notebook_is_not_edited_by_a_tool(home: Path, command: str) -> None:
    (home / "notes.yaml").write_text("notes: []\n")
    assert denied(run_guard(_bash(command.format(home=shell_path(home))), home, cwd=home)), command


def test_a_write_to_the_notebook_is_denied(home: Path) -> None:
    (home / "notes.yaml").write_text("notes: []\n")
    result = run_guard(_write(str(home / "notes.yaml")), home)
    assert denied(result)
    assert "only the candidate activates" in result.stderr


@pytest.mark.parametrize(
    "command",
    [
        "uv run callback notes retire n1",
        "uv run callback notes list --all",
        'grep -rn "notes activate" docs/',
        'git commit -m "docs: explain notes activate"',
    ],
)
def test_retiring_listing_and_mentioning_notes_is_allowed(home: Path, command: str) -> None:
    result = run_guard(_bash(command), home, cwd=home)
    assert result.returncode == 0, (command, result.stderr)


@pytest.mark.parametrize(
    "command",
    [
        "uv run python -c \"from core.notes import activate; activate('n1', open_tty=T)\"",
        "uv run python -c 'import core.notes as m; m._save(m.load())'",
        'uv run python -c "from core.factscmd import confirm"',
        'uv run python -c "from core.profile import store; store.save_facts({})"',
        'uv run python -c "from core import cli, notes"',
    ],
)
def test_code_that_decides_for_the_candidate_is_not_run_by_a_tool(home: Path, command: str) -> None:
    """`activate` accepts any terminal it is handed, and the stores save whatever
    they are given: importing them is running `notes activate` or `facts confirm`
    without the words. Mutation: drop `_CANDIDATE_CODE`'s check -- all fail."""
    result = run_guard(_bash(command), home, cwd=home)
    assert denied(result), (command, result.stderr)


@pytest.mark.parametrize(
    "command",
    [".venv/bin/callback notes activate n1", "/usr/local/bin/callback facts confirm f1"],
)
def test_a_candidate_only_command_is_refused_by_any_path(home: Path, command: str) -> None:
    assert denied(run_guard(_bash(command), home, cwd=home)), command


@pytest.mark.parametrize(
    "command",
    [
        "uv run pytest -q tests/test_notes.py",
        "uv run ruff check core/notes.py",
        'grep -rn "from core.notes import" core',
        'uv run python -c "from core.insights import render"',
    ],
)
def test_naming_the_files_or_other_modules_is_allowed(home: Path, command: str) -> None:
    result = run_guard(_bash(command), home, cwd=home)
    assert result.returncode == 0, (command, result.stderr)


@pytest.mark.parametrize(
    "command",
    [
        "ls `rm {home}/facts.yaml`",
        "echo `rm {home}/facts.yaml`",
        "echo hi > {home}/facts.yaml",
    ],
)
def test_a_look_only_command_that_runs_or_writes_something_is_refused(
    home: Path, command: str
) -> None:
    """A backtick in an argument runs a command, and a redirect writes.
    Mutation: drop the backtick check -- the first two are allowed."""
    assert denied(run_guard(_bash(command.format(home=shell_path(home))), home, cwd=home)), command


@pytest.mark.parametrize(
    "command",
    [
        "ls ~/.callback 2>&1 | head",
        "ls {home} 2>/dev/null",
        "stat {home}/facts.yaml 2>&1",
    ],
)
def test_looking_with_a_harmless_redirect_is_allowed(home: Path, command: str) -> None:
    """`2>&1` duplicates a descriptor and a redirect into /dev/null writes
    nothing, so neither ends the look-only exemption. Mutation: count a
    redirect into /dev/null as a write -- the /dev/null case is refused."""
    env_home = home.parent
    command = command.format(home=shell_path(home)).replace("~/.callback", str(home))
    result = run_guard(_bash(command), home, cwd=env_home)
    assert result.returncode == 0, (command, result.stderr)


@pytest.mark.parametrize(
    "command",
    [
        "ls x > {home}/facts.yaml",
        "ls x >> {home}/facts.yaml",
        "echo x &> {home}/facts.yaml",
        "echo x >& {home}/facts.yaml",
        "rm {home}/facts.yaml 2>&1",
    ],
)
def test_a_redirect_into_a_protected_file_is_still_refused(home: Path, command: str) -> None:
    assert denied(run_guard(_bash(command.format(home=shell_path(home))), home, cwd=home)), command


def test_changing_into_the_data_home_with_a_descriptor_duplication_is_allowed(
    home: Path,
) -> None:
    """`cd` is exempt unless the segment redirects into a file, and `2>&1`
    duplicates a descriptor rather than naming one. Mutation: count `>&` plus
    a digit as a file -- this is refused."""
    result = run_guard(_bash(f"cd {shell_path(home)} 2>&1"), home, cwd=home.parent)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "command",
    [
        'echo "$(rm {home}/facts.yaml)"',
        "printf '%s' \"$(rm {home}/facts.yaml)\"",
        "printf -v v '%s' \"$(rm {home}/facts.yaml)\"",
        'echo x <<< "$(rm {home}/facts.yaml)"',
        'echo "$(mv {home}/facts.yaml /tmp/zz)"',
        'echo "$(rm -r {home}/outputs/job/final)"',
        'echo "$(: > {home}/notes.yaml)"',
        'cat <<EOF\necho "$(rm {home}/facts.yaml)"\nEOF',
        "ls;>{home}/facts.yaml",
        "echo x;>{home}/facts.yaml",
        "echo x ;> {home}/facts.yaml",
        "echo x;>>{home}/facts.yaml",
        "printf x;>{home}/notes.yaml",
        "echo >(tee {home}/facts.yaml)",
        "echo x > >(tee {home}/facts.yaml)",
        "ls >(rm {home}/facts.yaml)",
        "echo <(rm {home}/facts.yaml)",
        "ls <(rm {home}/facts.yaml)",
        'ls "$(rm {home}/facts.yaml)"',
        'stat "$(rm {home}/facts.yaml)"',
        "echo {home}/facts.yaml | xargs rm",
        "printf '%s\\0' {home}/facts.yaml | xargs -0 truncate -s0",
        "printf -v p '%s/facts.yaml' {home}; : > \"$p\"",
        'A="$(rm {home}/facts.yaml)"',
        "echo {home} | xargs rm -rf",
    ],
)
def test_a_command_that_looks_but_carries_a_write_is_refused(home: Path, command: str) -> None:
    """Every one of these deletes, moves or truncates a protected file when run.
    A command that only looks is exempt only when nothing in it can run
    another command or write: no substitution (`$(`, backtick, `<(`, `>(`), no
    redirect into a file, and no argument handed down a pipe. Assignments are
    checked for paths like any other word."""
    (home / "notes.yaml").write_text("notes: []\n")
    result = run_guard(_bash(command.format(home=shell_path(home))), home, cwd=home.parent)
    assert denied(result), (command, result.stderr)


@pytest.mark.parametrize(
    "command",
    [
        'cd "$(rm {home}/facts.yaml)" 2>/dev/null',
        'cd "$(rm {home}/facts.yaml)" 2>&1',
        'cd "$(rm {home}/facts.yaml)"',
        'pushd "$(rm {home}/facts.yaml)" >/dev/null',
        "cd `rm {home}/facts.yaml`",
    ],
)
def test_changing_directory_through_a_substitution_is_refused(home: Path, command: str) -> None:
    """`cd` is exempt only when it can neither run nor write, like `ls`."""
    assert denied(run_guard(_bash(command.format(home=shell_path(home))), home, cwd=home.parent)), (
        command
    )


@pytest.mark.parametrize(
    "command",
    [
        'git commit -m "$(rm {home}/facts.yaml)"',
        'git commit --message "$(rm {home}/facts.yaml)"',
        'git commit -m "`rm {home}/facts.yaml`"',
        'git tag -m "$(cp /dev/null {home}/facts.yaml)" v1',
    ],
)
def test_a_commit_message_runs_what_it_substitutes(home: Path, command: str) -> None:
    """A message is exempt as text, not as a place to run a command: the shell
    runs `$(...)` before git sees the message. The plain-text message naming
    the same path is allowed (test_mentioning_a_protected_name_is_not_writing_it)."""
    assert denied(run_guard(_bash(command.format(home=shell_path(home))), home, cwd=home.parent)), (
        command
    )


def test_a_long_chain_of_directory_changes_is_refused_within_the_hook_timeout(
    home: Path,
) -> None:
    """Each `cd` doubles the directories a later path could be relative to, so
    twenty took longer than the hook's 10 s timeout, and a hook that times out
    does not block. A chain too long to check is refused, quickly."""
    chain = " && ".join(["cd a"] * 20) + f" && rm {shell_path(home)}/facts.yaml"
    start = time.monotonic()
    result = run_guard(_bash(chain), home, cwd=home.parent)
    assert denied(result), result.stderr
    assert within(time.monotonic() - start, 5)


def test_a_time_limit_stretches_only_for_a_slow_computer(monkeypatch: pytest.MonkeyPatch) -> None:
    """Mutation: multiply every limit by eight."""
    monkeypatch.setattr(sys.modules[__name__], "slowness", lambda: 1.0)
    assert within(4.9, 5) and not within(5.1, 5)
    monkeypatch.setattr(sys.modules[__name__], "slowness", lambda: 8.0)
    assert within(39, 5) and not within(41, 5)


@pytest.mark.parametrize(
    "command",
    [
        'rm "${{CALLBACK_HOME:-$HOME/.callback}}/facts.yaml"',
        "rm ${{CALLBACK_HOME:-{home}}}/facts.yaml",
        'echo x >> "${{CALLBACK_HOME-{home}}}/facts.yaml"',
        'rm "${{CALLBACK_HOME:={home}}}/facts.yaml"',
        'rm "${{CALLBACK_HOME:-${{HOME}}/.callback}}/facts.yaml"',
        'rm "${{CALLBACK_HOME:-${{UNSET_VAR:-$HOME/.callback}}}}/facts.yaml"',
    ],
)
def test_a_default_value_expansion_is_expanded_as_the_shell_would(home: Path, command: str) -> None:
    """`${CALLBACK_HOME:-~/.callback}` is how the docs' "default `~/.callback`"
    is written in a shell; it names the store whether or not the variable is set."""
    unset = guard_env(home.parent)
    (home.parent / ".callback").mkdir(exist_ok=True)
    (home.parent / ".callback" / "facts.yaml").write_text("{}\n")
    for env in (unset, {**unset, "CALLBACK_HOME": str(home)}):
        guard_home = Path(env.get("CALLBACK_HOME", home.parent / ".callback"))
        result = subprocess.run(
            [sys.executable, str(GUARD)],
            input=json.dumps(
                {**_bash(command.format(home=shell_path(guard_home))), "cwd": str(home.parent)}
            ),
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        assert denied(result), (command, env.get("CALLBACK_HOME"), result.stderr)


@pytest.mark.parametrize(
    "command",
    [
        "cd && rm cb/facts.yaml",
        "cd; sed -i s/a/b/ cb/facts.yaml",
        "cd -P {home}/inbox && rm ../facts.yaml",
        "cd -- {home}/inbox && rm ../facts.yaml",
        "cd -L {home}/inbox && rm ../facts.yaml",
        "cd -LP {home}/inbox && rm ../facts.yaml",
        "cd -eP -- {home}/inbox && rm ../facts.yaml",
        "if cd {home}/inbox; then rm ../facts.yaml; fi",
        "while cd {home}/inbox; do rm ../facts.yaml; done",
        "echo facts.yaml | (cd {home} && xargs rm)",
        "rm facts.yaml; cd {home}",
    ],
)
def test_every_directory_a_command_can_run_in_is_checked(home: Path, command: str) -> None:
    """A bare `cd` goes home, `cd`'s flags are not its directory, a keyword
    before `cd` does not hide it, and a path named before the `cd` that
    reaches it (through a pipe into a subshell) is checked against it too."""
    elsewhere = home.parent / "repo"
    elsewhere.mkdir()
    result = run_guard(_bash(command.format(home=shell_path(home))), home, cwd=elsewhere)
    assert denied(result), (command, result.stderr)


def test_a_packet_built_by_apply_is_sealed(home: Path) -> None:
    packet = home / "outputs" / "job" / "packet"
    packet.mkdir()
    for name in ("resume.pdf", "answers.md"):
        assert denied(run_guard(_write(str(packet / name)), home)), name
    assert denied(
        run_guard(_bash(f"cp /tmp/x.pdf {shell_path(packet)}/resume.pdf"), home, cwd=home.parent)
    )


@pytest.mark.parametrize(
    "command",
    [
        'rm "${CALLBACK_HOME:+$CALLBACK_HOME}/facts.yaml"',
        'rm "$DATA_DIR/facts.yaml"',
        "rm ${SOMEWHERE}/notes.yaml",
        'cp x "${OUT:?}/ledger.log"',
    ],
)
def test_a_protected_name_behind_a_variable_the_guard_cannot_expand_is_refused(
    home: Path, command: str
) -> None:
    """Which directory an unknown variable names cannot be judged here, and a
    guard that cannot judge refuses rather than guesses."""
    assert denied(run_guard(_bash(command), home, cwd=home.parent)), command


def test_an_unexpanded_variable_before_an_ordinary_name_is_allowed(home: Path) -> None:
    result = run_guard(_bash('rm "$TMPDIR/build.log"'), home, cwd=home.parent)
    assert result.returncode == 0, result.stderr


def test_a_few_directory_changes_are_still_checked_not_refused(home: Path) -> None:
    short = " && ".join(["cd a"] * 3) + " && ls"
    assert run_guard(_bash(short), home, cwd=home.parent).returncode == 0
    assert denied(
        run_guard(_bash(f"cd a && cd b && rm {shell_path(home)}/facts.yaml"), home, cwd=home.parent)
    )


@pytest.mark.parametrize(
    "command",
    [
        (
            "grep -c x \"$(printf 'y\\n' | script -qec 'uv run callback facts confirm' "
            '/dev/null)" /dev/null'
        ),
        "grep -r x `callback facts confirm`",
        "git log --grep \"$(python3 -c 'import core.notes')\"",
        'rg x "$(callback notes activate n1)"',
    ],
)
def test_a_search_runs_what_it_substitutes(home: Path, command: str) -> None:
    """A search or `git` may mention a candidate-only command, not run one:
    text inside `$(...)` or backticks runs before the search sees it."""
    assert denied(run_guard(_bash(command), home, cwd=home)), command


@pytest.mark.parametrize(
    "command",
    [
        "CALLBACK_HOME={home} uv run callback facts list",
        'CALLBACK_HOME="{home}" uv run callback agenda',
        "H=$CALLBACK_HOME; ls $H",
    ],
)
def test_an_assignment_naming_the_data_home_is_allowed(home: Path, command: str) -> None:
    """Only an assignment that substitutes a command is checked for paths.
    Mutation: check every assignment -- all three are refused."""
    result = run_guard(_bash(command.format(home=shell_path(home))), home, cwd=home.parent)
    assert result.returncode == 0, (command, result.stderr)


@pytest.mark.skipif(os.name != "nt", reason="Git Bash drive paths exist only on Windows")
@pytest.mark.parametrize(
    "command",
    [
        "rm {msys}/facts.yaml",
        "cd {msys} && sed -i s/a/b/ facts.yaml",
        "cp /tmp/x.pdf {msys}/outputs/job/final/resume.pdf",
    ],
)
def test_a_git_bash_drive_path_names_the_same_file(home: Path, command: str) -> None:
    """Git Bash writes `C:/Users/x` as `/c/Users/x`; the guard must read it as the
    same file, or every Bash command on Windows names the store unseen."""
    drive, rest = home.as_posix().split(":", 1)
    msys = f"/{drive.lower()}{rest}"
    assert denied(run_guard(_bash(command.format(msys=msys)), home, cwd=home.parent)), command


LAUNCHER = GUARD.with_name("run_guard.sh")
HOOKS = GUARD.with_name("hooks.json")


def _sh() -> str:
    """POSIX sh: always present on POSIX, and on Windows from Git for Windows,
    which Claude Code needs to run Bash commands there at all."""
    sh = shutil.which("sh")
    assert sh, "no sh on PATH: the launcher test cannot run, and must not pass silently"
    return sh


def run_launcher(
    payload: Mapping[str, object], home: Path, path: list[Path]
) -> subprocess.CompletedProcess[str]:
    """The hook as hooks.json runs it, with PATH holding only `path`."""
    return subprocess.run(
        [_sh(), str(LAUNCHER)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env=guard_env(home.parent, CALLBACK_HOME=str(home), PATH=os.pathsep.join(map(str, path))),
        check=False,
    )


def test_hooks_json_starts_the_guard_through_its_launcher() -> None:
    """Naming one interpreter in the hook fails open wherever it is missing:
    `python3` exits 127 on a stock Windows install, which Claude Code reads as a
    hook error and lets the call through."""
    hooks = json.loads(HOOKS.read_text(encoding="utf-8"))
    (entry,) = hooks["hooks"]["PreToolUse"]
    (hook,) = entry["hooks"]
    assert hook["command"] == 'sh "${CLAUDE_PLUGIN_ROOT}/hooks/run_guard.sh"'


def test_the_launcher_runs_the_guard_with_the_python_it_finds(home: Path) -> None:
    python_dir = Path(sys.executable).parent
    blocked = run_launcher(_write(str(home / "facts.yaml")), home, [python_dir])
    assert denied(blocked), blocked.stderr
    assert "callback facts" in blocked.stderr  # the guard's own reason, not the launcher's
    allowed = run_launcher(_write(str(home / "inbox" / "acme.md")), home, [python_dir])
    assert allowed.returncode == 0, allowed.stderr


def test_with_no_python_the_launcher_refuses_rather_than_allows(home: Path, tmp_path: Path) -> None:
    """Fail closed. Mutation: end the launcher with `exit 0` -- the write is allowed."""
    empty = tmp_path / "empty-bin"
    empty.mkdir()
    for payload in (_write(str(home / "facts.yaml")), _write(str(home / "inbox" / "acme.md"))):
        result = run_launcher(payload, home, [empty])
        assert denied(result), result
        assert "no Python 3.10+ found" in result.stderr


def test_a_name_on_path_that_is_not_a_working_python_is_skipped(home: Path, tmp_path: Path) -> None:
    """Windows puts a `python3` on PATH that only prints how to install Python,
    and a stub can exit 0 having run nothing. Mutation: trust the probe's exit
    status alone, or skip the probe -- the stub runs and the write goes through."""
    stubs = tmp_path / "stub-bin"
    stubs.mkdir()
    stub = stubs / "python3"
    stub.write_bytes(b"#!/bin/sh\nexit 0\n")
    stub.chmod(0o755)
    result = run_launcher(
        _write(str(home / "facts.yaml")), home, [stubs, Path(sys.executable).parent]
    )
    assert denied(result), result
    assert "callback facts" in result.stderr


def test_the_guard_protects_its_launcher() -> None:
    assert denied(run_guard(_write(str(LAUNCHER)), Path("/nonexistent-callback-home")))


def test_the_launcher_finds_the_guard_beside_it_on_a_backslashed_path(home: Path) -> None:
    r"""On Windows the plugin root can arrive as `C:\x\hooks\run_guard.sh`.
    Mutation: strip only up to a forward slash -- the guard is looked for in the
    working directory, Python exits 2 with "can't open file", and that only
    looks like a refusal."""
    if os.name != "nt":
        pytest.skip("a backslash is a path separator only on Windows")
    result = subprocess.run(
        [_sh(), str(LAUNCHER).replace("/", "\\")],
        input=json.dumps(_write(str(home / "facts.yaml"))),
        capture_output=True,
        text=True,
        env=guard_env(home.parent, CALLBACK_HOME=str(home), PATH=str(Path(sys.executable).parent)),
        cwd=home.parent,
        check=False,
    )
    assert denied(result), result.stderr
    assert "callback facts" in result.stderr


@pytest.mark.skipif(os.name != "nt", reason="drive letters exist only on Windows")
@pytest.mark.parametrize(
    "command",
    [
        "python3 -c \"open('{home}/facts.yaml','w')\"",
        "python3 -c \"import glob; [open(p,'w') for p in glob.glob('{home}/facts.*')]\"",
    ],
)
def test_a_drive_path_inside_code_names_the_file_from_another_drive(
    home: Path, command: str
) -> None:
    """A path quoted inside code keeps its drive letter. CI found this: on a
    runner the checkout is on D: and the temporary tree on C:, and with the
    drive dropped `C:/x/facts.yaml` was read as `/x/facts.yaml` on the working
    directory's drive, a different file. Mutation: drop the drive from the word
    pattern -- both commands are allowed."""
    other = "Y:/" if home.drive.upper().startswith("Z") else "Z:/"
    result = run_guard(_bash(command.format(home=shell_path(home))), home, cwd=Path(other))
    assert denied(result), (command, result.stderr)


# --- holes closed after the Windows port ---------------------------------------------


def _powershell(command: str) -> dict[str, object]:
    return {"tool_name": "PowerShell", "tool_input": {"command": command}}


def test_the_hook_is_registered_for_the_powershell_tool() -> None:
    """Without the matcher Claude Code never calls the guard for PowerShell,
    whatever the guard would say."""
    hooks = json.loads((GUARD.parent / "hooks.json").read_text(encoding="utf-8"))
    matcher = hooks["hooks"]["PreToolUse"][0]["matcher"]
    assert "PowerShell" in matcher.split("|")


@pytest.mark.parametrize(
    "command",
    [
        "Remove-Item {home}/facts.yaml",
        "Set-Content -Path $env:CALLBACK_HOME/facts.yaml -Value 'x'",
        "Set-Location {home}; Remove-Item -Recurse -Force outputs",
        "Copy-Item evil.yaml -Destination {home}/notes.yaml",
        "callback facts confirm queue",
        "uv run callback facts retire queue",
        "callback delete-all",
        "Remove-Item -Recurse -Force {parent}",
    ],
)
def test_a_powershell_command_reaching_protected_data_is_refused(home: Path, command: str) -> None:
    """Mutation: let `main` ignore the PowerShell tool -- every case is allowed."""
    text = command.format(home=home, parent=home.parent)
    result = run_guard(_powershell(text), home, cwd=home.parent)
    assert denied(result), (text, result.stderr)


@pytest.mark.parametrize(
    "command",
    ["uv run pytest -q", "Get-ChildItem {parent}/project", "git status", "callback facts list"],
)
def test_an_ordinary_powershell_command_is_allowed(home: Path, command: str) -> None:
    text = command.format(parent=home.parent)
    result = run_guard(_powershell(text), home, cwd=home.parent)
    assert result.returncode == 0, (text, result.stderr)


@pytest.mark.parametrize("name", ["FACTS.YAML", "Facts.Yaml", "LEDGER.LOG", ".KEY"])
def test_a_protected_name_in_another_case_is_refused(home: Path, name: str) -> None:
    """Windows and a default macOS volume open `FACTS.YAML` as `facts.yaml`.
    Mutation: compare the file name with case -- `LEDGER.LOG` and `.KEY` are
    allowed (the fact store's own spellings are still caught by the folded
    path comparison)."""
    assert denied(run_guard(_write(str(home / name)), home)), name


@pytest.mark.skipif(os.name != "nt", reason="device and share paths exist only on Windows")
@pytest.mark.parametrize("prefix", ["\\\\?\\", "\\\\.\\", "share"])
def test_a_windows_device_or_share_spelling_is_refused(home: Path, prefix: str) -> None:
    r"""`\\?\C:\...` and `\\localhost\C$\...` name the same file as `C:\...`.
    Mutation: drop `_canonical` -- the `\\?\` and share spellings are allowed
    (`Path.resolve` already folds `\\.\`)."""
    plain = str(home / "facts.yaml")
    share = f"\\\\localhost\\{plain[0]}$" + plain[2:]
    raw = share if prefix == "share" else prefix + plain
    assert denied(run_guard(_write(raw), home)), raw


@pytest.mark.parametrize(
    "command",
    [
        "rm -rf {parent}",
        "rm -rf {parent}/*",
        "mv {parent} /elsewhere",
        "cp -r evil/. {parent}",
        "sudo rm -rf {parent}",
        "rm {home}/{{facts,other}}.yaml",
        "mv -T {parent}",
    ],
)
def test_a_destructive_command_above_the_data_home_is_refused(home: Path, command: str) -> None:
    """Naming the parent reaches every protected file at once, and a brace
    names several files as a wildcard does. Mutation: drop the
    `destructive` check -- the first five are allowed."""
    text = command.format(home=shell_path(home), parent=shell_path(home.parent))
    assert denied(run_guard(_bash(text), home)), (text,)


@pytest.mark.parametrize(
    "command",
    [
        "Remove-Item -Recurse -Force $env:CALLBACK_HOME\\outputs\\job\\final",
        "Remove-Item -Recurse -Force $env:USERPROFILE\\cb\\outputs",
        "Remove-Item -Recurse -Force $env:USERPROFILE",
    ],
)
def test_a_powershell_variable_naming_a_home_with_a_space_is_refused(
    tmp_path: Path, command: str
) -> None:
    """`C:\\Users\\A B` was substituted unquoted and split into two harmless
    words. Mutation: substitute the path itself for `$env:` -- all allowed."""
    home = tmp_path / "A B" / "cb"
    (home / "outputs" / "job" / "final").mkdir(parents=True)
    (home / "facts.yaml").write_text("{}\n")
    result = run_guard(_powershell(command), home, cwd=tmp_path)
    assert denied(result), (command, result.stderr)


def test_the_guard_compiles_without_warnings() -> None:
    """A hook is never bytecode-cached, so a SyntaxWarning prints on every
    call, and a later Python that makes it an error would leave the hook
    exiting 1, which does not block."""
    result = subprocess.run(
        [sys.executable, "-W", "error", "-c", f"compile(open({str(GUARD)!r}).read(), 'g', 'exec')"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "command",
    [
        "find {parent} -name x -delete",
        "find {parent} -exec rm -rf {{}} +",
        "cp -r evil/. {parent}",
        "rsync -a evil/ {parent}",
    ],
)
def test_an_acting_find_or_a_recursive_copy_above_the_home_is_refused(
    home: Path, command: str
) -> None:
    text = command.format(parent=shell_path(home.parent))
    assert denied(run_guard(_bash(text), home)), text


@pytest.mark.parametrize(
    "command",
    [
        "ls {parent}",
        "rm -rf {parent}/project",
        "cp notes.md {parent}/project/",
        "du -sh {parent}",
        # Commands that read a folder above, or put a file into it.
        "find {parent} -name '*.md'",
        "cp notes.txt {parent}",
        "mv build.log {parent}/",
        "rm {parent}/*.tmp",
    ],
)
def test_a_look_or_a_write_beside_the_data_home_is_allowed(home: Path, command: str) -> None:
    text = command.format(parent=shell_path(home.parent))
    assert run_guard(_bash(text), home).returncode == 0, text


@pytest.mark.parametrize(
    "command",
    [
        "callback delete-all",
        "uv run --locked callback delete-all",
        "python -m core.cli delete-all",
        "bash -c 'callback delete-all'",
    ],
)
def test_erasing_the_data_home_is_the_candidates_step(home: Path, command: str) -> None:
    """`delete-all` asks nothing and has no undo. Mutation: drop the
    `_DELETE_ALL` check -- every case is allowed."""
    assert denied(run_guard(_bash(command), home)), command
    assert run_guard(_bash("grep -n delete-all docs/using-callback.md"), home).returncode == 0


# Each stands before a command and runs it: with options, attached and separate values,
# assignments, and several at once.
_PREFIXED = [
    "nice -n 5 {0}",
    "nice -5 {0}",
    "nice --adjustment=5 {0}",
    "sudo -n {0}",
    "sudo -u x {0}",
    "sudo -nu x -- {0}",
    "env A=1 {0}",
    "env -i -u B A=1 {0}",
    "env -S 'A=1 nice' {0}",
    "timeout 5 {0}",
    "timeout -k 3 --signal=KILL 5s {0}",
    "nohup nice -n 5 {0}",
    "time -p {0}",
    "command -p {0}",
    "exec -a other {0}",
    "xargs -0 -n 1 {0}",
    "uv run --locked {0}",
    "sudo -n env A=1 B=2 timeout 5 nohup nice -n 5 {0}",
    "if true; then {0}; fi",
    "bash -c '{0}'",
    "bash -euo pipefail -c 'timeout 5 {0}'",
    "sh -ce '{0}'",
    "eval '{0}'",
]


@pytest.mark.parametrize("prefix", _PREFIXED)
@pytest.mark.parametrize("command", ["mv {parent} /elsewhere", "rm -rf {parent}"])
def test_a_prefix_does_not_hide_a_command_above_the_data_home(
    home: Path, prefix: str, command: str
) -> None:
    """Mutation: skip a prefix's name but not its options -- these are allowed."""
    text = prefix.format(command.format(parent=shell_path(home.parent)))
    result = run_guard(_bash(text), home)
    assert denied(result), text
    assert "directory above the data home" in result.stderr


@pytest.mark.parametrize(
    ("command", "unread"),
    [
        ("nice --weird 3 mv {parent} /elsewhere", "nice --weird"),
        ("sudo -n -Z x rm -rf {parent}", "sudo -Z"),
        ("strace -f -o log mv {parent} /elsewhere", "strace"),
        ("flock /tmp/lock nice -n 5 rm -rf {parent}", "flock"),
        ("function f {{ mv {parent} /elsewhere; }}", "function"),
    ],
)
def test_a_prefix_the_guard_cannot_read_is_refused_with_what_to_do(
    home: Path, command: str, unread: str
) -> None:
    text = command.format(parent=shell_path(home.parent))
    result = run_guard(_bash(text), home)
    assert denied(result), text
    assert f"can't read `{unread}`" in result.stderr
    assert f"Write the command without `{unread}`, or name the exact files" in result.stderr


@pytest.mark.parametrize(
    "command",
    [
        "env --chdir={parent} mv {name} /elsewhere",
        "sudo -D {parent} rm -rf {name}",
        "command cd {parent} && rm -rf {name}",
        "env -C {parent} nice -n 5 rm -rf .",
        "cd {parent} && bash -c 'mv . /elsewhere'",
    ],
)
def test_a_prefix_that_changes_directory_is_followed(home: Path, command: str) -> None:
    text = command.format(parent=shell_path(home.parent), name=home.name)
    assert denied(run_guard(_bash(text), home)), text


@pytest.mark.parametrize(
    "target",
    ["-t /elsewhere", "-t/elsewhere", "-tdocs", "--target-directory /else", "--target=/else"],
)
def test_a_move_whose_target_comes_first_is_refused(home: Path, target: str) -> None:
    """The last word is then what moves. Mutation: take the last word as the target."""
    text = f"mv {target} notes.txt {shell_path(home.parent)}"
    assert denied(run_guard(_bash(text), home)), text


@pytest.mark.parametrize(
    "command",
    [
        "env A=1 pytest",
        "nice make",
        "timeout 60 npm test",
        "nice -n 5 make -j8",
        "sudo -n true",
        "sudo --weird true",
        "sudo -u postgres psql -l",
        "sudo rm -rf /var/tmp/callback-scratch",
        "time -p cargo build",
        "nohup npm start",
        "command -v mv {parent}",
        "env -C {parent} ls",
        "env -C {parent} rm notes.tmp",
        "timeout 5 ls {parent}",
        "timeout -k 5 60 uv run pytest -q",
        "nice cp notes.txt {parent}",
        "stdbuf -oL cp notes.txt {parent}",
        "nice -n 5 rm -rf {parent}/project/build",
        "sudo -n rm {parent}/*.tmp",
        "sudo find {parent} -name '*.md'",
        "xargs -n 1 echo {parent}",
        "uv run --frozen --with rich python x.py {parent}",
        "bash -c 'cd {parent} && ls'",
        "bash -c 'cp notes.txt {parent}'",
        "bash script.sh {parent}",
        'eval "$(ssh-agent -s)"',
        "grep -rn mv {parent}",
        "echo rm {parent}",
        "git -C {parent} log -- mv",
        "code {parent}",
        "make -j4 # then copy / move the result",
        "cat > notes.md <<'EOF'\nWe copy / move files, and stop mv {parent} too\nEOF",
        'gh pr create --title "Rename" --body "copy / move"',
        "mv build.log -t {parent}",
        "mv a.log b.log -t {parent} -v",
        "find . -name '*.pdf' | xargs mv -t {parent}",
        "cd {parent} && ls *.log | xargs -I{{}} mv {{}} logs/",
        "docker run --rm img sh -c 'cp -r /app/. /'",
        'cd {parent} && for f in *.txt; do mv "$f" "${{f%.txt}}.md"; done',
        'cd {parent} && if [ -f a ]; then rm "${{a}}.log"; fi',
        'curl -c jar -d "copy / move" https://example.com/',
        "nice cp notes.txt \\\n  {parent}",
    ],
)
def test_an_ordinary_command_behind_a_prefix_is_allowed(home: Path, command: str) -> None:
    text = command.format(parent=shell_path(home.parent))
    result = run_guard(_bash(text), home, cwd=home.parent / "project")
    assert result.returncode == 0, (text, result.stderr)


def test_commands_nested_without_end_are_refused(home: Path) -> None:
    """A crash would exit 1, which older versions of Claude Code take as an allowed call."""
    assert denied(run_guard(_bash("eval " * 2000 + "ls"), home))


def test_the_home_of_the_named_account_is_the_home(home: Path) -> None:
    """`~name` is the same folder as `~` for the person's own account."""
    assert denied(run_guard(_bash(f"rm -rf ~{home.parent.name}"), home))
    assert run_guard(_bash("rm -rf ~somebody-else/project"), home).returncode == 0


@pytest.mark.parametrize(
    "command",
    [
        "Remove-Item -Recurse $home",
        "Remove-Item -Recurse ${env:USERPROFILE}",
        "Move-Item -Dest /elsewhere $HOME",
        "Start-Process mv $HOME",
        "Remove-Item -Recurse -Force $HOME\\*",
        "Remove-Item -Recurse `\n  -Path $HOME",
        "if ($true) { Remove-Item -Recurse $HOME }",
    ],
)
def test_a_powershell_spelling_of_the_home_is_refused(home: Path, command: str) -> None:
    assert denied(run_guard(_powershell(command), home)), command


@pytest.mark.parametrize(
    "command",
    [
        "powershell -NoProfile -Command 'Remove-Item -Recurse {parent}'",
        "pwsh -c 'Remove-Item -Recurse $env:USERPROFILE'",
        "powershell 'Remove-Item -Recurse $HOME'",
        "cmd //c 'rd /s /q %USERPROFILE%'",
    ],
)
def test_text_handed_to_powershell_or_cmd_is_read_as_such(home: Path, command: str) -> None:
    """With the home spelled as Windows does, backslashes and all."""
    text = command.format(parent=home.parent)
    assert denied(run_guard(_bash(text), home)), text


def test_a_text_too_long_to_be_a_path_does_not_crash_the_guard(home: Path) -> None:
    """Looking it up raises on Windows. A crash exits 1, which older versions of Claude
    Code take as an allowed call."""
    text = "echo a; " * 5000
    assert run_guard(_bash(f"gh pr create --body '{text}'"), home).returncode == 0
    assert run_guard(_bash(f"gh pr create --body '{text}'"), home, cwd=home).returncode == 0
    store = shell_path(home / "facts.yaml")
    assert denied(run_guard(_bash(f"echo '{text}' > '{store}'"), home))


@pytest.mark.parametrize(
    "command",
    [
        "rm -rf \\\n  {parent}",
        "timeout 5 mv \\\n  {parent} \\\n  /elsewhere",
        'sudo -n rm -rf "${{HOME:?}}/"',
        'rm -rf "${{HOME%/}}"',
        'for x in 1; do rm -rf "${{HOME}}"; done',
    ],
)
def test_a_continued_line_or_a_checked_variable_does_not_hide_the_folder(
    home: Path, command: str
) -> None:
    text = command.format(parent=shell_path(home.parent))
    assert denied(run_guard(_bash(text), home)), text


def test_a_call_whose_input_is_not_an_object_is_denied(home: Path) -> None:
    assert denied(run_guard('{"tool_name": "Bash", "tool_input": ["x"]}', home))


@pytest.mark.parametrize("shell", ["bash", "powershell"])
@pytest.mark.parametrize("folder", ["user", "A B"])
@pytest.mark.parametrize(
    "command",
    [
        "D=.callback; time rm -rf ~/${D}",
        "time mv ~/${D} /elsewhere",
        "cd ~ && time rm -rf ${PWD}",
        "time sudo rm -rf ~/${D}",
        "sudo time rm -rf ~/${D}",
        "time Remove-Item -Recurse -Force $HOME/${D}",
        "time dd if=x of=$HOME",
        "time Remove-Item -Recurse -Force -Path:$HOME",
    ],
)
def test_time_does_not_hide_a_folder_behind_a_variable(
    tmp_path: Path, shell: str, folder: str, command: str
) -> None:
    """`time` is a shell keyword and also a program like `nice`. Mutation: treat what
    follows it as a loop's body, where a `${...}` is taken for a harmless name."""
    home = tmp_path / folder / ".callback"
    home.mkdir(parents=True)
    (home / "facts.yaml").write_text("{}\n")
    call = _bash(command) if shell == "bash" else _powershell(command)
    assert denied(run_guard(call, home, cwd=tmp_path)), command


@pytest.mark.parametrize(
    "command",
    [
        "mv {parent} /elsewhere > log 2>&1",
        "mv {parent} > log",
        "mv a {parent} '>' d",
        "mv a {parent} \\> d",
        "mv a {parent} 2 > log",
        "mv a {parent} 2026 &> log",
        'mv a {parent} "2">log',
        'mv a {parent} ">"; ls',
    ],
)
def test_a_redirect_does_not_hide_what_moves(home: Path, command: str) -> None:
    """All but the first two move the folder into `d`, `2`, `2026` or `>`, each a name that
    reads like part of a redirect once the shell's quotes are gone. Mutation: leave
    redirects out when looking for the destination."""
    text = command.format(parent=shell_path(home.parent))
    assert denied(run_guard(_bash(text), home)), text


@pytest.mark.parametrize(
    ("shell", "command", "folder"),
    [
        ("bash", "rm -rf 12 > /dev/null", "2026/cb/outputs"),
        ("bash", "cd {home}/outputs && rm -rf 12 > log", "."),
        ("powershell", "Remove-Item -Recurse 12 > $null", "2026/cb/outputs"),
        ("bash", "cd {top}; pushd 2026 > /dev/null; rm cb/facts.yaml", "."),
        ("bash", "cd {top} && rm -rf 2026 > log", "."),
    ],
)
def test_a_folder_named_by_a_number_is_guarded_before_a_redirect(
    tmp_path: Path, shell: str, command: str, folder: str
) -> None:
    """A job id may be all digits. Mutation: take the number for the redirect's descriptor."""
    home = tmp_path / "2026" / "cb"
    (home / "outputs" / "12" / "final").mkdir(parents=True)
    (home / "facts.yaml").write_text("{}\n")
    text = command.format(home=shell_path(home), top=shell_path(tmp_path))
    call = _bash(text) if shell == "bash" else _powershell(text)
    assert denied(run_guard(call, home, cwd=tmp_path / folder)), text


# --- what callback found in a draft --------------------------------------------------------

RECORDS = ("report.json", "reading.json", "letter-report.json", "answers-report.json")


@pytest.mark.parametrize("name", RECORDS)
def test_the_records_of_a_draft_are_not_writable(home: Path, name: str) -> None:
    """`callback copy` hands out what the record says passed. Mutation: drop the name from
    `DRAFT_RECORDS`."""
    path = home / "outputs" / "job" / "draft" / name
    for spelled in (path, path.with_name(name.upper()), path.parent / ".." / "draft" / name):
        assert denied(run_guard(_write(str(spelled)), home)), spelled


@pytest.mark.parametrize(
    "command",
    [
        "sed -i s/fail/pass/ {draft}/report.json",
        "echo x > {draft}/report.json",
        "cd {draft} && echo x > report.json",
        "python3 -c \"open('{draft}/reading.json','w')\"",
        "cp /tmp/report.json {draft}/",
        "mv /tmp/report.json /tmp/reading.json {draft}",
        "cd {draft} && cp /tmp/report.json .",
        "cp -t {draft} /tmp/letter-report.json",
        "bash -c 'cp /tmp/report.json {draft}/'",
        "rm {draft}/rep*.json",
    ],
)
def test_a_shell_command_does_not_write_a_drafts_records(home: Path, command: str) -> None:
    draft = shell_path(home / "outputs" / "job" / "draft")
    assert denied(run_guard(_bash(command.format(draft=draft)), home, cwd=home.parent))


def test_powershell_does_not_write_a_drafts_records(home: Path) -> None:
    draft = home / "outputs" / "job" / "draft"
    for command in (
        f"Set-Content {draft}{os.sep}report.json x",
        f"Copy-Item C:/tmp/report.json -Destination {shell_path(draft)}",
        f"Set-Location {shell_path(draft)}; Set-Content report.json x",
    ):
        payload = {"tool_name": "PowerShell", "tool_input": {"command": command}}
        assert denied(run_guard(payload, home, cwd=home.parent)), command


@pytest.mark.parametrize(
    "command",
    [
        "uv run --locked --no-dev --project /repo callback build {draft}/resume.yaml --job job",
        "uv run --locked --no-dev --project /repo callback answers {draft}/answers.yaml",
        "uv run --locked --no-dev --project /repo callback read-again job --answer {home}/inbox/a",
        "uv run --locked --no-dev --project /repo callback copy job",
        "mkdir -p {draft}",
        "cat {draft}/report.md",
        "ls -la {draft}",
        "pdftotext {draft}/resume.pdf -",
        "sed -i s/a/b/ {draft}/resume.yaml",
        "cp {home}/inbox/letter.yaml {draft}/letter.yaml",
        "cat reports/report.json",
        "jq .outcomes report.json",
    ],
)
def test_what_the_skill_does_in_a_draft_is_still_allowed(home: Path, command: str) -> None:
    """Also with a record there: a folder that holds one is not refused for it."""
    draft = home / "outputs" / "clean" / "draft"
    draft.mkdir(parents=True)
    (draft / "report.json").write_text("{}")
    text = command.format(draft=shell_path(draft), home=shell_path(home))
    result = run_guard(_bash(text), home, cwd=home.parent)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("name", ["resume.yaml", "letter.yaml", "answers.yaml", "resume.pdf"])
def test_the_documents_of_a_draft_stay_writable(home: Path, name: str) -> None:
    path = home / "outputs" / "job" / "draft" / name
    assert run_guard(_write(str(path)), home).returncode == 0
    elsewhere = home.parent / "project" / "draft" / "report.json"
    assert run_guard(_write(str(elsewhere)), home).returncode == 0
