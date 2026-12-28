"""Finds the numbers in a text, and compares two of them.

`1,200,000`, `1.2M` and `1.2 million` are one quantity, so everything downstream
compares parsed values, never the strings. `parse_numbers` reads what is written in
digits; `read_words` reads what is written in words or as a fraction sign ("twenty-five",
"a third", "fivefold", "½"). `evals/number-forms/forms.yaml` lists the forms and what
each is held to.

Parsing takes two steps. `_TOKEN` only splits text into digits, an optional gap,
letters and a percent sign; `parse_numbers` then decides whether the letters are a
magnitude. A regular expression can't decide that safely with a lookahead: for
"300mph" it would backtrack into the digits and return 30, a wrong value instead
of none.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, replace

# A word after the digits, with or without a space. "mn", "mio", "mln", "bn" and "tn" are
# what finance writes; "lakh" and "crore" are a hundred thousand and ten million. "mil" is
# left out: "6 mil vapor barriers" are six thousandths of an inch thick.
WORD_MAGNITUDES: dict[str, float] = {
    "hundred": 1e2,
    "thousand": 1e3,
    "million": 1e6,
    "billion": 1e9,
    "trillion": 1e12,
    "dozen": 12.0,
    "lakh": 1e5,
    "lakhs": 1e5,
    "crore": 1e7,
    "crores": 1e7,
    "mn": 1e6,
    "mln": 1e6,
    "mio": 1e6,
    "bn": 1e9,
    "tn": 1e12,
}

# A single letter counts only when it touches the digits ("1.2M", "$12k"): after a
# space it is more often a unit ("300 m"). So "1.2 M" is read as 1.2; see
# test_spaced_single_letter_abbreviation_is_accepted_cost.
#
# "mm" is left out: here it more often means millimetres than millions, so "2mm"
# is read as 2. In capitals against the digits ("$5MM") it is the finance spelling of a
# million, and no unit.
ABBR_MAGNITUDES: dict[str, float] = {"k": 1e3, "m": 1e6, "b": 1e9}
_CAPITAL_MAGNITUDES: dict[str, float] = {"MM": 1e6}
# A small x before digits is a multiple ("grew usage x40"), except in these names.
_X_NAMES = frozenset({"86", "64", "32", "11", "509", "264", "265"})

CURRENCY: dict[str, str] = {"$": "USD", "£": "GBP", "€": "EUR"}

# After a space these count in small letters only: "12 MN stores" are in Minnesota.
_SHORT_MAGNITUDES = frozenset({"mn", "mio", "mln", "bn", "tn"})
# "15 percent", "15 per cent", "15-percent".
_PERCENT_WORD = re.compile(r"(?:\s*|-)(?:per\s?cent|percentage|percent|pct)(?![A-Za-z])", re.I)
# Letters of the scripts that put spaces between words: Latin, Greek, Cyrillic, Armenian,
# Georgian. Digits straight after one are part of a word ("p99"); after a Chinese or
# Japanese character, which is written against its neighbours, they are a number ("管理20名").
SPACED_LETTERS = (
    "A-Za-z\u00aa\u00b5\u00ba\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f\u0370-\u03ff"
    "\u0400-\u052f\u0531-\u0587\u10a0-\u10ff\u1c90-\u1cbf\u1e00-\u1fff\uff21-\uff3a\uff41-\uff5a"
)
_NO_WORD_BEFORE = rf"(?<![{SPACED_LETTERS}\d.])"
# - The lookbehind `_NO_WORD_BEFORE` skips digits inside an identifier ("p99", "H100",
#   "v1.2.3"). It has to exclude digits and "." too: with letters alone the search would go
#   on at the next character and return 9 for "p99".
# - The one letter that may touch the digits from the left is a small x standing alone, a
#   multiple: "x40". `parse_numbers` leaves out the names spelled so ("x86").
# - A sign counts only at the start, after whitespace or after an opening bracket,
#   and only when it touches the digits or their currency symbol. So a range
#   ("10-15"), a date ("2023-2024") and a spaced dash ("Python - 5 years") are not
#   negative numbers.
# - One space at most may stand between a currency symbol and its digits; `\s*`
#   would reach across a line break.
# - Each digit branch has its own decimal part, so "1,200.50" is one number. Two or more
#   groups of three after points are thousands ("1.200.000"); one is a decimal ("1.200").
#   A decimal may open with its point (".5M"), and an exponent may follow ("1e6").
_TOKEN = re.compile(
    r"(?:(?<![^\s(\[])(?P<sign>[-\u2212])(?=[$£€]?\.?\d)"
    rf"|{_NO_WORD_BEFORE}"
    rf"|(?<={_NO_WORD_BEFORE}x)(?=\d))"
    r"(?P<currency>[$£€])?[ ]?"
    r"(?P<digits>\d{1,3}(?:,\d{3})+(?:\.\d+)?"
    r"|(?P<grouped>\d{1,3}(?:\.\d{3}){2,})(?!\d|\.\d)"
    r"|\d+(?:\.\d+)?(?P<exponent>[eE][-+\u2212]?\d+(?![\w.]))?"
    r"|\.\d+)"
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

    Reads thousands separators (`1,200,000`, `1.200.000`), magnitudes (`1.2M`, `1.2 million`,
    `5bn`, `3 dozen`), exponents (`1e6`), currency symbols (`$12k`), multiples (`x40`) and
    percentages (`15%`, `15 percent`). Letters after a number are a magnitude only when they
    are exactly a word in `WORD_MAGNITUDES`, or exactly a letter in `ABBR_MAGNITUDES` with no
    space before it. Any others ("items", "mph", "Mbps") are left in the text and the digits
    count as written.
    """
    out: list[ParsedNumber] = []
    for match in _TOKEN.finditer(text):
        digits = match.group("digits")
        if text[match.start() - 1 : match.start()] == "x" and (
            match.group("sign") is None and digits in _X_NAMES
        ):
            continue
        if match.group("grouped") is not None:
            value = float(digits.replace(".", ""))
            step = 1.0 if value else 0.0
        else:
            exponent = match.group("exponent") or ""
            mantissa = digits[: len(digits) - len(exponent)].replace(",", "")
            try:
                scale = 10.0 ** int(exponent[1:].replace("\u2212", "-")) if exponent else 1.0
            except OverflowError:
                # "1e999" is no figure a fact could hold: read it as one nothing matches.
                scale = math.inf
            value = float(mantissa) * scale
            _, dot, decimals = mantissa.partition(".")
            # A number with an exponent is exact: "3e1" is 30, and no rounding of 25.
            step = 0.0 if exponent else 10.0 ** -len(decimals) if dot else 1.0
        alpha = match.group("alpha")
        gap = match.group("gap")  # never None: the group always matches
        end = match.end("digits")
        consumed_alpha = False

        if alpha is not None:
            alpha_lower = alpha.lower()
            spaced_capitals = alpha_lower in _SHORT_MAGNITUDES and gap and alpha != alpha_lower
            if alpha_lower in WORD_MAGNITUDES and not spaced_capitals:
                value *= WORD_MAGNITUDES[alpha_lower]
                step *= WORD_MAGNITUDES[alpha_lower]
                end = match.end("alpha")
                consumed_alpha = True
            elif gap == "" and len(alpha) == 1 and alpha_lower in ABBR_MAGNITUDES:
                value *= ABBR_MAGNITUDES[alpha_lower]
                step *= ABBR_MAGNITUDES[alpha_lower]
                end = match.end("alpha")
                consumed_alpha = True
            elif gap == "" and alpha in _CAPITAL_MAGNITUDES:
                value *= _CAPITAL_MAGNITUDES[alpha]
                step *= _CAPITAL_MAGNITUDES[alpha]
                end = match.end("alpha")
                consumed_alpha = True
            # Any other letters stay in the text, outside this match.

        # "15 percent" is a percentage too, and so are "15 per cent" and "15-percent".
        spelled = None if consumed_alpha else _PERCENT_WORD.match(text, match.end("digits"))
        spelled_percent = spelled is not None
        if spelled is not None:
            end = spelled.end()
            consumed_alpha = True
        percent = match.group("percent")
        # A "%" after letters that were not taken belongs to those letters, so it
        # sets neither the flag nor the end.
        consumed_percent = spelled_percent or (
            percent is not None and (alpha is None or consumed_alpha)
        )
        if consumed_percent and percent is not None:
            end = match.end("percent")

        if value == 0 and step > 1:
            step = 1.0  # nought is nought whatever it is scaled by: "0 million" rounds nothing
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


