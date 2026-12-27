"""Run the worked example and check it says what the documentation says.

    uv run python scripts/demo.py           # prints the run and, on stderr, whether it matches
    uv run python scripts/demo.py --keep    # also keeps the data home and prints its path

A made-up person, Dana Vex, goes through callback in a temporary data home:

1. The facts drafted from their resume (`docs/example/facts.yaml`) are added and then
   confirmed. The answers a person would type come from this script.
2. A copy of `docs/example/resume.yaml`, which carries one invented bullet and one unbacked
   skill, is built and refused, with exactly three lines under "Fix first".
3. The same draft without the lines naming Kubernetes is built, and nothing is flagged,
   though its first bullet says more than its fact: "Migrated" for "Helped with".
4. The second reader, a Claude session, names that bullet. Its answer is a real one, saved in
   `docs/example/read-again.json`; the program takes it only for exactly these lines and facts.
   It doesn't always see this change: `docs/example/read-again-tries.json` has more tries.
5. The bullet goes back to what the fact says, the resume is built and read again, and the
   finished PDF and its report are copied out.

Long lines are wrapped, long output is cut where "[...]" stands, and temporary folders are
written as `~/.callback` and `~/Documents`. Three things in it are this script's own: the notes
after `#`, the headings "Bullet 3 of the draft" and "Bullet 1 of the draft, and its fact" with the
lines under them, and "Fix first" above lines from the report. Everything else is what the program
printed. The
recording in the README is drawn from this output by `scripts/demo_svg.py`, and
`tests/test_demo.py` checks that the documents and the recording still show it. No network,
no model and no key.

    uv run python scripts/demo.py --ask claude-sonnet-5-6

asks that model again, through Claude Code, and saves both answers whatever they say. That is needed
only when the example's lines, its facts or the prompt change.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
from collections.abc import Iterator
from pathlib import Path

from core import meaning
from core.factscmd import confirm

ROOT = Path(__file__).resolve().parent.parent
# As `core.gates.GROUNDING_PASSED` words it, written out so that a change there is noticed.
GROUNDING_PASSED = "no unsupported number or name found; meaning not checked"
EXAMPLE = ROOT / "docs" / "example"
FACTS = EXAMPLE / "facts.yaml"
DRAFT = EXAMPLE / "resume.yaml"
ANSWERS = EXAMPLE / "read-again.json"
JOB = "acme-ml"
GATES = ("grounding", "claims", "roundtrip", "hidden", "skills", "lints", "style")
COLUMNS = 96
CUT = "[...]"

# What `docs/how-it-works.md` shows for the draft with the invented bullet.
EXPECTED_FAIL = {
    "grounding": "fail",
    "claims": "fail",
    "roundtrip": "pass",
    "hidden": "pass",
    "skills": "warn",
    "lints": "pass",
    "style": "pass",
}
# What both other drafts show. Plain "pass" for grounding would be a mismatch.
EXPECTED_PASS = {**dict.fromkeys(GATES, "pass"), "grounding": GROUNDING_PASSED}
INVENTED_BULLET = "Cut reporting costs 40% by moving the jobs to Kubernetes"
EXPECTED_FIX_FIRST = (
    "- grounding: entry 1 (Northwind Analytics), bullet 3: unresolved_number: "
    "'40%' is not derivable from the cited facts",
    "- grounding: entry 1 (Northwind Analytics), bullet 3: unknown_entity: "
    "'Kubernetes' (canonical form 'Kubernetes') appears in no cited fact",
    "- claims: skill 'Kubernetes' is backed by no confirmed fact",
)

FACT = (
    "Helped with the migration of 14 reporting jobs from cron to Airflow, moving 5 of them myself"
)
# Says more than the fact, with the fact's own number and tool, so no gate objects.
GROWN_BULLET = "Migrated 14 reporting jobs from cron to Airflow"
TRUE_BULLET = "Helped migrate 14 reporting jobs from cron to Airflow, moving 5 of them"


class Person:
    """Answers the review with "y", as someone whose facts are all right would type it."""

    def __init__(self) -> None:
        self.screen = io.StringIO()

    def write(self, s: str, /) -> int:
        return self.screen.write(s)

    def readline(self, size: int = -1, /) -> str:
        self.screen.write("y\n")
        return "y\n"

    def flush(self) -> None: ...

    def close(self) -> None: ...


def shown(text: str, scratch: Path) -> str:
    """`text` with the temporary folders written as `~/.callback` and `~/Documents`, and with
    forward slashes in those lines, so that it is one text on every system."""
    lines: list[str] = []
    for line in text.splitlines(keepends=True):
        if str(scratch) in line:
            line = (
                line.replace(str(scratch), "~").replace("\\", "/").replace("~/home", "~/.callback")
            )
        lines.append(line)
    return "".join(lines)


def show(text: str) -> None:
    """Print `text` with long lines wrapped at `COLUMNS`."""
    for line in text.splitlines():
        indent = " " * (len(line) - len(line.lstrip()) + 2)
        wrapped = textwrap.wrap(
            line,
            COLUMNS,
            subsequent_indent=indent,
            break_long_words=False,
            break_on_hyphens=False,
        )
        print("\n".join(wrapped))


@contextlib.contextmanager
def data_home(home: Path) -> Iterator[None]:
    """`CALLBACK_HOME` set to `home` for this process and the commands it starts."""
    before = os.environ.get("CALLBACK_HOME")
    os.environ["CALLBACK_HOME"] = str(home)
    try:
        yield
    finally:
        if before is None:
            del os.environ["CALLBACK_HOME"]
        else:
            os.environ["CALLBACK_HOME"] = before


def callback(scratch: Path, *args: str) -> tuple[int, str]:
    """Run a callback command; its exit code and what it printed."""
    result = subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "core.cli", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if result.returncode == 3:
        sys.exit(f"`callback {args[0]}` could not run:\n{result.stdout}{result.stderr}")
    return result.returncode, shown(result.stdout, scratch)


def review(scratch: Path) -> str:
    """Add the drafted facts and confirm them all; the review as the person saw it."""
    code, out = callback(scratch, "facts", "add", str(FACTS))
    if code != 0:
        sys.exit(f"the example's facts were refused:\n{out}")
    person = Person()
    confirm([], open_tty=lambda: person)
    return person.screen.getvalue()


def build(scratch: Path, draft: Path) -> tuple[int, dict[str, str], str]:
    """Run `callback build` on `draft`; its exit code, each gate's verdict, and stdout."""
    code, out = callback(scratch, "build", str(draft), "--job", JOB)
    verdicts: dict[str, str] = {}
    for line in out.splitlines():
        gate, _, verdict = line.strip().partition(" ")
        if gate in GATES:
            verdicts[gate] = verdict.strip()
    return code, verdicts, out


