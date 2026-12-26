"""Ask Claude about every group of bullets and save each answer as it came.

    uv run python evals/meaning/run.py claude-sonnet-5-6 1    # model, pass

Uses the Claude Code sign-in of whoever runs it. Each group is one new session
without tools, settings, CLAUDE.md files, skills or an output style, which gets
`prompt.md` and the group. Groups already saved are skipped, so a run that
stopped halfway goes on where it was; an answer is never replaced.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import bullets

HERE = Path(__file__).resolve().parent
ANSWERS = HERE / "answers"
EFFORT = "medium"
AT_ONCE = 3


def asked(group: list[bullets.Bullet]) -> str:
    prompt = (HERE / "prompt.md").read_text(encoding="utf-8")
    return f"{prompt}\n{bullets.shown(group)}"


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def ask(model: str, text: str) -> dict[str, Any]:
    command = ["claude", "-p", "--model", model, "--effort", EFFORT, "--safe-mode", "--tools", ""]
    command += ["--strict-mcp-config", "--settings", '{"outputStyle":"default"}']
    command += ["--no-session-persistence", "--output-format", "json"]
    with tempfile.TemporaryDirectory() as empty:
        done = subprocess.run(
            command, input=text, capture_output=True, encoding="utf-8", cwd=empty, timeout=300
        )
    said = json.loads(done.stdout)
    if done.returncode or said["is_error"] or not said["result"].strip():
        raise RuntimeError(f"no answer: {done.stdout[:300]} {done.stderr[:300]}")
    if list(said["modelUsage"]) != [model]:
        raise RuntimeError(f"asked {model}, answered by {list(said['modelUsage'])}")
    return said


def main(model: str, number: str) -> int:
    path = ANSWERS / f"{model}-{number}.jsonl"
    path.parent.mkdir(exist_ok=True)
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    have = {json.loads(line)["group"] for line in lines}
    version = subprocess.run(["claude", "--version"], capture_output=True, text=True).stdout.split()

    def one(item: tuple[int, list[bullets.Bullet]]) -> dict[str, Any]:
        text = asked(item[1])
        said = ask(model, text)
        return {
            "group": item[0],
            "model": model,
            "effort": EFFORT,
            "claude_code": version[0],
            "asked_sha256": digest(text),
            "output_tokens": said["usage"]["output_tokens"],
            "answer": said["result"],
        }

    todo = [g for g in bullets.groups(bullets.build()).items() if g[0] not in have]
    failed = 0
    with (
        ThreadPoolExecutor(AT_ONCE) as pool,
        path.open("a", encoding="utf-8", newline="\n") as out,
    ):
        for future in [pool.submit(one, item) for item in todo]:
            try:
                out.write(json.dumps(future.result(), ensure_ascii=False) + "\n")
                out.flush()
            except (RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
                failed += 1
                print(f"{model} pass {number}: {error}", file=sys.stderr)
    print(f"{model} pass {number}: {len(have) + len(todo) - failed} groups saved, {failed} failed")
    return int(failed > 0)


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:]))