# --- numbers in words -----------------------------------------------------------------------

_SMALL = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]
_TENS = dict(
    zip(
        ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"],
        range(20, 100, 10),
        strict=True,
    )
)
_SCALES: dict[str, float] = {
    "hundred": 1e2,
    "thousand": 1e3,
    "million": 1e6,
    "billion": 1e9,
    "trillion": 1e12,
    "lakh": 1e5,
    "crore": 1e7,
}
_ORDINALS: dict[str, float] = {
    **dict(
        zip(
            [
                "first",
                "second",
                "third",
                "fourth",
                "fifth",
                "sixth",
                "seventh",
                "eighth",
                "ninth",
                "tenth",
                "eleventh",
                "twelfth",
                "thirteenth",
                "fourteenth",
                "fifteenth",
                "sixteenth",
                "seventeenth",
                "eighteenth",
                "nineteenth",
            ],
            map(float, range(1, 20)),
            strict=True,
        )
    ),
    **{f"{tens[:-1]}ieth": float(n) for tens, n in _TENS.items()},
    "hundredth": 1e2,
    "thousandth": 1e3,
    "millionth": 1e6,
    "billionth": 1e9,
}

# What each word is to the reader: a kind and a value.
#   Z zero, U one to nine, T ten to nineteen, X a ten, H hundred, S a larger magnitude,
#   D dozen, O an ordinal, P an ordinal in the plural ("thirds"), and the words read alone.
_KIND: dict[str, tuple[str, float]] = {
    **{w: ("U" if 0 < n < 10 else "T" if n else "Z", float(n)) for n, w in enumerate(_SMALL)},
    **{w: ("X", float(n)) for w, n in _TENS.items()},
    **{w: ("H" if n == 100 else "S", n) for w, n in _SCALES.items()},
    "dozen": ("D", 12.0),
    **{w: ("O", n) for w, n in _ORDINALS.items()},
    # No "firsts" and no "seconds", which are a time.
    **{f"{w}s": ("P", n) for w, n in _ORDINALS.items() if n >= 3},
    "half": ("half", 0.5),
    "quarter": ("quarter", 4.0),
    "quarters": ("quarters", 4.0),
    "twice": ("times", 2.0),
    "thrice": ("times", 3.0),
    "couple": ("couple", 2.0),
}
# "twentyfive" and "twentyfifth", written as one word.
_KIND.update(
    {f"{t}{u}": ("T", n + i) for t, n in _TENS.items() for i, u in enumerate(_SMALL[1:10], 1)}
)
_KIND.update(
    {f"{t}{o}": ("O", n + v) for t, n in _TENS.items() for o, v in _ORDINALS.items() if v < 10}
)
_HY = "-\u2010\u2011\u2012\u2013\u2212"
_SEP = rf"(?:\s+|[{_HY}])"
_END = r"(?![^\W\d_])"
# A number word: no letter or digit before it and no letter after it, so "tenant", "often"
# and "twenties" hold none. "-fold" and "-ish" may hang on it.
_WORD = re.compile(
    r"(?<![^\W_])(?P<word>"
    + "|".join(sorted(_KIND, key=len, reverse=True))
    + rf")(?P<tail>[{_HY}]?fold|ish)?{_END}",
    re.IGNORECASE,
)
# What joins two words of one number: "twenty-five", "twenty five", "three hundred and fifty".
_JOIN = re.compile(rf"\s+|[{_HY}]")
_AND = re.compile(r"\s+and\s+", re.IGNORECASE)
_AND_A_HALF = re.compile(rf"{_SEP}and{_SEP}a{_SEP}half{_END}", re.IGNORECASE)
# "half a million", "a quarter of a million", "two and a half million", "half-dozen".
_SCALE_AFTER = re.compile(
    rf"(?:\s+of)?{_SEP}(?:an?{_SEP})?(?P<scale>dozen|" + "|".join(_SCALES) + rf"){_END}",
    re.IGNORECASE,
)
_PERCENT_AFTER = re.compile(
    rf"\s*%|\s+(?:an?\s+|of\s+an?\s+)?(?:per\s?cent|percentage|pct){_END}", re.IGNORECASE
)
_DIGIT_WORDS = {w: str(n) for n, w in enumerate(_SMALL[:10])} | {"oh": "0"}
# "two point five", "ninety-nine point nine".
_POINT = re.compile(
    r"\s+point(?P<digits>(?:\s+(?:" + "|".join(_DIGIT_WORDS) + rf"))+){_END}", re.IGNORECASE
)
_OF_AFTER = re.compile(rf"\s+of{_END}", re.IGNORECASE)
# "a quarter of the accounts" is a share; "a quarter of record bookings" is three months.
_OF_SOME_AFTER = re.compile(
    r"\s+of\s+(?:(?:the|an?|our|their|its|all|my|his|her|your|those|these|this|that|them|us"
    rf"|what|each|every){_END}|\d)",
    re.IGNORECASE,
)
_WORD_AFTER = re.compile(r"\s+([^\W\d_]+)")
# What stands before a word. Searched in the few words before it only, with the text's
# end set there: over the whole text, each "half" of a long one would cost a full pass.
_A_BEFORE = re.compile(r"(?<![^\W_])an?\s+$", re.IGNORECASE)
# "more than two hundred", "nearly a million": the number after it is a round one.
_ROUGHLY = (
    r"(?:more\s+than|less\s+than|fewer\s+than|as\s+(?:much|many)\s+as|at\s+least|at\s+most"
    r"|close\s+to|upwards\s+of|in\s+excess\s+of|north\s+of|up\s+to|nearly|almost|about|around|roughly|approximately|over"
    r"|under|some)"
)
_ROUGHLY_BEFORE = re.compile(rf"(?<![^\W_]){_ROUGHLY}\s+(?:an?\s+)?$", re.IGNORECASE)
# "by a third", "in half", "by slightly more than half", "by an average of a third", "by an
# estimated quarter", "by between a quarter and a third". Listed, since any other word may open
# something else: "by adding a third shift".
_DEGREE = (
    r"(?:just|only|well|slightly|somewhat|easily|fully|no|not|between|a\s+(?:little|bit|shade|touch)"
    r"|an?\s+(?:average|total|estimated\s+average)\s+of|on\s+average)"
)
_CHANGE_BEFORE = re.compile(
    rf"(?<![^\W_])(?P<word>by|in)\s+(?P<roughly>(?:(?:{_ROUGHLY}|{_DEGREE})\s+){{1,4}})?"
    r"(?:(?:an?|one)\s+(?:half|third|quarter|fifth|tenth)\s+(?:to|or|and)\s+)?"
    r"(?P<article>(?:another|an?(?:\s+(?:full|further|whole|additional|extra|estimated|average"
    r"|reported|projected|combined|total|net|good|mere|modest|massive|huge|whopping|staggering"
    r"|impressive|remarkable|significant|substantial))?)\s+)?$",
    re.IGNORECASE,
)
_AND_A_BEFORE = re.compile(r"\s+and\s+a\s+$", re.IGNORECASE)
_ONE_BEFORE = re.compile(r"(?<![^\W_])an?\s+[^\W\d_]+$", re.IGNORECASE)
_WORD_BEFORE = re.compile(r"([^\W\d_]+)\s+$")
_NEAR = 64
# After "by" and "in" a half and a third are amounts whatever follows ("by a third using
# macros", "in half by rewriting it"), except before these nouns, which make a name of it:
# "by a third party", "in a third language", "in half precision". A noun that opens an adverb
# makes none: "by a third year over year", "by a third company-wide".
_NAMED_THIRD = (
    r"party|person|reviewer|referee|editor|author|engineer|developer|analyst|auditor|assessor"
    r"|examiner|evaluator|rater|annotator|coder|reader|judge|researcher|scientist|student"
    r"|teacher|instructor|mentor|coach|manager|director|partner|member|colleague|teammate"
    r"|vendor|supplier|contractor|provider|company|firm|agency|organi[sz]ation|lab|laboratory"
    r"|team|group|department|office|school|university|college|client|investor|expert|consultant"
    r"|inspector|tester|nurse|pair|shift|grader?|generation|round|phase|stage|wave|term|semester|season|year|quarter"
    r"|month|week|sprint|release|version|edition|draft|study|trial|paper|journal|language"
    r"|country|county|city|town|district|state|region|market|location|site|building|warehouse|store|class|course"
    r"|role|project|place|floor"
)
_NAMED_HALF = (
    r"precision|duplex|marathons?|hours?|days?|time|terms?|past|sizes?|inch(?:es)?|miles?|steps?"
    r"|pounds?|ounces?|gallons?|lit(?:er|re)s?|tones?|notes?|pages?|pints?|courts?|scale|length|width|light|sleeves?|board"
)


