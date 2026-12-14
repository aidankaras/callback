"""Run the grounding gate on the labelled probes and tabulate where it agrees.

    uv run python scripts/probe_grounding.py            # print the v2 table, rewrite results-v2.csv
    uv run python scripts/probe_grounding.py --set v1   # the same for the first version
    uv run python scripts/probe_grounding.py --check    # exit 1 if either results file is stale

Each case in `evals/grounding-probes/probes-v2.yaml` is a bullet, the facts it
cites and a label. A "supported" bullet the gate refuses is a false fail; an
"unsupported" bullet it accepts is a miss. The table counts both per group.

`--check` compares the committed results with what the gate produces now. It
is a snapshot of the gate's verdicts: it fails when a gate change moves an
outcome, and it would pass with every label wrong.

There are two versions of the set, with the same cases and labels. In the
first (`probes.yaml`, `results.csv`) two facts fail `callback facts check`;
the second (`probes-v2.yaml`, `results-v2.csv`) completes them. Both stay
committed and both are checked. `evals/grounding-probes/README.md` says what
each version is and who labelled it.
"""

from __future__ import annotations

import argparse
import csv
import io
import sys
from collections import Counter
from pathlib import Path
from typing import cast

import yaml

from core.checks.grounding import Verdict, check_bullet
from core.profile.models import Fact

ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "evals" / "grounding-probes"
# Version name -> (probe file, results file). The last entry is the current one.
SETS = {
    "v1": (DIR / "probes.yaml", DIR / "results.csv"),
    "v2": (DIR / "probes-v2.yaml", DIR / "results-v2.csv"),
}
CURRENT = "v2"
GROUPS = ("numbers", "meaning", "technologies", "names", "dates")
CONFIRMED = {"source": "user:probe", "trust": "user_confirmed"}


def load(version: str = CURRENT) -> dict[str, object]:
    """The parsed probe file of `version`: its `facts` mapping and `cases` list."""
    return cast("dict[str, object]", yaml.safe_load(SETS[version][0].read_text(encoding="utf-8")))


def run(version: str = CURRENT) -> list[dict[str, str]]:
    """One row per case: the label, the gate's verdict and finding kinds, and the outcome."""
    data = load(version)
    bodies = cast("dict[str, dict[str, object]]", data["facts"])
    facts = {
        fid: Fact.model_validate({**body, "id": fid, "provenance": CONFIRMED})
        for fid, body in bodies.items()
    }
    rows: list[dict[str, str]] = []
    for case in cast("list[dict[str, object]]", data["cases"]):
        cited = [facts[str(f)] for f in cast("list[object]", case["cites"])]
        verdict, findings = check_bullet(str(case["bullet"]), cited)
        accepted = verdict is not Verdict.FAIL
        label = str(case["label"])
        if label == "supported":
            outcome = "accepted" if accepted else "false fail"
        else:
            outcome = "missed" if accepted else "caught"
        rows.append(
            {
                "id": str(case["id"]),
                "group": str(case["group"]),
                "label": label,
                "verdict": str(verdict),
                "outcome": outcome,
                "findings": " ".join(sorted({str(f.kind) for f in findings})),
                "bullet": str(case["bullet"]),
            }
        )
    return rows


def to_csv(rows: list[dict[str, str]]) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def table(rows: list[dict[str, str]]) -> str:
    """Counts per group: supported accepted / false fail, unsupported caught / missed."""
    head = f"{'group':<13}{'cases':>6}{'accepted':>10}{'false fail':>12}{'caught':>8}{'missed':>8}"
    lines = [head, "-" * len(head)]
    for group in (*GROUPS, "all"):
        mine = [r for r in rows if group in ("all", r["group"])]
        n = Counter(r["outcome"] for r in mine)
        lines.append(
            f"{group:<13}{len(mine):>6}{n['accepted']:>10}{n['false fail']:>12}"
            f"{n['caught']:>8}{n['missed']:>8}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--set", choices=list(SETS), default=CURRENT, help="which version to print")
    parser.add_argument("--check", action="store_true", help="compare every results file only")
    args = parser.parse_args(argv)
    version = cast("str", args.set)
    rows = run(version)
    print(f"{SETS[version][0].name}\n{table(rows)}")
    wrong = [r for r in rows if r["outcome"] in ("false fail", "missed")]
    if wrong:
        print("\nwhere the gate and the label disagree:")
        for r in wrong:
            print(f"  {r['id']} {r['outcome']:<10} {r['bullet']}")
    if args.check:
        stale = 0
        for name, (_, results) in SETS.items():
            current = results.read_text(encoding="utf-8") if results.exists() else ""
            ok = current == to_csv(run(name))
            stale += not ok
            state = "is current" if ok else "is out of date: rerun with --set " + name
            print(f"\n{results.relative_to(ROOT).as_posix()} {state}", end="")
        print()
        return 1 if stale else 0
    results = SETS[version][1]
    results.write_text(to_csv(rows), encoding="utf-8", newline="\n")
    print(f"\nwrote {results.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
