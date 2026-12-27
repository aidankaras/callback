"""Ask Claude about every group of bullets and save each answer as it came.

    uv run python evals/meaning/run.py 2 claude-sonnet-5-6 1    # round, model, pass

Uses the Claude Code sign-in of whoever runs it. Each group is one new session
without tools, settings, CLAUDE.md files, skills or an output style, which gets
that round's prompt and the group. Claude Code adds its own instructions, details of
the computer and the account's email address, which no option here takes out. Groups
already saved are skipped, so a run that stopped halfway goes on where it was; an
answer is never replaced.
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
# Round 1 ran on an earlier prompt; everything after it on the one a person would use.
PROMPTS = {
    1: HERE / "round-1" / "prompt.md",
    2: HERE / "prompt.md",
    bullets.EXTRA: HERE / "prompt.md",
    bullets.PARTIAL: HERE / "prompt.md",
    bullets.ALONE: HERE / "prompt.md",
    bullets.EXAMPLE: HERE / "prompt.md",
    bullets.REPEAT: HERE / "prompt.md",
    bullets.FRAGMENTS: HERE / "prompt.md",
    bullets.FRAGMENTS_ALONE: HERE / "prompt.md",
    bullets.OWN_SENTENCE: HERE / "prompt.md",
    bullets.ALL_SENTENCES: HERE / "prompt.md",
}
# Where the answers are, for the runs that ask lines of an earlier set again.
FOLDERS = {
    bullets.EXTRA: HERE / "extra",
    bullets.ALONE: HERE / "partial" / "alone",
    bullets.EXAMPLE: HERE / "partial" / "example",
    bullets.REPEAT: HERE / "partial" / "repeat",
    bullets.FRAGMENTS_ALONE: HERE / "partial" / "fragments" / "alone",
    bullets.OWN_SENTENCE: HERE / "partial" / "repeat-own-sentence",
    bullets.ALL_SENTENCES: HERE / "partial" / "repeat-all-sentences",
}
EFFORT = "medium"
AT_ONCE = 3


def answers_file(round_: int, model: str, number: str) -> Path:
    folder = FOLDERS.get(round_, bullets.folder(round_) / "answers")
    return folder / f"{model}-{number}.jsonl"


def asked(round_: int, group: list[bullets.Bullet]) -> str:
    prompt = PROMPTS[round_].read_text(encoding="utf-8")
    return f"{prompt}\n{bullets.shown(group)}"


# A control added after round 2: the same groups with no facts, to see whether the changed
# bullets give themselves away. Asked of Opus once, by hand, with the options of `ask`.
WITHOUT_FACTS = (
    "Below are resume bullets. Some were changed so that they no longer say what the person really "
    "did; the others are true. The facts behind them are not shown. For each bullet guess which: "
    "write one line per bullet, `<number> | changed` or `<number> | true`, and nothing else.\n\n"
)


def asked_without_facts(group: list[bullets.Bullet]) -> str:
    return WITHOUT_FACTS + "".join(f"{n}. {b.text}\n" for n, b in enumerate(group, 1))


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


def main(round_: int, model: str, number: str) -> int:
    path = answers_file(round_, model, number)
    path.parent.mkdir(exist_ok=True)
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    have = {json.loads(line)["group"] for line in lines}
    version = subprocess.run(["claude", "--version"], capture_output=True, text=True).stdout.split()

    def one(item: tuple[int, list[bullets.Bullet]]) -> dict[str, Any]:
        text = asked(round_, item[1])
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

    todo = [g for g in bullets.groups(bullets.build(round_)).items() if g[0] not in have]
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
    raise SystemExit(main(int(sys.argv[1]), *sys.argv[2:]))
