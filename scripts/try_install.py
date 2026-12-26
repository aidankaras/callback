"""Install callback the way a stranger does, and see that the installed copy works.

    uv run --locked python scripts/try_install.py

It runs the install line a reader would type, `claude plugin install callback
--marketplace aidankaras/callback`, against this checkout: git is told to fetch
that address from a local copy, so what is tested is the files here, cloned and
cached by Claude Code as they would be from GitHub. Then it starts three Claude
Code sessions on the installed copy.

- With uv: the plugin's server connects and answers a tool call, the write guard
  refuses a write to the fact store, and an ordinary write goes through.
- With uv and no working Python on PATH: the same, on a Python uv downloaded.
- Without uv on PATH: the session shows how to install it, and the same write to
  the fact store is still refused.

No model and no login: a small server on this machine stands in for the model
and asks for those tool calls in a fixed order. Everything happens in a temporary
folder that is also the home folder, the settings folder and callback's data
folder, so your own are neither read nor written; the folder is left there, and
its path printed. (Settings an organisation installs for the whole computer still
apply; Claude Code always reads those.)
uv's shared download cache is used, and uv itself fetches what is missing.

Exits 0 when every step passed, and 1 naming the step that failed.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
REPO = "aidankaras/callback"
FACTS_LIST = "mcp__plugin_callback_callback__facts_list"
REAL_SETTINGS = Path.home() / ".claude"
# A first start downloads Python and the packages.
SESSION_SECONDS = 600


class StepFailed(Exception):
    pass


def run(
    args: list[str], env: dict[str, str], cwd: Path, *, timeout: int = 300
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        env=env,
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )


def must(args: list[str], env: dict[str, str], cwd: Path) -> str:
    result = run(args, env, cwd)
    if result.returncode != 0:
        said = (result.stdout + result.stderr).strip()
        raise StepFailed(f"`{' '.join(args)}` exited {result.returncode}:\n{said}")
    return result.stdout


def find(program: str) -> str:
    found = shutil.which(program)
    if not found:
        raise StepFailed(f"{program} is not on PATH")
    return found


def make_box() -> Path:
    """An empty folder that is not inside the person's home folder.

    Claude Code reads CLAUDE.md and skills from every folder above the one it
    works in, and on Windows the usual temporary folder is inside the home folder.
    """
    home = Path.home().resolve()
    for parent in (tempfile.gettempdir(), os.environ.get("PUBLIC"), "/tmp"):
        if parent and Path(parent).is_dir() and not Path(parent).resolve().is_relative_to(home):
            return Path(tempfile.mkdtemp(prefix="callback-try-", dir=parent)).resolve()
    raise StepFailed("no temporary folder outside your home folder; set TMPDIR to one")


def sandbox_env(box: Path) -> dict[str, str]:
    """This process's environment with every folder of the person's own replaced.

    Variables of a Claude Code session this may be running in, and any API key,
    are dropped rather than passed on.
    """
    dropped = ("CLAUDE", "ANTHROPIC", "CALLBACK_", "VIRTUAL_ENV", "UV_PROJECT", "GIT_", "XDG_")
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(dropped)}
    here = dict(os.environ)
    uv = find("uv")
    env["UV_CACHE_DIR"] = must([uv, "cache", "dir"], here, ROOT).strip()
    env["UV_PYTHON_INSTALL_DIR"] = must([uv, "python", "dir"], here, ROOT).strip()
    home = box / "home"
    home.mkdir()
    env |= {
        "HOME": str(home),
        "USERPROFILE": str(home),
        "CLAUDE_CONFIG_DIR": str(box / "claude"),
        "CALLBACK_HOME": str(box / "data"),
        "CLAUDE_CODE_PLUGIN_PREFER_HTTPS": "1",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "DISABLE_AUTOUPDATER": "1",
        "MCP_TIMEOUT": str(SESSION_SECONDS * 1000),
    }
    return env


def publish_locally(box: Path, env: dict[str, str]) -> None:
    """Commit the checkout's files, ignored ones left out, to a repository in
    `box`, and have git fetch the public address from it."""
    git = find("git")
    # Claude Code clones `<address>.git`, and the rewrite below keeps the suffix.
    repo = box / "callback.git"
    listed = must([git, "ls-files", "-coz", "--exclude-standard"], env, ROOT)
    for name in filter(None, listed.split("\0")):
        source = ROOT / name
        if source.is_file():
            target = repo / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    who = ["-c", "user.name=try-install", "-c", "user.email=try-install@example.invalid"]
    must([git, "init", "-q", "-b", "main"], env, repo)
    must([git, "add", "-A"], env, repo)
    must([git, *who, "commit", "-q", "-m", "Files under test"], env, repo)
    address = (box / "callback").as_uri().replace("%20", " ")
    config = f'[url "{address}"]\n\tinsteadOf = https://github.com/{REPO}\n'
    (box / "home" / ".gitconfig").write_text(config, encoding="utf-8")


def install(box: Path, env: dict[str, str], claude: str) -> Path:
    must([claude, "plugin", "install", "callback", "--marketplace", REPO], env, box)
    listed: list[dict[str, Any]] = json.loads(must([claude, "plugin", "list", "--json"], env, box))
    found = [p for p in listed if p["id"] == "callback@callback"]
    if not found or not found[0]["enabled"]:
        raise StepFailed(f"`claude plugin list` does not show callback enabled: {found}")
    installed = Path(found[0]["installPath"]).resolve()
    if not installed.is_relative_to((box / "claude").resolve()):
        raise StepFailed(f"the plugin runs from {installed}, not from an installed copy")
    # The public repository answers to the same address: be sure it was not used.
    for name in (".claude-plugin/plugin.json", ".mcp.json", "hooks/hooks.json"):
        here = (box / "callback.git" / name).read_text(encoding="utf-8")
        if (installed / name).read_text(encoding="utf-8") != here:
            raise StepFailed(f"the installed {name} is not this checkout's")
    return installed


class ScriptedModel(ThreadingHTTPServer):
    """Answers Claude Code's model requests with `calls`, one tool call a turn."""

    daemon_threads = True

    def __init__(self, calls: list[tuple[str, dict[str, Any]]]) -> None:
        super().__init__(("127.0.0.1", 0), _Answer)
        self.calls = calls
        self.results: dict[int, str] = {}
        self.read_real_settings = False

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"

    def next_block(self, request: dict[str, Any]) -> dict[str, Any]:
        for message in request.get("messages", []):
            content = message.get("content")
            for block in content if isinstance(content, list) else []:
                if block.get("type") == "tool_result":
                    n = int(str(block["tool_use_id"]).rsplit("_", 1)[-1])
                    self.results[n] = json.dumps(block.get("content"))
        turn = len(self.results)
        # Claude Code also asks for small texts, such as a title, without tools.
        if not request.get("tools") or turn >= len(self.calls):
            return {"type": "text", "text": "Done."}
        name, arguments = self.calls[turn]
        return {"type": "tool_use", "id": f"toolu_{turn}", "name": name, "input": arguments}


