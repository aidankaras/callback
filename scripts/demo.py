"""Build the worked example and check it says what the documentation says.

    uv run python scripts/demo.py           # prints three builds, exits 0 if they match
    uv run python scripts/demo.py --keep    # also keeps the data home and prints its path

It copies the synthetic persona (`evals/persona/home/`) into a temporary data
home, then builds three drafts against the persona's posting:

1. `docs/example/resume.yaml`, which carries one invented bullet and one
   unbacked skill. `docs/how-it-works.md` shows it refused, with grounding and
   claims failing and exactly three lines under "Fix first".
2. The same draft with every line naming Kubernetes removed. Nothing is
   flagged, and the grounding line says that meaning was not checked.
3. That second draft with its first bullet turned into a claim nobody
   confirmed, using only the number and tool its fact holds. It gets through,
   and the report lists it beside the fact for the candidate to read.

Every expected value below is the one `docs/how-it-works.md` prints or the README's picture
shows, and `tests/test_demo.py` checks that they still do, so the documents,
this script and the code cannot drift apart without a test failing. No
network, no model and no key: the build is the same `callback build` the
plugin runs.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# As `core.gates.GROUNDING_PASSED` words it, written out so that a change there is noticed.
GROUNDING_PASSED = "no unsupported number or name found; meaning not checked"
PERSONA = ROOT / "evals" / "persona" / "home"
DRAFT = ROOT / "docs" / "example" / "resume.yaml"
JOB = "acme-ml"
GATES = ("grounding", "claims", "roundtrip", "hidden", "skills", "lints", "style")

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
EXPECTED_FIX_FIRST = (
    "- grounding: entry 1 (Northwind Analytics), bullet 3: unresolved_number: "
    "'40%' is not derivable from the cited facts",
    "- grounding: entry 1 (Northwind Analytics), bullet 3: unknown_entity: "
    "'Kubernetes' (canonical form 'Kubernetes') appears in no cited fact",
    "- claims: skill 'Kubernetes' is backed by no confirmed fact",
)


TRUE_BULLET = "Cut the review queue to 300 items using Python"
FALSE_BULLET = "Led 300 engineers using Python"
# What the report prints about it: the claim, and the fact it was drawn from.
EXPECTED_READ = (
    f"- entry 1 (Northwind Analytics), bullet 1: {FALSE_BULLET}",
    f"  - fact: {TRUE_BULLET}",
)


def shown(text: str, home: Path) -> str:
    """`text` with the temporary data home written as the default one, `~/.callback`.

    Paths under it get forward slashes too, so the transcript reads the same on
    Linux and Windows. `docs/images/demo.svg` is drawn from this transcript and
    `tests/test_demo.py` compares the two, which needs it to be one text on
    every machine.
    """
    lines: list[str] = []
    for line in text.splitlines(keepends=True):
        if str(home) in line:
            line = line.replace(str(home), "~/.callback").replace("\\", "/")
        lines.append(line)
    return "".join(lines)


def build(home: Path, draft: Path) -> tuple[int, dict[str, str], str]:
    """Run `callback build` on `draft`; its exit code, each gate's verdict, and stdout."""
    result = subprocess.run(
        [sys.executable, "-m", "core.cli", "build", str(draft), "--job", JOB],
        cwd=ROOT,
        env={**os.environ, "CALLBACK_HOME": str(home)},
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode == 3:
        sys.exit(f"the build could not run:\n{result.stdout}{result.stderr}")
    verdicts: dict[str, str] = {}
    for line in result.stdout.splitlines():
        gate, _, verdict = line.strip().partition(" ")
        if gate in GATES:
            verdicts[gate] = verdict.strip()
    return result.returncode, verdicts, shown(result.stdout, home)


def fix_first(home: Path) -> tuple[str, ...]:
    """The lines under "## Fix first" in the draft's report; none when it has no such section."""
    report = (home / "outputs" / JOB / "draft" / "report.md").read_text(encoding="utf-8")
    if "## Fix first" not in report:
        return ()
    section = report.split("## Fix first", 1)[1].split("\n## ", 1)[0]
    return tuple(line for line in section.splitlines() if line.startswith("- "))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--keep", action="store_true", help="keep the temporary data home")
    args = parser.parse_args(argv)

    # Resolved, so that the home passed in and the paths `callback` prints are
    # spelled alike: Windows runners have an 8.3 short temp path, and macOS a
    # symlinked /var, which `shown` would otherwise fail to replace.
    scratch = Path(tempfile.mkdtemp(prefix="callback-demo-")).resolve()
    home = scratch / "home"
    shutil.copytree(PERSONA, home)
    problems: list[str] = []
    try:
        code, verdicts, out = build(home, DRAFT)
        print(f"$ callback build {DRAFT.relative_to(ROOT).as_posix()} --job {JOB}")
        print(out, end="")
        found = fix_first(home)
        print("\nFix first:\n" + "\n".join(found) + "\n")
        if code != 2:
            problems.append(f"draft with the invented bullet: exit {code}, documented as 2 (fail)")
        if verdicts != EXPECTED_FAIL:
            problems.append(f"draft with the invented bullet: gates {verdicts}")
        if found != EXPECTED_FIX_FIRST:
            problems.append(f"draft with the invented bullet: Fix first {found}")

        clean = scratch / "resume-clean.yaml"
        kept = [
            ln for ln in DRAFT.read_text(encoding="utf-8").splitlines() if "Kubernetes" not in ln
        ]
        clean.write_text("\n".join(kept) + "\n", encoding="utf-8")
        code, verdicts, out = build(home, clean)
        print("$ callback build resume-clean.yaml --job acme-ml   # Kubernetes lines removed")
        print(out, end="")
        if code != 0 or verdicts != EXPECTED_PASS:
            problems.append(f"draft without them: exit {code}, gates {verdicts}")

        slips = scratch / "resume-slips.yaml"
        slips.write_text(
            clean.read_text(encoding="utf-8").replace(TRUE_BULLET, FALSE_BULLET), encoding="utf-8"
        )
        code, verdicts, out = build(home, slips)
        print(
            "\n$ callback build resume-slips.yaml --job acme-ml   "
            "# bullet 1 now claims something else"
        )
        print("\n".join(out.splitlines()[:2]))
        report = (home / "outputs" / JOB / "draft" / "report.md").read_text(encoding="utf-8")
        read = tuple(x for x in report.splitlines() if x in EXPECTED_READ)
        print("\nRead these yourself:\n" + "\n".join(read))
        if code != 0 or verdicts != EXPECTED_PASS:
            problems.append(f"draft that says something else: exit {code}, gates {verdicts}")
        if not out.startswith("NOTHING FLAGGED  "):
            problems.append(f"draft that says something else: headed {out.splitlines()[0]!r}")
        if read != EXPECTED_READ:
            problems.append(f"draft that says something else: the report lists {read}")
    finally:
        if args.keep:
            print(f"\ndata home kept at {home}")
        else:
            shutil.rmtree(scratch, ignore_errors=True)

    if problems:
        print("\nNOT AS DOCUMENTED:", *problems, sep="\n- ", file=sys.stderr)
        return 1
    print("\nas documented: one refused, one true one let through, one false one let through")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
