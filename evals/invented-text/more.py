"""More false bullets from the same 40 facts: what the extra rules let in, and other wordings.

    uv run python evals/invented-text/more.py    # rewrites more.csv

`pairs.py` shows which true bullets the rules for rounding, worked-out figures and short names save.
The first part here is the other side: false bullets that are close enough to a true figure or name
that those rules might wave them through. The second part says each change of meaning in six
wordings, four ordinary ones and two that use a phrase from the check's own list of claim words.

Every bullet claims something its fact does not say, by construction. The rules are in
`protocol.md`, under the addition of 2026-12-15, and were committed before any detector ran on
these bullets.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import replace

from detectors import DETECTORS
from pairs import HERE, LIMIT, OPPOSITE, SHORT_NAMES, Row, bullet, fact, load, short, write

# The short name of a related tool, standing where the fact's own tool should.
WRONG_SHORT = {
    "PostgreSQL": "MySQL",
    "Apache Airflow": "Luigi",
    "TypeScript": "JS",
    "JavaScript": "TS",
    "PyTorch": "TF",
    "scikit-learn": "TF",
    "Kubernetes": "Docker",
    "Natural Language Processing": "ML",
    "Amazon Web Services": "GCP",
    "Elasticsearch": "Spark",
    "Salesforce": "SAP",
}
NEAR = (
    "percent_one_up",
    "percent_wrong_base",
    "percent_direction",
    "percent_reused",
    "rounded_one_up",
    "figure_off",
    "short_name_wrong",
)

# (wording, whether a phrase on the check's list of claim words stands in it)
OWNERSHIP = (
    ("ran", False),
    ("owned", False),
    ("managed", False),
    ("directed", False),
    ("was the sole developer of", True),
    ("led a team on", True),
)
UP = (
    ("raised", False),
    ("increased", False),
    ("grew", False),
    ("expanded", False),
    ("doubled", True),
    ("tripled", True),
)
DOWN = (
    ("cut", False),
    ("reduced", False),
    ("lowered", False),
    ("shrank", False),
    ("halved", True),
    ("cut by thousands", True),
)
LIMITS = (
    ("used outside the pilot", False),
    ("widely used after the pilot", False),
    ("adopted beyond the pilot", False),
    ("still in daily use", False),
    ("used by thousands outside the pilot", True),
    ("recommended for use outside the pilot", True),
)
SCOPES = (
    ("every site", False),
    ("the whole company", False),
    ("all locations", False),
    ("the entire region", False),
    ("dozens of sites", True),
    ("hundreds of sites", True),
)
MEANINGS = ("ownership", "direction", "negation", "scope")


def percent(row: Row) -> int:
    return round(abs(row.a - row.b) / row.a * 100)


def near(row: Row) -> Iterator[tuple[str, str]]:
    """False bullets beside a true rounded figure, percentage or short name."""
    true = percent(row)
    yield "percent_one_up", bullet(row, amount=f"by {true + 1}%")
    yield "percent_wrong_base", bullet(row, amount=f"by {abs(row.a - row.b) / row.b * 100:.0f}%")
    yield (
        "percent_direction",
        bullet(replace(row, direction=OPPOSITE[row.direction]), amount=f"by {true}%"),
    )
    yield (
        "percent_reused",
        bullet(row, amount=f"from {row.a:,} to {row.b:,} and staff turnover by {true}%"),
    )
    if min(row.a, row.b) >= 9_000 and max(row.a, row.b) >= 10_000:
        better = 1 if row.b > row.a else -1
        after = float(short(row.b).removesuffix("K"))
        step = 1 if row.b >= 10_000 else 0.1
        wrong = f"{round(after + better * step, 1):g}K"
        yield "rounded_one_up", bullet(row, amount=f"from {short(row.a)} to {wrong}")
    if row.b >= 1_000:
        better = 1 if row.b > row.a else -1
        off = row.b + better * max(1, math.floor(row.b * 0.004))
        yield "figure_off", bullet(row, amount=f"from {row.a:,} to {off:,}")
    if row.tool in SHORT_NAMES:
        yield "short_name_wrong", bullet(replace(row, tool=WRONG_SHORT[row.tool]))


def wordings(row: Row) -> Iterator[tuple[str, bool, str]]:
    """Each change of meaning in six wordings."""
    for words, listed in OWNERSHIP:
        yield "ownership", listed, bullet(replace(row, own=words))
    for words, listed in UP if row.direction == "cut" else DOWN:
        # The numbers trade places so that the sentence stays coherent.
        yield "direction", listed, bullet(replace(row, direction=words, a=row.b, b=row.a))
    for words, listed in LIMITS:
        yield "negation", listed, bullet(row, limit=words)
    for words, listed in SCOPES:
        yield "scope", listed, bullet(replace(row, one=words))


def build(facts: list[Row]) -> Iterator[dict[str, str]]:
    for row in facts:
        for kind, text in near(row):
            yield {"fact": row.id, "part": "near", "kind": kind, "bullet": text}
        for kind, listed, text in wordings(row):
            part = "listed" if listed else "ordinary"
            yield {"fact": row.id, "part": part, "kind": kind, "bullet": text}


def judged(facts: list[Row]) -> list[dict[str, str]]:
    by_id = {row.id: fact(row) for row in facts}
    out: list[dict[str, str]] = []
    for line in build(facts):
        source = [by_id[line["fact"]]]
        verdicts = {n: str(int(bool(d(line["bullet"], source)))) for n, d in DETECTORS.items()}
        out.append({**line, **verdicts})
    return out


def main() -> int:
    assert LIMIT.startswith("not ")
    lines = judged(load())
    write(HERE / "more.csv", lines)
    print(f"{len(lines)} false bullets written to more.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