def _names(nouns: str, *more: str) -> re.Pattern[str]:
    gap = rf"[{_HY}\s]+"
    adverb = (
        rf"{gap}(?:wide|side|round|to{gap}date|(?:over|on|by|after|to|for){gap}(?P=noun)){_END}"
    )
    return re.compile(
        rf"(?:\s+|[{_HY}])(?:(?:independent|external|outside|senior|separate|different)\s+)?"
        rf"(?P<noun>{nouns}){_END}(?!{'|'.join((adverb, *more))})",
        re.IGNORECASE,
    )


_THIRD_OF_A_KIND = _names(_NAMED_THIRD)
# "cut staffing in half days before the launch" says when.
_HALF_OF_A_KIND = _names(
    _NAMED_HALF, rf"\s+(?:before|after|into|later|earl(?:y|ier)|ahead|ago){_END}"
)
# "in a quarter" is three months; before these it is the fraction.
_LESS_AFTER = re.compile(
    r"\s+(?:less|fewer|the\s+(?:(?:usual|normal|original|previous|old)\s+)?(?:time|cost|price"
    rf"|effort|space|size|memory|budget|staff|number|steps|code"
    rf"|hours|days|weeks|people|headcount|power|rent|weight|length|pages|lines)){_END}",
    re.IGNORECASE,
)
# What joins two words into one. An en dash may also part two clauses: "by a third\u2013mostly
# by reusing parts".
_COMPOUND = re.compile(r"[-\u2010\u2011][^\W\d_]")
# After "a third" without a "by" or "in", these still leave it a fraction ("a third of", "a
# third in 2023"); any other word makes it an ordinal ("a third office", "a third year"),
# which is not read.
_AFTER_A_FRACTION = frozenset(
    [
        "of",
        "in",
        "to",
        "for",
        "while",
        "with",
        "from",
        "over",
        "across",
        "within",
        "during",
        "after",
        "before",
        "through",
        "per",
        "as",
        "at",
        "on",
        "than",
        "since",
        "when",
        "each",
        "every",
        "this",
        "last",
        "the",
        "compared",
        "versus",
        "vs",
        "more",
        "less",
        "faster",
        "fewer",
        "lower",
        "higher",
    ]
)
# "half" is an amount before these ("half of", "half the", "half as many") and after those
# ("in half", "nearly half"), or with nothing after it. Before a noun it is part of a name:
# "half marathon", "half precision", "half days".
_AFTER_HALF = frozenset(
    "of the a an as again our their its my his her all that those these this what".split()  # noqa: SIM905
)
_BEFORE_HALF = frozenset(
    "in by nearly almost over about roughly around than under only just approximately".split()  # noqa: SIM905
)
_VERBS_AFTER_HALF = frozenset({"were", "was", "are", "is", "had", "have", "came", "and", "or"})
# "the first half", "each half", "the back half": a span of time or a part, no amount.
_BEFORE_A_PART = frozenset(
    [
        "first",
        "second",
        "latter",
        "former",
        "other",
        "each",
        "every",
        "per",
        "this",
        "that",
        "last",
        "next",
        "top",
        "bottom",
        "better",
        "back",
        "front",
        "upper",
        "lower",
    ]
)
# Fixed phrases whose number word counts nothing: a number word before a hyphen is
# otherwise a quantity ("twenty-person", "five-year"). "-point" and "-star" stand with one
# number only: a "ten-point lead" and a "four-star rating" are claims.
_IDIOM = re.compile(
    rf"(?<![^\W_])(?:zero[{_HY}][^\W\d_]+|(?:net|sub|non|near|ground)[{_HY}]zero"
    rf"|(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)[{_HY}]"
    r"(?:way|factor|sided|phase|tier|step|pass|tailed|dimensional|pronged|sample|key|whys"
    r"|axis|stroke|segment|pager|ring|colou?r|wheel|eyes)"
    rf"|three[{_HY}]point|five[{_HY}]star|nine[{_HY}]to[{_HY}]five|eleven[{_HY}]plus"
    rf"|two[{_HY}]by[{_HY}]fours?"
    r"|(?:two|three|four)fold\s+(?:purpose|aim|goal|objective|mission|approach|strategy|role"
    rf"|task|challenge|problem|reason|benefit|mandate|focus)){_END}",
    re.IGNORECASE,
)
_FRACTION_SIGN = re.compile(r"(?:(?<!\d)(?P<whole>\d+)[ ]?)?(?P<sign>[\u00bc-\u00be\u2150-\u215e])")
_RANGE = re.compile(rf"\s*(?:to|and|or|through|[{_HY}\u2014])\s*", re.IGNORECASE)
_QUARTER_AFTER = re.compile(rf"(?:\s|[{_HY}])quarter{_END}", re.IGNORECASE)
# What a fact's verb says of an amount: "halved" backs "in half".
_VERB_AMOUNTS = {
    "halved": 0.5,
    "doubled": 2.0,
    "tripled": 3.0,
    "trebled": 3.0,
    "quadrupled": 4.0,
    "quintupled": 5.0,
}
_VERB = re.compile(r"(?<![^\W_])(?:" + "|".join(_VERB_AMOUNTS) + rf"){_END}", re.IGNORECASE)