def report_of(scratch: Path) -> str:
    return (scratch / "home" / "outputs" / JOB / "draft" / "report.md").read_text(encoding="utf-8")


def fix_first(scratch: Path) -> tuple[str, ...]:
    """The lines under "## Fix first" in the draft's report; none when it has no such section."""
    report = report_of(scratch)
    if "## Fix first" not in report:
        return ()
    section = report.split("## Fix first", 1)[1].split("\n## ", 1)[0]
    return tuple(line for line in section.splitlines() if line.startswith("- "))


def answer_of(model: str, text: str) -> str:
    """What `model` answers to `text` in a Claude Code session with no tools and no settings,
    asked the way the second reader was measured (`evals/meaning/run.py`)."""
    sys.path.insert(0, str(ROOT / "evals" / "meaning"))
    try:
        measured = importlib.import_module("run")
    finally:
        sys.path.pop(0)
    return measured.ask(model, text)["result"]


def reading(scratch: Path, version: str, ask: str | None) -> tuple[str, str]:
    """Hand in the saved answer about the draft just built; the command, and its output.
    With `ask`, that model is asked first and its answer saved."""
    asked = meaning.ask(JOB)
    saved = json.loads(ANSWERS.read_text(encoding="utf-8")) if ANSWERS.exists() else {}
    if ask is not None:
        saved[version] = {"model": ask, "asked_id": asked.id, "answer": answer_of(ask, asked.text)}
        text = json.dumps(saved, indent=2, ensure_ascii=False) + "\n"
        ANSWERS.write_text(text, encoding="utf-8", newline="\n")
    given = saved[version]
    if given["asked_id"] != asked.id:
        sys.exit(
            f"{ANSWERS.name}, {version}: the answer is about other lines, facts or another prompt "
            f"than there are now. Run scripts/demo.py --ask {given['model']}"
        )
    answer = scratch / "answer.txt"
    answer.write_text(given["answer"], encoding="utf-8")
    options = ("--asked-id", asked.id, "--model", given["model"])
    command = f"$ callback read-again {JOB} --answer answer.txt {' '.join(options)}"
    handed_in = ("--answer", str(answer), *options)
    return command, callback(scratch, "read-again", JOB, *handed_in)[1]


