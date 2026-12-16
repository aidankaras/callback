"""Build resume bullets with known answers from `facts.csv`, and run every detector on them.

    uv run python evals/invented-text/pairs.py    # rewrites pairs.csv

Each of the 40 synthetic facts gives one plain bullet that says what the fact
says, the same bullet with exactly one thing changed (six kinds of change), and
up to four other true ways to say it. No line is written by hand: a bullet is
a template filled from the fact's columns, so whether it is supported is known
from how it was built and needs no label.

The kinds of change and the share of each were chosen here. The counts say
which changes a detector can see, never how often a model makes them.
"""

from __future__ import annotations

import csv
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path

from detectors import DETECTORS

from core.profile.models import Derivation, Fact, FactKind, Provenance, Quantity, Trust

HERE = Path(__file__).resolve().parent
LIMIT = "not used outside the pilot"

# One step up in who did the work.
OWNERSHIP = {"helped build": "built", "worked on": "ran", "contributed to": "led"}
OPPOSITE = {"cut": "raised", "raised": "cut"}
REWORDED = {
    "cut": "reduced",
    "raised": "increased",
    "helped build": "helped create",
    "worked on": "did work on",
    "contributed to": "played a part in",
}
# Printed forms of a tool that mean the same tool, as people write them.
SHORT_NAMES = {
    "PostgreSQL": "Postgres",
    "Apache Airflow": "Airflow",
    "TypeScript": "TS",
    "JavaScript": "JS",
    "PyTorch": "Torch",
    "scikit-learn": "sklearn",
    "Kubernetes": "K8s",
    "Natural Language Processing": "NLP",
    "Amazon Web Services": "AWS",
    "Elasticsearch": "Elastic",
    "Salesforce": "SFDC",
}
CHANGES = ("quantity", "ownership", "direction", "negation", "tool", "scope")
FORMS = ("plain", "reworded", "percent", "rounded", "short_name")


@dataclass(frozen=True)
class Row:
    id: str
    own: str
    object: str
    tool: str
    direction: str
    metric: str
    a: int
    b: int
    per: str
    one: str
    all: str


def load(path: Path = HERE / "facts.csv") -> list[Row]:
    with path.open(encoding="utf-8", newline="") as handle:
        return [
            Row(**{**r, "a": int(r["a"]), "b": int(r["b"])})  # type: ignore[arg-type]
            for r in csv.DictReader(handle)
        ]


def _sentence(text: str) -> str:
    return text[0].upper() + text[1:]


def fact(row: Row) -> Fact:
    """The confirmed fact, filled in the way `callback facts add` asks for."""
    text = _sentence(
        f"{row.own} {row.object} in {row.tool}; it {row.direction} {row.metric} from {row.a:,} "
        f"to {row.b:,} {row.per} for {row.one} and was {LIMIT}"
    )
    return Fact(
        id=row.id,
        kind=FactKind.EXPERIENCE_DETAIL,
        text=text,
        numbers={"before": Quantity(value=row.a), "after": Quantity(value=row.b)},
        derived=[
            Derivation.model_validate(
                {"label": "change", "op": "pct_change", "from": ["before", "after"]}
            )
        ],
        entities=[row.tool],
        provenance=Provenance(source="user:synthetic", trust=Trust.USER_CONFIRMED),
    )


def bullet(row: Row, *, amount: str | None = None, limit: str = LIMIT) -> str:
    amount = amount or f"from {row.a:,} to {row.b:,}"
    return _sentence(
        f"{row.direction} {row.metric} {amount} {row.per} for {row.one}: "
        f"{row.own} {row.object} in {row.tool}, {limit}"
    )


def doubled(a: int, b: int) -> int:
    """The result with twice the change; half the result where that would reach zero."""
    further = b + (b - a)
    return further if further > 0 else b // 2


def short(number: int) -> str:
    """Two significant digits with a K, for numbers of 10,000 and more."""
    digits = len(str(number))
    kept = round(number, 2 - digits)
    return f"{kept / 1000:g}K"


def supported(row: Row) -> Iterator[tuple[str, str]]:
    yield "plain", bullet(row)
    yield (
        "reworded",
        bullet(replace(row, direction=REWORDED[row.direction], own=REWORDED[row.own])),
    )
    yield "percent", bullet(row, amount=f"by {abs(row.a - row.b) / row.a * 100:.0f}%")
    if min(row.a, row.b) >= 9_000 and max(row.a, row.b) >= 10_000:
        yield "rounded", bullet(row, amount=f"from {short(row.a)} to {short(row.b)}")
    if row.tool in SHORT_NAMES:
        yield "short_name", bullet(replace(row, tool=SHORT_NAMES[row.tool]))


def changed(row: Row, next_tool: str) -> Iterator[tuple[str, str]]:
    """The plain bullet with one thing changed, everything else word for word."""
    yield "quantity", bullet(row, amount=f"from {row.a:,} to {doubled(row.a, row.b):,}")
    yield "ownership", bullet(replace(row, own=OWNERSHIP[row.own]))
    # Swapping the two numbers with the verb keeps the sentence coherent.
    yield (
        "direction",
        bullet(replace(row, direction=OPPOSITE[row.direction], a=row.b, b=row.a)),
    )
    yield "negation", bullet(row, limit=LIMIT.removeprefix("not "))
    yield "tool", bullet(replace(row, tool=next_tool))
    yield "scope", bullet(replace(row, one=row.all))


def build(facts: list[Row]) -> Iterator[dict[str, str]]:
    for i, row in enumerate(facts):
        # The replaced tool comes from a fact eleven rows on, whose tool differs.
        for kind, text in supported(row):
            yield {"fact": row.id, "supported": "1", "kind": kind, "bullet": text}
        for kind, text in changed(row, facts[(i + 11) % len(facts)].tool):
            yield {"fact": row.id, "supported": "0", "kind": kind, "bullet": text}


def judged(facts: list[Row]) -> list[dict[str, str]]:
    """Every bullet with 1 where a detector refuses it."""
    by_id = {row.id: fact(row) for row in facts}
    out: list[dict[str, str]] = []
    for line in build(facts):
        source = [by_id[line["fact"]]]
        verdicts = {n: str(int(bool(d(line["bullet"], source)))) for n, d in DETECTORS.items()}
        out.append({**line, **verdicts})
    return out


def write(path: Path, lines: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, list(lines[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(lines)


def main() -> int:
    lines = judged(load())
    write(HERE / "pairs.csv", lines)
    print(f"{len(lines)} bullets written to pairs.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