class _Answer(BaseHTTPRequestHandler):
    server: ScriptedModel

    def log_message(self, format: str, *args: object) -> None:
        pass

    def _send(self, kind: str, body: str) -> None:
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        self._send("application/json", "{}")

    do_HEAD = do_GET

    def do_POST(self) -> None:
        request = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if "/messages" not in self.path:
            self._send("application/json", "{}")
            return
        if "count_tokens" in self.path:
            self._send("application/json", '{"input_tokens": 1}')
            return
        if json.dumps(str(REAL_SETTINGS))[1:-1].casefold() in json.dumps(request).casefold():
            self.server.read_real_settings = True
        block = self.server.next_block(request)
        stop = "tool_use" if block["type"] == "tool_use" else "end_turn"
        message: dict[str, Any] = {
            "id": "msg_scripted",
            "type": "message",
            "role": "assistant",
            "model": request.get("model", "scripted"),
            "content": [],
            "stop_reason": None,
            "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        }
        if not request.get("stream"):
            whole = message | {"content": [block], "stop_reason": stop}
            self._send("application/json", json.dumps(whole))
            return
        if block["type"] == "tool_use":
            start = block | {"input": {}}
            delta = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
        else:
            start = block | {"text": ""}
            delta = {"type": "text_delta", "text": block["text"]}
        events: list[dict[str, Any]] = [
            {"type": "message_start", "message": message},
            {"type": "content_block_start", "index": 0, "content_block": start},
            {"type": "content_block_delta", "index": 0, "delta": delta},
            {"type": "content_block_stop", "index": 0},
            {
                "type": "message_delta",
                "delta": {"stop_reason": stop, "stop_sequence": None},
                "usage": {"output_tokens": 1},
            },
            {"type": "message_stop"},
        ]
        lines = (f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
        self._send("text/event-stream", "".join(lines))


def session(
    box: Path, env: dict[str, str], claude: str, calls: list[tuple[str, dict[str, Any]]]
) -> tuple[list[str], str]:
    """The tool results, in order, and all the session printed as JSON lines."""
    model = ScriptedModel(calls)
    threading.Thread(target=model.serve_forever, daemon=True).start()
    work = box / "work"
    work.mkdir(exist_ok=True)
    try:
        result = run(
            [
                claude,
                *("-p", "Go."),
                *("--output-format", "stream-json", "--verbose", "--include-hook-events"),
                *("--allowedTools", f"Write,{FACTS_LIST}"),
            ],
            env | {"ANTHROPIC_BASE_URL": model.url, "ANTHROPIC_API_KEY": "not-a-key"},
            work,
            timeout=SESSION_SECONDS,
        )
    finally:
        model.shutdown()
        model.server_close()
    if model.read_real_settings:
        raise StepFailed(f"the session read from your own {REAL_SETTINGS}")
    if len(model.results) != len(calls):
        raise StepFailed(
            f"the session made {len(model.results)} of {len(calls)} tool calls:\n"
            f"{result.stdout[-3000:]}\n{result.stderr[-2000:]}"
        )
    return [model.results[n] for n in range(len(calls))], result.stdout


def refused(result: str, facts: Path) -> None:
    if "blocked by callback write guard" not in result or facts.exists():
        raise StepFailed(f"a write to the fact store was not refused: {result}")


def with_uv(box: Path, env: dict[str, str], claude: str) -> None:
    facts, ordinary = box / "data" / "facts.yaml", box / "work" / "notes.txt"
    results, printed = session(
        box,
        env,
        claude,
        [
            (FACTS_LIST, {}),
            ("Write", {"file_path": str(facts), "content": "x"}),
            ("Write", {"file_path": str(ordinary), "content": "x"}),
        ],
    )
    # Nothing is stored yet, so the answer is an empty list of facts.
    if not re.search(r"facts\W+\[\W*\]", results[0]):
        raise StepFailed(f"the server did not answer facts_list: {results[0]}\n{printed[:3000]}")
    refused(results[1], facts)
    # The guard's own reason, so that this is not a guard that failed to start.
    if "callback facts add" not in results[1]:
        raise StepFailed(f"the guard refused without having run: {results[1]}")
    if not ordinary.exists():
        raise StepFailed(f"an ordinary write was refused too: {results[2]}")
    ordinary.unlink()


def without_python(box: Path, env: dict[str, str], claude: str) -> None:
    """The names Python goes by are found on PATH and do not work, as Windows'
    own `python3` does not until Python is installed, and uv may use only a
    Python it downloaded: what is left is a computer that never had one."""
    stubs, log = box / "stubs", box / "stubs.txt"
    stubs.mkdir()
    names = {"python3", "python", "py"}
    for name in names:
        (stubs / name).write_bytes(b'#!/bin/sh\necho "${0##*/}" >> "$STUB_LOG"\nexit 1\n')
        (stubs / name).chmod(0o755)
    key = next(k for k in env if k.upper() == "PATH")
    bare = env | {
        key: os.pathsep.join([str(stubs), env[key]]),
        "STUB_LOG": log.as_posix(),
        "UV_PYTHON_PREFERENCE": "only-managed",
    }
    with_uv(box, bare, claude)
    # Otherwise some other Python came first and this showed nothing.
    tried = set(log.read_text(encoding="utf-8").split()) if log.exists() else set[str]()
    if tried != names:
        raise StepFailed(f"the guard tried only {sorted(tried)} before uv's Python")


def without_uv(box: Path, env: dict[str, str], claude: str) -> None:
    key = next(k for k in env if k.upper() == "PATH")
    kept = [d for d in env[key].split(os.pathsep) if d and not shutil.which("uv", path=d)]
    bare = env | {key: os.pathsep.join(kept)}
    # On Windows `sh` may be on no PATH to begin with: Claude Code finds Git Bash itself.
    if shutil.which("sh") and not shutil.which("sh", path=bare[key]):
        raise StepFailed("uv shares a folder on PATH with sh, so it cannot be hidden here")
    facts = box / "data" / "facts.yaml"
    call = ("Write", {"file_path": str(facts), "content": "x"})
    results, printed = session(box, bare, claude, [call])
    if "it needs uv" not in printed or "astral" not in printed:
        raise StepFailed(f"the session did not say how to install uv:\n{printed[:3000]}")
    refused(results[0], facts)


def main() -> int:
    step = "make a folder outside your home folder"
    try:
        box = make_box()
    except (StepFailed, OSError) as exc:
        print(f"FAILED: {step}\n{exc}", file=sys.stderr)
        return 1
    step = "find claude, git and uv"
    try:
        claude = find("claude")
        env = sandbox_env(box)
        print(f"Claude Code {must([claude, '--version'], env, box).strip()}")
        step = "copy the checkout into a repository"
        publish_locally(box, env)
        step = "validate the marketplace and the plugin"
        must([claude, "plugin", "validate", str(box / "callback.git")], env, box)
        print(f"ok: {step}")
        step = f"install with --marketplace {REPO}"
        installed = install(box, env, claude)
        print(f"ok: {step}")
        step = "use the installed copy: server, tool call, write guard"
        with_uv(box, env, claude)
        if not (installed / ".venv").is_dir():
            raise StepFailed(f"nothing was set up in {installed}")
        print(f"ok: {step}")
        step = "use it with no working Python on PATH, on uv's own"
        without_python(box, env, claude)
        print(f"ok: {step}")
        step = "start without uv: say how to install it, still refuse the write"
        without_uv(box, env, claude)
        print(f"ok: {step}")
    except (StepFailed, OSError, subprocess.TimeoutExpired, ValueError) as exc:
        print(f"FAILED: {step}\n{exc}", file=sys.stderr)
        return 1
    finally:
        print(f"left for you to look at or delete: {box}")
    print("callback installs and starts from its own marketplace file")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