def run(scratch: Path, ask: str | None, pdf: Path | None) -> list[str]:
    """Print the five steps; what differs from the documentation."""
    problems: list[str] = []

    def expect(what: str, found: object, documented: object) -> None:
        if found != documented:
            problems.append(f"{what}: {found}, documented as {documented}")

    parts = review(scratch).split("\n--- ")
    print("$ callback facts confirm")
    show("\n--- ".join([parts[0], parts[2]]))
    print(f"\n{CUT}")

    # One file, changed between the builds, as in a real session.
    draft, document = DRAFT.read_text(encoding="utf-8"), scratch / "resume.yaml"
    document.write_text(draft, encoding="utf-8")
    code, verdicts, out = build(scratch, document)
    print(f"\n$ callback build resume.yaml --job {JOB}")
    show(out)
    show(f"\nBullet 3 of the draft:\n  {INVENTED_BULLET}")
    found = fix_first(scratch)
    show("\nFix first:\n" + "\n".join(found))
    expect("the first draft holds the invented bullet", INVENTED_BULLET in draft, True)
    expect("the first draft, exit code", code, 2)
    expect("the first draft, gates", verdicts, EXPECTED_FAIL)
    expect("the first draft, Fix first", found, EXPECTED_FIX_FIRST)

    kept = "\n".join(line for line in draft.splitlines() if "Kubernetes" not in line) + "\n"
    document.write_text(kept, encoding="utf-8")
    code, verdicts, out = build(scratch, document)
    print(f"\n$ callback build resume.yaml --job {JOB}   # the lines naming Kubernetes removed")
    show(out)
    show(f"\nBullet 1 of the draft, and its fact:\n  {GROWN_BULLET}\n  {FACT}")
    listed = f"bullet 1: {GROWN_BULLET}\n  - fact: {FACT}\n" in report_of(scratch)
    expect("the report shows the grown bullet beside its fact", listed, True)
    expect("the second draft, exit code", code, 0)
    expect("the second draft, gates", verdicts, EXPECTED_PASS)

    command, out = reading(scratch, "second draft", ask)
    print(f"\n{command}")
    show(out)
    named = [x.strip() for x in out.splitlines() if x.startswith("  - ")]
    expect("how many lines the second reader names", len(named), 1)
    expect("it names bullet 1", "Northwind Analytics, line 1:" in "".join(named), True)

    document.write_text(kept.replace(GROWN_BULLET, TRUE_BULLET), encoding="utf-8")
    code, verdicts, _ = build(scratch, document)
    expect("the last draft, exit code", code, 0)
    expect("the last draft, gates", verdicts, EXPECTED_PASS)
    reading(scratch, "last draft", ask)
    documents = scratch / "Documents"
    documents.mkdir()
    _, out = callback(scratch, "copy", JOB, "--to", str(documents))
    print(f"\n$ callback copy {JOB}   # bullet 1 put right, built and read again")
    show(out.split("\nEACH LINE, BESIDE ITS FACT")[0].rstrip())
    print(f"\n{CUT}")
    (finished,) = documents.glob("*.pdf")
    if pdf is not None:
        shutil.copyfile(finished, pdf)
    return problems


def main(argv: list[str] | None = None, *, pdf: Path | None = None) -> int:
    """Run the example. With `pdf`, the finished resume is also saved there."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--keep", action="store_true", help="keep the temporary data home")
    parser.add_argument("--ask", metavar="MODEL", help="ask MODEL again and save its answers")
    args = parser.parse_args(argv)

    # Resolved, so that the paths passed in and the paths `callback` prints are
    # spelled alike: Windows runners have an 8.3 short temp path, and macOS a
    # symlinked /var, which `shown` would otherwise fail to replace.
    scratch = Path(tempfile.mkdtemp(prefix="callback-demo-")).resolve()
    try:
        with data_home(scratch / "home"):
            problems = run(scratch, args.ask, pdf)
    finally:
        if args.keep:
            print(f"\ndata home kept at {scratch / 'home'}")
        else:
            shutil.rmtree(scratch, ignore_errors=True)

    if problems:
        print("\nNOT AS DOCUMENTED:", *problems, sep="\n- ", file=sys.stderr)
        return 1
    print("\nas documented", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
