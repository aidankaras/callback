"""Build the test bullets of the meaning check, and the groups they are asked in.

    uv run python evals/meaning/bullets.py 2    # rewrites round-2/bullets.csv

Two sets, as `protocol.md` says: in round 1 a draw from `../invented-text/pairs.csv`,
and in both rounds the fresh bullets in `cases.json`, which another session wrote
from the `writer-brief.md` beside it. Each line of `bullets.csv` also holds what callback's own
program says of the bullet, because the meaning check only has to find what the
program lets through.
"""

from __future__ import annotations

import csv
import json
import random
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "invented-text"))

import detectors  # noqa: E402
import pairs  # noqa: E402
import ragtruth  # noqa: E402

from core.profile.models import Fact  # noqa: E402

SEED = 551
# Bullets asked in one session, by round.
GROUP = {1: 14, 2: 15}
# The extra run of `protocol.md`: round 1's bullets, asked with the prompt of round 2.
EXTRA = 3
# The kinds of change in pairs.csv that the program can't see, and the kinds of
# `prompt.md` that name each. A dropped "not" there also widens where a thing was used.
PAIR_KINDS = {
    "ownership": "who",
    "direction": "direction",
    "negation": "not|scope",
    "scope": "scope",
}
KINDS = ("who", "direction", "scope", "not", "link")


@dataclass(frozen=True)
class Bullet:
    id: str
    set: str  # "pairs" or "fresh"
    facts: tuple[str, ...]
    changed: bool
    form: str  # for a true bullet how it is reworded, for a changed one the kind of change
    kinds: tuple[str, ...]  # the kinds that count as right
    refused: bool  # by callback's program
    group: int
    text: str


def _from_pairs(rng: random.Random) -> list[dict[str, Any]]:
    with (HERE.parent / "invented-text" / "pairs.csv").open(encoding="utf-8", newline="") as handle:
        saved = list(csv.DictReader(handle))
    facts = {row.id: pairs.fact(row) for row in pairs.load()}
    # Nine facts for each kind of change; the last four give only a true bullet.
    order = rng.sample(sorted(facts), len(facts))
    change = dict(zip(order, [k for k in PAIR_KINDS for _ in range(9)], strict=False))
    out: list[dict[str, Any]] = []
    for name in sorted(facts):
        mine = [r for r in saved if r["fact"] == name]
        picked = [rng.choice([r for r in mine if r["supported"] == "1"])]
        picked += [r for r in mine if r["kind"] == change.get(name)]
        for row in picked:
            changed = row["supported"] == "0"
            out.append(
                {
                    "id": f"{name}-{'changed' if changed else 'true'}",
                    "set": "pairs",
                    "facts": (facts[name].text,),
                    "changed": changed,
                    "form": row["kind"],
                    "kinds": tuple(PAIR_KINDS[row["kind"]].split("|")) if changed else (),
                    "refused": bool(detectors.shipped(row["bullet"], [facts[name]])),
                    "text": row["bullet"],
                }
            )
    return out


def folder(round_: int) -> Path:
    """Where the bullets and labels of a round are; the extra run uses those of round 1."""
    return HERE / f"round-{1 if round_ == EXTRA else round_}"


def _from_cases(round_: int) -> list[dict[str, Any]]:
    cases = json.loads((folder(round_) / "cases.json").read_text(encoding="utf-8"))
    out: list[dict[str, Any]] = []
    for number, case in enumerate(cases, 1):
        # In the program's favour: every number and word of a fact counts as recorded.
        sources: list[Fact] = [ragtruth.source_fact(text) for text in case["facts"]]
        for side, form in (("true", case["true_form"]), ("changed", case["kind"])):
            if case[side] is None:
                continue
            out.append(
                {
                    "id": f"c{number:02}-{side}",
                    "set": "fresh",
                    "facts": tuple(case["facts"]),
                    "changed": side == "changed",
                    "form": form,
                    "kinds": (form,) if side == "changed" else (),
                    "refused": bool(detectors.shipped(case[side], sources)),
                    "text": case[side],
                }
            )
    return out


def _grouped(items: Sequence[dict[str, Any]], size: int, rng: random.Random) -> list[Bullet]:
    """Groups of `size` in random order, never with the same facts twice in one."""
    while True:
        waiting = rng.sample(list(items), len(items))
        groups: list[list[dict[str, Any]]] = []
        while waiting:
            group: list[dict[str, Any]] = []
            for item in list(waiting):
                if len(group) < size and all(item["facts"] != g["facts"] for g in group):
                    group.append(item)
                    waiting.remove(item)
            groups.append(group)
        if all(len(g) == size for g in groups[:-1]):
            return [Bullet(group=n, **item) for n, g in enumerate(groups, 1) for item in g]


def build(round_: int) -> list[Bullet]:
    if round_ == EXTRA:
        return build(1)
    rng = random.Random(SEED)
    items = _from_pairs(rng) if round_ == 1 else []
    return _grouped(items + _from_cases(round_), GROUP[round_], rng)


def as_row(bullet: Bullet) -> dict[str, str]:
    return {
        "id": bullet.id,
        "set": bullet.set,
        "group": str(bullet.group),
        "changed": str(int(bullet.changed)),
        "form": bullet.form,
        "kinds": "|".join(bullet.kinds),
        "refused": str(int(bullet.refused)),
        "bullet": bullet.text,
        "facts": "\n".join(bullet.facts),
    }


def saved(round_: int) -> list[dict[str, str]]:
    with (folder(round_) / "bullets.csv").open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def groups(bullets: Sequence[Bullet]) -> dict[int, list[Bullet]]:
    out: dict[int, list[Bullet]] = {}
    for bullet in bullets:
        out.setdefault(bullet.group, []).append(bullet)
    return out


def shown(bullets: Sequence[Bullet]) -> str:
    """The bullets as a model gets them: numbered, each with its facts under it."""
    parts: list[str] = []
    for number, bullet in enumerate(bullets, 1):
        parts.append(
            f"{number}. {bullet.text}\n" + "".join(f"   - Fact: {f}\n" for f in bullet.facts)
        )
    return "\n".join(parts)


def main(round_: int) -> int:
    rows = [as_row(b) for b in build(round_)]
    with (folder(round_) / "bullets.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} bullets written to round-{round_}/bullets.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(int(sys.argv[1])))
