"""Recomputes figures that follow from the facts but aren't recorded in them.

A resume may state a percentage change, a count or a date span that the facts only
imply. For such a figure a fact names an operation and its inputs, and the value is
computed here, never taken from the model. Every failure is a `DerivationError`, so
a caller has one exception to catch.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from core.profile.models import Derivation, Fact


class DerivationError(ValueError):
    """Raised when a derivation cannot be recomputed from the cited facts."""


def _sum(args: Sequence[float]) -> float:
    return float(sum(args))


def _require_pair(op: str, args: Sequence[float]) -> tuple[float, float]:
    """The two values of a binary operation, or `DerivationError` naming `op`."""
    if len(args) != 2:
        raise DerivationError(f"{op!r} requires exactly two values, got {len(args)}")
    return args[0], args[1]


def _pct_change(args: Sequence[float]) -> float:
    """(before - after) / before * 100.

    Positive for a reduction and negative for an increase. A bullet gives the
    direction in its verb ("cut costs 40%", "grew revenue 50%"), so compare absolute
    values: a true "grew revenue 50%" comes out here as -50.0.
    """
    before, after = _require_pair("pct_change", args)
    if before == 0:
        raise DerivationError("pct_change with a zero baseline is undefined")
    return (before - after) / before * 100.0


def _difference(args: Sequence[float]) -> float:
    minuend, subtrahend = _require_pair("difference", args)
    return minuend - subtrahend


def _ratio(args: Sequence[float]) -> float:
    numerator, denominator = _require_pair("ratio", args)
    if denominator == 0:
        raise DerivationError("ratio with a zero divisor is undefined")
    return numerator / denominator


OPS: dict[str, Callable[[Sequence[float]], float]] = {
    "pct_change": _pct_change,
    "difference": _difference,
    "sum": _sum,
    "ratio": _ratio,
}


def available_values(facts: Sequence[Fact]) -> dict[str, float]:
    """The `numbers` of all `facts` in one label -> value map.

    Raises `DerivationError` when two facts use the same label, since the value would
    then depend on the order of the facts. Every label is checked, not only those a
    derivation uses, so that the result doesn't depend on which derivation is asked
    for.
    """
    values: dict[str, float] = {}
    owning_fact: dict[str, str] = {}
    for fact in facts:
        for label, quantity in fact.numbers.items():
            owner = owning_fact.get(label)
            if owner is not None and owner != fact.id:
                raise DerivationError(
                    f"label {label!r} is ambiguous: both fact {owner!r} and "
                    f"fact {fact.id!r} define it"
                )
            values[label] = quantity.value
            owning_fact[label] = fact.id
    return values


def compute(derivation: Derivation, facts: Sequence[Fact]) -> float:
    """Recompute `derivation`'s value from `facts`.

    Raises `DerivationError`, and nothing else, for an unknown operation, a label
    that is missing or defined by two facts, the wrong number of inputs (none
    included) or a zero divisor.

    `count` adds up the entities of all `facts`, not of one.
    """
    if derivation.op == "count":
        if len(derivation.from_) != 1:
            raise DerivationError(
                f"derivation {derivation.label!r}: count takes exactly one source, "
                f"got {len(derivation.from_)}"
            )
        (source,) = derivation.from_
        if source != "entities":
            raise DerivationError(
                f"derivation {derivation.label!r}: count derives only from the entities list"
            )
        return float(sum(len(fact.entities) for fact in facts))

    operation = OPS.get(derivation.op)
    if operation is None:
        raise DerivationError(
            f"derivation {derivation.label!r} has unsupported op {derivation.op!r}"
        )

    try:
        values = available_values(facts)
    except DerivationError as exc:
        raise DerivationError(f"derivation {derivation.label!r}: {exc}") from exc

    try:
        args = [values[label] for label in derivation.from_]
    except KeyError as exc:
        raise DerivationError(
            f"derivation {derivation.label!r} references unknown label {exc.args[0]!r}"
        ) from exc

    if not args:
        # `sum([])` is 0.0, which would pass for a real figure.
        raise DerivationError(f"derivation {derivation.label!r} has no source values")

    try:
        return operation(args)
    except DerivationError as exc:
        raise DerivationError(f"derivation {derivation.label!r}: {exc}") from exc


def date_hull(facts: Sequence[Fact]) -> tuple[str | None, str | None]:
    """The earliest start and the latest end among the facts' dates.

    Dates are compared as ISO strings, which is right when both have the same
    precision. A year alone ("2024") sorts before any month of that year ("2024-06").
    As a start it wins, which is the cautious side; as an end it loses to a month of
    the same year, even if the real end was later.

    A fact whose end lies before its start is not detected here, and `Dates` doesn't
    check it either.

    A fact with a start and no end is ongoing, so the result has no end either.
    Otherwise a finished role cited beside a current one would end the current one.
    """
    dated = [fact.dates for fact in facts if fact.dates]
    starts = [d.start for d in dated if d.start]
    ends = [d.end for d in dated if d.end]
    ongoing = any(d.start and not d.end for d in dated)
    return (min(starts) if starts else None, max(ends) if ends and not ongoing else None)