@dataclass(frozen=True)
class WordNumber:
    """A quantity written in words or as a fraction sign.

    `values` are the plain numbers that back it; `shares` are percentages that do, for a
    fraction: "half" is 0.5, or 50 of a hundred. More than one value means the words leave
    it open: "a fifth" is a rank or a fraction.

    `kinds` say what the words are: a count ("twenty-five"), a count in dozens, "a couple",
    a rank ("fifth"), a share ("a third") or a multiple ("twice", "fivefold"). A fact's
    words back a line's only within one kind: "for the fifth year" says nothing of "five
    years", and "a couple of clicks" nothing of "two engineers".
    """

    raw: str
    span: tuple[int, int]
    values: tuple[float, ...]
    shares: tuple[float, ...] = ()
    kinds: tuple[str, ...] = ("count",)
    # "fifty percent": a percentage, which no count backs.
    percent: bool = False
    # What a fact may call it instead: "q4" for "fourth quarter".
    names: tuple[str, ...] = ()
    # "over a million": rounded as its digits would be.
    rough: bool = False

    def backed_by(self, figure: float, *, share: bool = False) -> bool:
        """Whether `figure`, a plain number or (`share`) a percentage, is this quantity.

        A fraction may be rounded, by a twentieth of itself at most and never by more than
        a hundredth: "a third" is 0.33 or 33%, and "two thousandths" is not 0.005. Any other
        number in words is exact ("seven hundred and one" is not 700), unless a word such as
        "over" or "nearly" stands before it: then it is rounded as "over 1,000,000" is."""
        if share:
            return any(values_match(s, figure, step=min(1.0, 0.05 * s)) for s in self.shares)
        return any(
            values_match(v, figure, step=min(0.01, 0.05 * v))
            if self.shares and v < 1
            else values_match(v, figure, step=_last_place(v))
            if self.rough
            else math.isclose(v, figure, rel_tol=1e-9)
            for v in self.values
        )

    def said_by(self, other: WordNumber) -> bool:
        """Whether `other`, from a fact's words, says this amount in this kind of words. "A
        couple of" is also the count two; the count "two" is not "a couple"."""
        kinds = {*self.kinds, "count"} if "couple" in self.kinds else set(self.kinds)
        return (
            self.percent == other.percent
            and bool(kinds & set(other.kinds))
            and any(math.isclose(a, b, rel_tol=1e-9) for a in self.values for b in other.values)
        )


