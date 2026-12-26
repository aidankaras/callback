"""Sentences caught, answers blocked, and whether the flags stand on a marked passage.

`callback build` refuses a whole draft when one sentence fails, so a draft can be blocked for the
wrong sentence. These measures keep the two apart, and set a detector beside flags placed at
random: as many in each answer as callback raised there, on sentences of that answer drawn
without looking. The random figures are worked out, not drawn.

Used for the two sets of marks on RAGTruth's test split (`protocol.md`, addition of 2026-12-26).
"""

from __future__ import annotations

import random
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import astuple, dataclass
from math import comb

AT_RANDOM = "random"
RESAMPLES = 2000

Saved = dict[str, str]
# 0 let through, 1 refused, 2 refused and pointing inside a marked span.
Verdict = Callable[[Saved, str], int]
Interval = tuple[float, float]


@dataclass(frozen=True)
class Tally:
    """Sums over answers. Floats, because random flags are counted as expected values."""

    sentences: float = 0
    marked: float = 0
    flags: float = 0
    # Flags on a sentence that holds a marked invention, and with a refused word inside the marks.
    on_marked: float = 0
    inside: float = 0
    # Answers that hold a marked invention, those of them blocked, and those of the blocked
    # where at least one flag stands on a marked sentence.
    answers: float = 0
    blocked: float = 0
    blocked_there: float = 0
    # Answers in which nothing is marked, and those of them blocked.
    clean: float = 0
    clean_blocked: float = 0

    def rates(self) -> dict[str, float]:
        def share(part: float, whole: float) -> float:
            return part / whole if whole else float("nan")

        return {
            "caught": share(self.on_marked, self.marked),
            "caught_inside": share(self.inside, self.marked),
            "held": share(self.on_marked, self.flags),
            "inside": share(self.inside, self.flags),
            "unmarked_refused": share(self.flags - self.on_marked, self.sentences - self.marked),
            "blocked": share(self.blocked, self.answers),
            "blocked_there": share(self.blocked_there, self.blocked),
            "clean_blocked": share(self.clean_blocked, self.clean),
        }


def total(parts: Iterable[Tally]) -> Tally:
    columns = list(zip(*map(astuple, parts), strict=True))
    return Tally(*map(sum, columns)) if columns else Tally()


def answer_tally(marked: Sequence[bool], said: Sequence[int], *, at_random: bool = False) -> Tally:
    """One answer, sentence by sentence. `at_random` keeps the number of flags in `said` and
    forgets where they stand."""
    n, m, k = len(marked), sum(marked), sum(s > 0 for s in said)
    if at_random:
        on_marked = k * m / n
        there = 1 - comb(n - m, k) / comb(n, k)
        inside = float("nan")  # A random flag refuses no word.
    else:
        on_marked = sum(s > 0 for s, is_marked in zip(said, marked, strict=True) if is_marked)
        there = float(on_marked > 0)
        inside = sum(s == 2 for s in said)
    return Tally(
        sentences=n,
        marked=m,
        flags=k,
        on_marked=on_marked,
        inside=inside,
        answers=m > 0,
        blocked=m > 0 and k > 0,
        blocked_there=there,
        clean=m == 0,
        clean_blocked=m == 0 and k > 0,
    )


def by_source(rows: Iterable[Saved], detector: str, verdict: Verdict) -> dict[str, Tally]:
    """One tally per source; `AT_RANDOM` takes its number of flags from callback's check."""
    answers: dict[tuple[str, str], list[Saved]] = defaultdict(list)
    for row in rows:
        answers[row["source_id"], row["response_id"]].append(row)
    flagged_by = "shipped" if detector == AT_RANDOM else detector
    parts: dict[str, list[Tally]] = defaultdict(list)
    for (source, _), group in answers.items():
        marked = [r["marked"] == "1" for r in group]
        said = [verdict(r, flagged_by) for r in group]
        parts[source].append(answer_tally(marked, said, at_random=detector == AT_RANDOM))
    return {source: total(tallies) for source, tallies in parts.items()}


def percentile_interval(values: Iterable[float]) -> Interval:
    ordered = sorted(values)
    return ordered[int(0.025 * len(ordered))], ordered[int(0.975 * len(ordered)) - 1]


def intervals(sources: dict[str, dict[str, Tally]]) -> dict[str, dict[str, Interval]]:
    """95% intervals from resampled whole sources, for each detector's rates and for callback's
    minus every other detector's, "shipped-lookup" for one. All share the same resamples."""
    ids = sorted(sources["shipped"])
    plain = {d: [astuple(parts[i]) for i in ids] for d, parts in sources.items()}
    rng = random.Random(0)
    drawn: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for _ in range(RESAMPLES):
        picked = rng.choices(range(len(ids)), k=len(ids))
        rates = {
            d: Tally(*map(sum, zip(*(rows[i] for i in picked), strict=True))).rates()
            for d, rows in plain.items()
        }
        for d, by_rate in rates.items():
            for name, value in by_rate.items():
                drawn[d][name].append(value)
                if d != "shipped":
                    drawn[f"shipped-{d}"][name].append(rates["shipped"][name] - value)
    return {
        d: {name: percentile_interval(values) for name, values in by_rate.items()}
        for d, by_rate in drawn.items()
    }


def reading(caught: Interval, unmarked_refused: Interval) -> str:
    """The word the page uses for callback against the lookup, from the intervals of the two
    differences. Fixed in `protocol.md` before the new marks were scored."""
    if all(abs(bound) <= 0.03 for bound in (*caught, *unmarked_refused)):
        return "no better"
    more = caught[0] > 0
    fewer = caught[1] < 0
    costlier = unmarked_refused[0] > 0
    cheaper = unmarked_refused[1] < 0
    if (more and not costlier) or (cheaper and not fewer):
        return "better"
    if (fewer and not cheaper) or (costlier and not more):
        return "worse"
    if more or fewer:
        return "a trade"
    return "not told apart"
