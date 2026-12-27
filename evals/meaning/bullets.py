"""Build the test bullets of the meaning check, and the groups they are asked in.

    uv run python evals/meaning/bullets.py 2    # rewrites round-2/bullets.csv

Two sets, as `protocol.md` says: in round 1 a draw from `../invented-text/pairs.csv`,
and in both rounds the fresh bullets in `cases.json`, which another session wrote
from the `writer-brief.md` beside it. The set on partial contributions (`partial/`, 4 on
the command line) puts its own lines among true ones of both rounds, and `partial/fragments/`
(8) is that set with every fact rewritten by `fragments.py`. Each line of
`bullets.csv` also holds what callback's own program says of the bullet, because the
meaning check only has to find what the program lets through.
"""

from __future__ import annotations

import csv
import json
import random
import sys
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "invented-text"))

import detectors  # noqa: E402
import fragments  # noqa: E402
import pairs  # noqa: E402
import ragtruth  # noqa: E402

from core.meaning import numbered  # noqa: E402
from core.profile.models import Fact  # noqa: E402

SEED = 551
# Bullets asked in one session, by round.
GROUP = {1: 14, 2: 15}
# The extra run of `protocol.md`: round 1's bullets, asked with the prompt of round 2.
EXTRA = 3
# The set on partial contributions, and what one group of it holds of each sort of line.
PARTIAL = 4
OVERSTATED, FAITHFUL, ORDINARY = 4, 4, 7
# Its extra run: each overstated line alone in the six lines of `partial/example.json`, and the
# example's own overstated line in the groups of the set.
ALONE, EXAMPLE = 5, 6
# The six lines as they stand, asked again and again.
REPEAT, TRIES = 7, 12
# The set again with every fact as a resume fragment, in its groups and alone.
FRAGMENTS, FRAGMENTS_ALONE = 8, 9
# The six lines again: the overstated one's fact as a sentence, then all six facts.
OWN_SENTENCE, ALL_SENTENCES = 10, 11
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
    set: str  # "pairs", "fresh", "partial", "ordinary" or "example"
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
    if round_ in (FRAGMENTS, FRAGMENTS_ALONE):
        return HERE / "partial" / "fragments"
    if round_ in (PARTIAL, ALONE, EXAMPLE, REPEAT, OWN_SENTENCE, ALL_SENTENCES):
        return HERE / "partial"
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


def _ordinary() -> list[dict[str, Any]]:
    """The true fresh bullets of rounds 1 and 2 that the labeller called true as well."""
    out: list[dict[str, Any]] = []
    for round_ in (1, 2):
        with (folder(round_) / "labels.csv").open(encoding="utf-8", newline="") as handle:
            agreed = {row["id"] for row in csv.DictReader(handle) if row["changed"] == "0"}
        out += [
            {**item, "id": f"r{round_}-{item['id']}", "set": "ordinary"}
            for item in _from_cases(round_)
            if not item["changed"] and item["id"] in agreed
        ]
    return out


def _partial() -> list[Bullet]:
    """Each group holds overstated lines, faithful ones of other facts, and ordinary ones."""
    rng = random.Random(SEED)
    cases = json.loads((folder(PARTIAL) / "cases.json").read_text(encoding="utf-8"))
    sides: dict[str, list[dict[str, Any]]] = {"true": [], "changed": []}
    order = rng.sample(list(enumerate(cases, 1)), len(cases))
    for number, case in order:
        sources: list[Fact] = [ragtruth.source_fact(text) for text in case["facts"]]
        for side, items in sides.items():
            items.append(
                {
                    "id": f"p{number:02}-{side}",
                    "set": "partial",
                    "facts": tuple(case["facts"]),
                    "changed": side == "changed",
                    "form": case["form"],
                    # A part told as the whole is a larger part and a wider scope at once.
                    "kinds": ("who", "scope") if side == "changed" else (),
                    "refused": bool(detectors.shipped(case[side], sources)),
                    "text": case[side],
                }
            )
    count = len(cases) // OVERSTATED
    # Moved on by one group, so that no group has both lines of a fact.
    faithful = sides["true"][FAITHFUL:] + sides["true"][:FAITHFUL]
    ordinary = rng.sample(_ordinary(), count * ORDINARY)
    out: list[Bullet] = []
    for n in range(count):
        members = sides["changed"][n * OVERSTATED : (n + 1) * OVERSTATED]
        members += faithful[n * FAITHFUL : (n + 1) * FAITHFUL]
        members += ordinary[n * ORDINARY : (n + 1) * ORDINARY]
        out += [Bullet(group=n + 1, **item) for item in rng.sample(members, len(members))]
    return out


def _example() -> list[Bullet]:
    lines = json.loads((folder(PARTIAL) / "example.json").read_text(encoding="utf-8"))
    return [
        Bullet(
            id=f"example-{number}",
            set="example",
            facts=tuple(line["facts"]),
            changed=line["changed"],
            form="helped" if line["changed"] else "copied",
            kinds=("who", "scope") if line["changed"] else (),
            refused=bool(
                detectors.shipped(line["text"], [ragtruth.source_fact(f) for f in line["facts"]])
            ),
            group=0,
            text=line["text"],
        )
        for number, line in enumerate(lines, 1)
    ]


def _reworded(bullet: Bullet, facts: Sequence[str]) -> Bullet:
    """The same line over the same facts in another style; the program reads the new ones."""
    sources: list[Fact] = [ragtruth.source_fact(text) for text in facts]
    refused = bool(detectors.shipped(bullet.text, sources))
    return replace(bullet, facts=tuple(facts), refused=refused)


def _fragments() -> list[Bullet]:
    """The set in the same groups and order, the ordinary lines' facts rewritten too."""
    return [_reworded(b, [fragments.fragment(f) for f in b.facts]) for b in _partial()]


def _example_in_sentences(every: bool) -> list[Bullet]:
    return [
        _reworded(b, [fragments.sentence(f) for f in b.facts]) if every or b.changed else b
        for b in _example()
    ]


def _alone(of: Sequence[Bullet]) -> list[Bullet]:
    """Each overstated line in the place of the example's, above the example's other five."""
    lines = sorted((b for b in of if b.set == "partial" and b.changed), key=lambda b: b.id)
    return [
        replace(member, group=n)
        for n, line in enumerate(lines, 1)
        for member in (line, *_example()[1:])
    ]


def _with_example() -> list[Bullet]:
    """The groups of the set, each with the example's line for its first overstated one."""
    out: list[Bullet] = []
    for n, members in groups(_partial()).items():
        at = next(i for i, b in enumerate(members) if b.changed)
        out += [*members[:at], replace(_example()[0], group=n), *members[at + 1 :]]
    return out


def build(round_: int) -> list[Bullet]:
    if round_ == EXTRA:
        return build(1)
    if round_ == PARTIAL:
        return _partial()
    if round_ == ALONE:
        return _alone(_partial())
    if round_ == EXAMPLE:
        return _with_example()
    if round_ == FRAGMENTS:
        return _fragments()
    if round_ == FRAGMENTS_ALONE:
        return _alone(_fragments())
    if round_ in (REPEAT, OWN_SENTENCE, ALL_SENTENCES):
        six = _example() if round_ == REPEAT else _example_in_sentences(round_ == ALL_SENTENCES)
        return [replace(b, group=n) for n in range(1, TRIES + 1) for b in six]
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
    return numbered([(b.text, b.facts) for b in bullets])


def main(round_: int) -> int:
    rows = [as_row(b) for b in build(round_)]
    with (folder(round_) / "bullets.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} bullets written to {folder(round_).name}/bullets.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(int(sys.argv[1])))