def _last_place(value: float) -> float:
    """The place value of the last digit of `value` written out: 1 for 200, 0.1 for 2.5."""
    return 10.0 ** -len(f"{value:.9f}".rstrip("0").partition(".")[2])


def _kind(word: str) -> tuple[str, float] | None:
    """What a matched word is. The pattern takes a Turkish dotted or dotless i for an "i",
    which folds to other letters ("SİX")."""
    key = word.casefold()
    if key not in _KIND:
        key = key.replace("\u0307", "").replace("\u0131", "i")
    return _KIND.get(key)


def _scale(word: str) -> float:
    return 12.0 if word.casefold() == "dozen" else _SCALES[word.casefold()]


# Which kind of word may follow which inside one number. The states: U, T and X after a
# unit, a teen and a ten; V after a ten and its unit; H after "hundred", then h after a ten
# and v after the rest; S after a larger magnitude.
_FOLLOWS = {"U": "HSD", "T": "HSD", "X": "UHSD", "V": "HSD", "H": "UTXS", "h": "US", "v": "S"}
_FOLLOWS["S"] = "UTX"


def _cardinal(
    text: str, found: list[re.Match[str]], kinds: list[tuple[str, float]], i: int
) -> tuple[float, int, str]:
    """The number that opens at word `i`: its value, the index after its last word, and the
    state it ends in (X or h after a ten, where an ordinal unit may follow: "twenty-fifth")."""
    total = current = 0.0
    floor = math.inf
    state = ""
    j = i
    while j < len(found):
        kind, value = kinds[j]
        if kind not in "ZUTXHSD":
            break
        if j > i:
            between = text[found[j - 1].end() : found[j].start()]
            anded = _AND.fullmatch(between) is not None and state in "HS" and kind in "UTX"
            if found[j - 1]["tail"] or not (_JOIN.fullmatch(between) or anded):
                break
            if kind not in _FOLLOWS.get(state, "") or (kind == "S" and value >= floor):
                break
            # "twenty two-bedroom flats" are twenty of them, not 22: after a space, a unit
            # that opens a hyphened word belongs to that word.
            if state == "X" and kind == "U" and between.isspace() and not found[j]["tail"]:
                after = found[j].end()
                opens = (
                    text[after : after + 1] in tuple(_HY) and text[after + 1 : after + 2].isalpha()
                )
                more = j + 1 < len(found) and found[j + 1].start() == after + 1
                if opens and not more:
                    break
            if anded and _opens_another(text, found, kinds, j, state, floor):
                break
        if kind == "Z":
            return 0.0, j + 1, "Z"
        j += 1
        if kind in "UTX":
            current += value
            if state == "X":
                state = "V"
            elif state in ("H", "h"):
                state = "h" if kind == "X" else "v"
            else:
                state = kind
        elif kind == "H":
            current, state = (current or 1.0) * 100, "H"
        elif kind == "S":
            total += (current or 1.0) * value
            current, floor, state = 0.0, value, "S"
        else:
            current, state = (current or 1.0) * 12, "D"
            break
    return total + current, j, state


