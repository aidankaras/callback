"""Finds the numbers in a text, and compares two of them.

`1,200,000`, `1.2M` and `1.2 million` are one quantity, so everything downstream
compares parsed values, never the strings.

Parsing takes two steps. `_TOKEN` only splits text into digits, an optional gap,
letters and a percent sign; `parse_numbers` then decides whether the letters are a
magnitude. A regular expression can't decide that safely with a lookahead: for
"300mph" it would backtrack into the digits and return 30, a wrong value instead
of none.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

WORD_MAGNITUDES: dict[str, float] = {"thousand": 1e3, "million": 1e6, "billion": 1e9}

# A single letter counts only when it touches the digits ("1.2M", "$12k"): after a
# space it is more often a unit ("300 m"). So "1.2 M" is read as 1.2; see
# test_spaced_single_letter_abbreviation_is_accepted_cost.
#
# "mm" is left out: here it more often means millimetres than millions, so "2mm"
# is read as 2.
ABBR_MAGNITUDES: dict[str, float] = {"k": 1e3, "m": 1e6, "b": 1e9}

CURRENCY: dict[str, str] = {"$": "USD", "£": "GBP", "€": "EUR"}

_PERCENT_WORDS = frozenset({"percent", "percentage", "pct"})
# - The lookbehind `(?<![A-Za-z0-9.])` skips digits inside an identifier ("p99",
#   "H100", "v1.2.3"). It has to exclude digits and "." too: with letters alone the
#   search would go on at the next character and return 9 for "p99".
# - A sign counts only at the start, after whitespace or after an opening bracket,
#   and only when it touches the digits or their currency symbol. So a range
#   ("10-15"), a date ("2023-2024") and a spaced dash ("Python - 5 years") are not
#   negative numbers.
# - One space at most may stand between a currency symbol and its digits; `\s*`
#   would reach across a line break.
# - Each digit branch has its own decimal part, so "1,200.50" is one number.
_TOKEN = re.compile(
    r"(?:(?<![^\s(\[])(?P<sign>[-\u2212])(?=[$£€]?\d)|(?<![A-Za-z0-9.]))"
    r"(?P<currency>[$£€])?[ ]?"
    r"(?P<digits>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?P<gap>\s*)"
    r"(?P<alpha>[A-Za-z]+)?"
    r"(?P<percent>\s*%)?"
)


@dataclass(frozen=True)
class ParsedNumber:
    """A single quantity found in text, with its resolved value and provenance."""

    raw: str
    value: float
    unit: str | None
    is_percent: bool
    span: tuple[int, int]
    # Place value of the last digit as written, scaled by any magnitude:
    # 0.01 for "0.83", 1 for "44%", 100_000 for "1.2M".
    step: float = 1.0


def parse_numbers(text: str) -> list[ParsedNumber]:
    """Find every quantity in `text` and resolve it to a float.

    Reads thousands separators (`1,200,000`), magnitudes (`1.2M`, `1.2 million`),
    currency symbols (`$12k`) and percentages (`15%`, `15 percent`). Letters after a
    number are a magnitude only when they are exactly a word in `WORD_MAGNITUDES`, or
    exactly a letter in `ABBR_MAGNITUDES` with no space before it. Any others
    ("items", "mph", "Mbps") are left in the text and the digits count as written.
    """
    out: list[ParsedNumber] = []
    for match in _TOKEN.finditer(text):
        digits = match.group("digits")
        value = float(digits.replace(",", ""))
        _, dot, decimals = digits.partition(".")
        step = 10.0 ** -len(decimals) if dot else 1.0
        alpha = match.group("alpha")
        gap = match.group("gap")  # never None: the group always matches
        end = match.end("digits")
        consumed_alpha = False

        if alpha is not None:
            alpha_lower = alpha.lower()
            if alpha_lower in WORD_MAGNITUDES:
                value *= WORD_MAGNITUDES[alpha_lower]
                step *= WORD_MAGNITUDES[alpha_lower]
                end = match.end("alpha")
                consumed_alpha = True
            elif gap == "" and len(alpha) == 1 and alpha_lower in ABBR_MAGNITUDES:
                value *= ABBR_MAGNITUDES[alpha_lower]
                step *= ABBR_MAGNITUDES[alpha_lower]
                end = match.end("alpha")
                consumed_alpha = True
            # Any other letters stay in the text, outside this match.

        # "15 percent" is a percentage too; the word is in the letters group.
        spelled_percent = (
            alpha is not None and not consumed_alpha and alpha.lower() in _PERCENT_WORDS
        )
        if spelled_percent:
            end = match.end("alpha")
            consumed_alpha = True
        percent = match.group("percent")
        # A "%" after letters that were not taken belongs to those letters, so it
        # sets neither the flag nor the end.
        consumed_percent = spelled_percent or (
            percent is not None and (alpha is None or consumed_alpha)
        )
        if consumed_percent and percent is not None:
            end = match.end("percent")

        currency = match.group("currency")
        start = match.start("currency") if currency is not None else match.start("digits")
        if match.group("sign") is not None:
            value = -value
            start = match.start("sign")
        out.append(
            ParsedNumber(
                raw=text[start:end],
                value=value,
                unit=CURRENCY.get(currency) if currency else None,
                is_percent=consumed_percent,
                span=(start, end),
                step=step,
            )
        )
    return out


def values_match(
    claimed: float, source: float, *, tolerance: float = 0.005, step: float = 0.0
) -> bool:
    """True when `claimed` is a rounding of `source`.

    There are two ways to match. `step` is the place value of the claim's last
    printed digit (`ParsedNumber.step`), and the claim matches when `source` rounds
    to it there: "1.2M" matches 1_234_000 and "44%" matches 43.7, but "40%" doesn't
    match 44. Or the two differ by at most `tolerance`, relative to `source` (0.5% by
    default), which admits a claim with more digits than the source; for a `source`
    of 0 the tolerance is absolute. Too low fails just as too high does.
    """
    # Slightly over half a step, so that a float error doesn't lose an exact half.
    # A tie matches whether rounded up or down.
    if step > 0 and abs(claimed - source) <= step / 2 * (1 + 1e-9):
        return True
    if source == 0:
        return abs(claimed) <= tolerance
    return abs(claimed - source) / abs(source) <= tolerance