def _opens_another(
    text: str,
    found: list[re.Match[str]],
    kinds: list[tuple[str, float]],
    j: int,
    state: str,
    floor: float,
) -> bool:
    """Whether the word after an "and" opens a number of its own: "one hundred and two
    hundred" is 100 and 200, not 102 and a hundred."""
    k = j + 1
    if kinds[j][0] == "X" and k < len(found) and kinds[k][0] == "U":
        if not _JOIN.fullmatch(text[found[j].end() : found[k].start()]):
            return False
        k += 1
    if k >= len(found) or not _JOIN.fullmatch(text[found[k - 1].end() : found[k].start()]):
        return False
    kind, value = kinds[k]
    return (kind == "H" and state == "H") or (kind == "S" and value >= floor)


def read_words(text: str) -> list[WordNumber]:
    """Every quantity `text` states in words or with a fraction sign, in order.

    Compounds ("twenty-five", "three hundred and fifty", "two dozen", "two point five"), a
    number before or after a hyphen ("twenty-person", "top-ten"), "and a half", fractions
    ("a third", "two-thirds", "half of", "a quarter-million", "½"), ordinals from fourth up,
    multiples ("twice", "fivefold") and "a couple of". Not read, on purpose: "one" alone,
    "first", "second" and "third" as ranks, "half" before a noun ("half marathon"), a span
    of time ("each quarter", "the first half"), and the fixed phrases of `_IDIOM`
    ("zero-downtime", "two-way").
    """
    out: list[WordNumber] = []

    def add(start: int, end: int, value: float, kind: str = "count", *also: float) -> None:
        percent = _PERCENT_AFTER.match(text, end) is not None
        kinds = (kind, "count") if also else (kind,)
        out.append(WordNumber(text[start:end], (start, end), (value, *also), (), kinds, percent))

    def alone(end: int, change: bool) -> bool:
        """Whether the fraction word that ends at `end` is one, and no ordinal ("a third
        party", "one third-party API"). After "by" or "in" (`change`) it is, but for a few
        nouns; elsewhere any noun or hyphen after it makes it an ordinal."""
        if change:
            return not (_COMPOUND.match(text, end) or _THIRD_OF_A_KIND.match(text, end))
        if text[end : end + 1] in tuple(_HY) and text[end + 1 : end + 2].isalpha():
            return False
        word = _WORD_AFTER.match(text, end)
        return word is None or word[1].casefold() in _AFTER_A_FRACTION

    def before(pattern: re.Pattern[str], at: int) -> re.Match[str] | None:
        return pattern.search(text, max(0, at - _NEAR), at)

    def share(start: int, end: int, value: float, *more: float) -> int:
        """Add a fraction that ends at `end`, or what it is of: "a quarter of a million"."""
        if scale := _SCALE_AFTER.match(text, end):
            kind = "dozen" if scale["scale"].casefold() == "dozen" else "count"
            add(start, scale.end(), value * _scale(scale["scale"]), kind)
            return scale.end()
        if value == 0.5 and (percent := _PERCENT_AFTER.match(text, end)):
            add(start, end, value)  # "half a percent" is 0.5, not 50 of a hundred
            return percent.end()
        kinds = ("share", "rank") if more else ("share",)
        out.append(WordNumber(text[start:end], (start, end), (*more, value), (value * 100,), kinds))
        return end

    def half(start: int, end: int) -> int:
        if _SCALE_AFTER.match(text, end) or _PERCENT_AFTER.match(text, end):
            return share(start, end, 0.5)
        if before(_CHANGE_BEFORE, start) and not (
            _COMPOUND.match(text, end) or _HALF_OF_A_KIND.match(text, end)
        ):
            return share(start, end, 0.5)
        # "half-time", "half-day": part of a word.
        if text[end : end + 1] in tuple(_HY) and text[end + 1 : end + 2].isalpha():
            return end
        prior = before(_WORD_BEFORE, start)
        said = prior[1].casefold() if prior else ""
        if said in _BEFORE_A_PART:
            return end
        # "a year and a half": one of a thing and a half of it.
        lead = before(_AND_A_BEFORE, start)
        if lead and before(_ONE_BEFORE, lead.start()):
            add(lead.start() + 1, end, 1.5)
            return end
        after = _WORD_AFTER.match(text, end)
        follows = after[1].casefold() if after else ""
        # "in half within a year", "nearly half were": an amount. "in half precision": a name.
        loosely = (said in _BEFORE_HALF or lead) and (
            follows in _AFTER_A_FRACTION or follows in _VERBS_AFTER_HALF
        )
        if after is None or follows in _AFTER_HALF or loosely:
            return share(start, end, 0.5)
        return end

    # Digits with a half after them: "2 and a half", "2½".
    for number in parse_numbers(text):
        joined = _AND_A_HALF.match(text, number.span[1])
        if joined and not number.is_percent and number.step == 1:
            end, value = joined.end(), number.value + 0.5
            if scale := _SCALE_AFTER.match(text, end):
                end, value = scale.end(), value * _scale(scale["scale"])
            add(number.span[0], end, value)
    for sign in _FRACTION_SIGN.finditer(text):
        part = unicodedata.numeric(sign["sign"])
        if sign["whole"]:
            add(*sign.span(), float(sign["whole"]) + part)
        else:
            share(*sign.span(), part)

    taken = [w.span for w in out] + [m.span() for m in _IDIOM.finditer(text)]
    found: list[re.Match[str]] = []
    kinds: list[tuple[str, float]] = []
    for match in _WORD.finditer(text):
        known = _kind(match["word"])
        if known and not any(a <= match.start() and match.end() <= b for a, b in taken):
            found.append(match)
            kinds.append(known)
    i = 0
    while i < len(found):
        here = found[i]
        kind, value = kinds[i]
        start, end = here.span()
        step = 1
        if kind in "ZUTXHSD":
            value, j, state = _cardinal(text, found, kinds, i)
            end = found[j - 1].end()
            step = j - i
            # The word after the number, when it is joined to it and no "-fold" is between.
            nxt = found[j] if j < len(found) and not found[j - 1]["tail"] else None
            between = text[end : nxt.start()] if nxt is not None else ""
            if nxt is not None and not _JOIN.fullmatch(between):
                nxt = None
            hyphened = nxt is not None and not between.isspace()
            nkind, nvalue = kinds[j] if nxt is not None else ("", 0.0)
            change = before(_CHANGE_BEFORE, start)
            by = change is not None and change["word"].casefold() == "by"
            roughly = change is not None and change["roughly"] is not None
            if joined := _AND_A_HALF.match(text, end):
                end, value = joined.end(), value + 0.5
                if scale := _SCALE_AFTER.match(text, end):
                    end, value = scale.end(), value * _scale(scale["scale"])
                add(start, end, value)
            elif point := (_POINT.match(text, end) if not found[j - 1]["tail"] else None):
                digits = "".join(_DIGIT_WORDS[d.casefold()] for d in point["digits"].split())
                end, value = point.end(), value + float(f"0.{digits}")
                if scale := _SCALE_AFTER.match(text, end):
                    end, value = scale.end(), value * _scale(scale["scale"])
                add(start, end, value)
            elif nxt is not None and nkind == "O" and nvalue >= 100:
                # "the five-hundredth customer" is a rank; "one hundredth" may be a share.
                if value == 1:
                    end = share(start, nxt.end(), 1 / nvalue, nvalue)
                else:
                    end = nxt.end()
                    add(start, end, value * nvalue, "rank")
            elif nxt is not None and nkind == "O" and state in ("X", "h") and nvalue < 10:
                end = nxt.end()
                if nvalue == 2:
                    # "the thirty-second floor", or "a thirty-second pitch" of thirty seconds.
                    add(start, end, value + nvalue, "rank", value)
                else:
                    add(start, end, value + nvalue, "rank")  # "twenty-fifth"
            elif (
                nxt is not None
                and nvalue >= 3
                and (
                    nkind == "P"
                    or (
                        nkind == "O"
                        and (value == 1 or (hyphened and value < nvalue))
                        and alone(nxt.end(), by or (change is not None and nvalue == 3))
                    )
                )
            ):
                end = share(start, nxt.end(), value / nvalue)
            elif (
                nxt is not None
                and nkind == "quarters"
                and value in (2, 3)
                and (hyphened or (by and not roughly) or _SCALE_AFTER.match(text, nxt.end()))
            ):
                end = share(start, nxt.end(), value / 4)
            elif (
                nxt is not None
                and nkind == "quarters"
                and value in (2, 3)
                and (by or _OF_AFTER.match(text, nxt.end()))
            ):
                # "three quarters of the accounts" are 75%; "three quarters of record growth"
                # are nine months, and so may "by nearly three quarters" be. Either figure
                # backs it; four or more are always a count.
                end = nxt.end()
                out.append(
                    WordNumber(
                        text[start:end],
                        (start, end),
                        (value / 4, value),
                        (value * 25,),
                        ("share", "count"),
                    )
                )
            elif (
                nxt is not None
                and nkind == "quarter"
                and value == 1
                and (
                    hyphened
                    or by
                    or _SCALE_AFTER.match(text, nxt.end())
                    or _OF_SOME_AFTER.match(text, nxt.end())
                    or (change and _LESS_AFTER.match(text, nxt.end()))
                )
            ):
                end = share(start, nxt.end(), 0.25)
            elif nxt is not None and nkind == "half" and value == 1:
                end = share(start, nxt.end(), 0.5)
            elif not (step == 1 and kind == "U" and value == 1):
                fold = found[j - 1]["tail"] or ""
                said = "times" if fold.endswith("fold") else "dozen" if state == "D" else "count"
                add(start, end, value, said)
            elif _PERCENT_AFTER.match(text, end):
                add(start, end, value)  # "one percent"; "one" alone is no count
        elif kind == "O":
            article = before(_A_BEFORE, start) is not None
            change = before(_CHANGE_BEFORE, start)
            by = change is not None and change["word"].casefold() == "by"
            given = change is not None and change["article"] is not None
            if value >= 4:
                if article or by:
                    end = share(start, end, 1 / value, value)
                else:
                    # A fact may call the fourth quarter "Q4".
                    named = value == 4 and _QUARTER_AFTER.match(text, end)
                    out.append(
                        WordNumber(
                            here.group(),
                            (start, end),
                            (value,),
                            (),
                            ("rank",),
                            False,
                            ("q4",) if named else (),
                        )
                    )
            elif value == 3 and (article or by or given) and alone(end, given):
                # Not "a third-year thesis", "a third office" or "by a third party".
                end = share(start, end, 1 / 3)
        elif kind == "half":
            end = half(start, end)
        elif kind == "quarter":
            # "by quarter" is a way of sorting, and "in a quarter" a time: "by a quarter" and
            # "in a quarter the time" are the fraction.
            article = before(_A_BEFORE, start) is not None
            change = before(_CHANGE_BEFORE, start)
            given = change is not None and change["article"] is not None
            by = given and change is not None and change["word"].casefold() == "by"
            of_some = article and _OF_SOME_AFTER.match(text, end)
            less = given and _LESS_AFTER.match(text, end)
            if _SCALE_AFTER.match(text, end) or by or of_some or less:
                end = share(start, end, 0.25)
        elif kind == "times":
            # "twice as fast", "twice a week"; at the end of a clause it counts nothing
            # ("never needed to be told twice").
            if _WORD_AFTER.match(text, end):
                add(start, end, value, kind)
        elif kind == "couple" and before(_A_BEFORE, start) and _OF_AFTER.match(text, end):
            add(start, end, value, kind)
        # Past every word the number took in.
        i += step
        while i < len(found) and found[i].start() < end:
            i += 1
    out.sort(key=lambda w: w.span)
    # "from forty to sixty percent": the first is a percentage too.
    for at in range(len(out) - 1, 0, -1):
        between = text[out[at - 1].span[1] : out[at].span[0]]
        if out[at].percent and not out[at - 1].percent and _RANGE.fullmatch(between):
            out[at - 1] = replace(out[at - 1], percent=True)
    return [
        replace(w, rough=True)
        if w.kinds[0] in ("count", "dozen") and before(_ROUGHLY_BEFORE, w.span[0])
        else w
        for w in out
    ]


def read_said(text: str) -> list[WordNumber]:
    """What a fact's words say of amounts: its numbers in words, and "halved" for a half,
    "doubled" for twice, so that a line may say "cut it in half" of a fact that "halved" it."""
    out = read_words(text)
    for verb in _VERB.finditer(text):
        value = _VERB_AMOUNTS[verb.group().casefold()]
        shares, kind = ((50.0,), "share") if value < 1 else ((), "times")
        out.append(WordNumber(verb.group(), verb.span(), (value,), shares, (kind,)))
    return out
