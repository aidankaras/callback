"""The grounding gate.

A bullet is admissible only when every number, entity and date it states is
*derivable* from the facts it cites: present literally (after the numeric
normalisation `core.checks.numbers` already does), recomputable from a
declared derivation, a known alias of a cited entity, or inside the span of
the cited dates. Containment — "does this string appear in a fact?" — is not
enough: a resume routinely restates a stored figure in rounded or aggregated
form ("1.2M records" for a stored `1_200_000`), computes a percentage or a
headcount the facts only imply, or refers to a technology by its common
alias. A containment check rejects all of those, and a gate that refuses
truthful text teaches the person using it that the tool is broken — which is
worse than the gate occasionally missing a genuine fabrication.

Entity checking has two tiers. A known technology (matched against the
alias table case-insensitively) or an "identifier-shaped" token -- one that
contains a digit, `+`, `#` or `.`, or is 2-6 letters all in capitals --
must appear among the cited facts' entities, through the alias table. The
facts' text does not back it: a mention is not use ("migrated off AWS"), and
a technology name that is also an English word ("R", "Spark") would be backed
by prose. A token the text does state fails with a message saying to list it
in the fact's entities.

Every other capitalised word that does not begin a sentence -- a company, a
client, an award, a title -- must appear as a whole word somewhere in what
the cited facts state (their text, entities, organization, title or
location). A capital mid-sentence marks a name, and a name is a claim: an
invented partner, an award or a promotion reads exactly like ordinary prose
to a rule that checks only digits and acronyms. Sentence-initial words are
exempt because bullets begin with a capitalised verb, and so are tokens glued
to a preceding digit ("1.2M"), which the number rule owns.

Two rules cover what carries neither a digit nor a capital. A short list of
claim words -- award, patent, promoted, founded, valedictorian, doubled,
hundreds, "led a team" and the like (`_CLAIM_PHRASES`) -- must be stated in a
cited fact. A spelled-out number ("twelve") must match a cited quantity or
appear in a fact's words. What remains unchecked is ordinary verbs and
nouns: "led" and "helped with" are not distinguished.

A hyphenated compound ("S3-backed") is checked one hyphen-split component
at a time when the whole token isn't itself a table entry, because `-` has
to stay part of a token for entries like "scikit-learn" to match as a
whole. Every component that is itself checkable must be cited -- accepting
on any single component's match would let a hyphen hide an uncited
technology sitting next to a cited one ("S3-H100" passing on "S3" alone
even though "H100" is not cited, when the space-separated form of the same
claim would correctly fail). A capitalised component ("Redshift") falls to
the name rule like any other capitalised word.

A quantity recorded with a percent unit never backs a plain count, and a
quantity recorded with any other unit never backs a percentage; a quantity
with no unit may back either.

Number matching is by value, against the union of every cited fact's
numbers and derivations — not by which occurrence in the text a value came
from. A bullet with two independent claims that happen to share a value
("cut errors 42% while onboarding 42 new accounts") grounds both from a
single stored `42`, even if only one of the two was ever meant to cite it.
Per-occurrence linkage between a specific span of text and a specific fact
is out of scope here.

Entities are canonicalised on this module's side of the comparison too
(`canonicalize(e) for e in f.entities`), even though `Fact.entities` is
documented as already canonical at write time — a defensive redundancy,
not a second source of truth, so a `Fact` built without going through the
normal write path still compares correctly.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from enum import StrEnum

from core.aliases import ALIAS_TABLE, canonicalize
from core.checks.derive import DerivationError, compute, date_hull
from core.checks.numbers import parse_numbers, values_match
from core.profile.models import Fact
from core.resume.models import carries_content

_MONTHS = {
    m: i
    for i, m in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"],
        start=1,
    )
}
_YEAR_MONTH = re.compile(
    r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{4})\b", re.IGNORECASE
)

# Candidate entity tokens: any letter-led run of word characters plus the
# punctuation an identifier can legitimately contain ("C++", "3.12").
_TOKEN = re.compile(r"[A-Za-z][\w+#.-]*")

# A token is "identifier-shaped" when it contains a digit, '+', '#' or '.'
# and starts with a capital letter ("S3", "C++"), or is 2-6 letters that are
# all capitals ("GREET"). The capital-letter requirement on the first branch
# is load-bearing: without it, a lowercase percentile like "p99" would match
# (it contains a digit) and get flagged as an unknown entity, failing a
# truthful latency bullet that never claimed p99 was a tool.
_SHAPED = re.compile(r"^(?=.*[\d+#.])[A-Z][\w+#.-]*$|^[A-Z]{2,6}$")

# A bare year is treated as plausibly date-shaped only in this range; outside
# it, digits are almost certainly a quantity rather than a calendar year.
_YEAR_MIN, _YEAR_MAX = 1900.0, 2100.0

# Falling in [_YEAR_MIN, _YEAR_MAX] is necessary but not sufficient for a bare
# number to be read as a year: "Cut the $2020 licensing cost", "Reduced spend
# by 2020 dollars" and "Handled 2020 tickets" are all ordinary quantities
# that happen to fall in that range, not years, and must still be sourced
# like any other number. What decides it is the text immediately around the
# digits, checked in plain Python rather than folded into one regex.
#
# A single combined pattern was tried and rejected three times before this
# one: matching the surrounding words in the same regex as the digits
# *consumes* those words, so "from 2018 to 2024" only ever yields a match for
# "2018" — the engine can't also start a second match at "2024" once "to" has
# been eaten by the first. And a bare `to` preposition is not safe to add to
# fix that, because "to" is also the ordinary preposition in "improved
# throughput to 1999 requests per second", where treating "to <year-shaped
# number>" as a range would wrongly exempt the 1999 from being sourced. `to`
# is therefore only ever recognised as part of an explicit range already
# anchored by a year on the other side (`_RANGE_BEFORE`/`_RANGE_AFTER`), never
# as a standalone preposition (contrast `_PREP_BEFORE`, which excludes it).
_PREP_BEFORE = re.compile(
    r"(?<![A-Za-z])(?:from|since|until|through|thru|in|during)\s+$", re.IGNORECASE
)
_MONTH_BEFORE = re.compile(
    r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+$", re.IGNORECASE
)
# The en dash literal in each pattern is a real range separator a resume may
# use (e.g. two years written with a spaced en dash), not a stand-in for a
# hyphen ruff mistook it for.
_RANGE_AFTER_RE = r"^\s*(?:-|–|—|to|through)\s*(?:19|20)\d{2}\b"  # noqa: RUF001
_RANGE_BEFORE_RE = r"(?:19|20)\d{2}\s*(?:-|–|—|to|through)\s*$"  # noqa: RUF001
_RANGE_AFTER = re.compile(_RANGE_AFTER_RE, re.IGNORECASE)
_RANGE_BEFORE = re.compile(_RANGE_BEFORE_RE, re.IGNORECASE)


class Verdict(StrEnum):
    """The outcome of grounding a bullet (or a whole document) against its facts."""

    PASS = "pass"
    DERIVED_VERIFIED = "derived_verified"
    ALIAS_MATCH = "alias_match"
    FAIL = "fail"


class FindingKind(StrEnum):
    """Every reason `check_bullet` can attach to a `Finding`.

    A `StrEnum` member compares equal to its string form, so existing call
    sites and tests that compare `finding.kind == "unresolved_number"`
    continue to work unchanged against a member of this enum.
    """

    MISSING_SOURCE = "missing_source"
    UNSELECTABLE_FACT = "unselectable_fact"
    INVALID_DERIVATION = "invalid_derivation"
    UNRESOLVED_NUMBER = "unresolved_number"
    UNKNOWN_ENTITY = "unknown_entity"
    UNRESOLVED_DATE = "unresolved_date"
    UNSUPPORTED_NAME = "unsupported_name"
    UNSUPPORTED_CLAIM_WORD = "unsupported_claim_word"
    EMPTY_BULLET = "empty_bullet"
    EMPTY_DOCUMENT = "empty_document"


@dataclass(frozen=True)
class Finding:
    """A single reason a bullet failed to ground, or a note on how it passed.

    `bullet_index` is `-1` for a finding about the document as a whole
    rather than any one bullet -- today only `EMPTY_DOCUMENT`.
    """

    bullet_index: int
    kind: FindingKind
    detail: str


def iso_month_dates(text: str) -> list[str]:
    """Extract "Mon YYYY" style mentions as ISO month strings ("2024-06")."""
    return [f"{year}-{_MONTHS[month.lower()[:3]]:02d}" for month, year in _YEAR_MONTH.findall(text)]


def _looks_like_year(value: float) -> bool:
    return _YEAR_MIN <= value <= _YEAR_MAX and value.is_integer()


def _year_context(text: str, span: tuple[int, int]) -> bool:
    """True when the text surrounding `span` marks the number there as a year.

    Checked against the text before the number (a date preposition or month
    name immediately preceding it, or a year-dash/`to`/`through` immediately
    preceding it) or the text after it (a dash/`to`/`through` immediately
    followed by another year). See the module-level comment above
    `_PREP_BEFORE` for why this can't be one regex over the whole span.
    """
    before, after = text[: span[0]], text[span[1] :]
    return bool(
        _PREP_BEFORE.search(before)
        or _MONTH_BEFORE.search(before)
        or _RANGE_BEFORE.search(before)
        or _RANGE_AFTER.match(after)
    )


def _year_within_hull(value: float, start: str | None, end: str | None) -> bool:
    """Compare a bare year against the hull as integers, not ISO strings.

    `date_hull` compares ISO strings lexicographically, which makes a
    year-only date unable to win a max comparison against a same-year
    month-precision date. Comparing the bare year as an integer against the
    year components of the hull sidesteps that precision mismatch entirely.

    A missing bound is open, as in the month check: `end` is None for an
    ongoing role. With neither bound the facts carry no dates, and a year
    cannot be grounded in them.
    """
    if start is None and end is None:
        return False
    year = int(value)
    return (start is None or int(start[:4]) <= year) and (end is None or year <= int(end[:4]))


def checkable_entity_tokens(text: str) -> list[str]:
    """Every token worth checking against the cited entities — see module docstring."""
    return [token for _, token in _checkable_tokens(text)]


def _checkable_tokens(text: str) -> list[tuple[int, str]]:
    """Those tokens, each with where it starts."""
    # A trailing full stop ends the sentence, not the token: "Python." is
    # Python, and would otherwise look identifier-shaped for its "." and
    # match no entity. Internal dots ("3.12", "Node.js") are kept.
    found = list(_TOKEN.finditer(text))
    tokens = [m.group().rstrip(".") for m in found]
    return [
        (found[position].start(), t)
        for position, t in enumerate(tokens)
        if t
        and not _abbreviation_letter(text, found, position)
        and (t.lower() in ALIAS_TABLE or _SHAPED.match(t) or _names_a_technology(t))
    ]


def _abbreviation_letter(text: str, found: Sequence[re.Match[str]], position: int) -> bool:
    """Whether the token at `position` is a single letter of an ampersand
    abbreviation ("R&D", "M&A") rather than a word of its own.

    Only a letter written against the ampersand counts, and only when what
    stands on the ampersand's other side is a single letter too: "R&D" is a
    department, while "R&Stata", "Python&R" and "Python & R" are two tools,
    and the one-letter entry "R" must still be cited there. Asking instead
    whether the neighbour is a table entry would excuse the letter beside
    every tool the table has not heard of.

    What this cannot tell apart is two one-letter languages written the same
    way: "C&R" reads as an abbreviation, and R goes unchecked there.
    """
    here = found[position]
    # The letter itself: a token keeps the full stop that ends its sentence
    # ("M&R."), so it is split off here. The caller strips its own copy of
    # the token, which never reaches this function.
    if len(re.split(r"[-.]", here.group(), maxsplit=1)[0]) != 1:
        return False
    neighbours: list[str] = []
    if position > 0 and text[found[position - 1].end() : here.start()] == "&":
        neighbours.append(found[position - 1].group())
    if position + 1 < len(found) and text[here.end() : found[position + 1].start()] == "&":
        neighbours.append(found[position + 1].group())
    # The letter itself, of a neighbour such as "D." or "D-focused".
    letters = [re.split(r"[-.]", n, maxsplit=1)[0] for n in neighbours]
    return bool(letters) and all(len(letter) == 1 for letter in letters)


def _whole(name: str) -> re.Pattern[str]:
    """`name` as a whole run of text: neither neighbour is a letter or a digit,
    so "8-K" is not found inside "18-K" nor "SHA-256" inside "SHA-2560"."""
    return re.compile(rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])", re.IGNORECASE)


# A name that opens with a digit is spelled like a quantity, so more is asked of it. It can't be
# an amount where the letters joined to the digits are a hyphen and a capital ("7-Eleven", "8-K")
# or a word of three or more in both cases ("23andMe", "1Password"), unless they scale, multiply
# or measure ("3-Million", "5GHz", "10xFaster").
_NOT_AN_AMOUNT = re.compile(
    r"\d[\d.,]*(?:-(?=[A-Z])|(?=[A-Za-z]*[a-z])(?=[A-Za-z]*[A-Z])(?=[A-Za-z]{3}))(?P<word>[A-Za-z]+)"
)
_MEASURE = re.compile(
    r"(?:mm|mn|mio|mil|bn|tn|hundred|thousand|million|billion|trillion|dozen|fold|time|percent|pct"
    r"|second|sec|minute|min|hour|hr|day|week|month|quarter|year|yr"
    r"|[kmgtpe]?i?(?:bit|byte|b)(?:ps)?|[kmgt]?(?:hz|wh?|flop|pixel|token)"
    r"|(?:kilo|centi|milli|micro|nano)?(?:meter|metre|gram|liter|litre)|[kcmn]m|[km]g"
    r"|mile|foot|feet|inch|yard|acre|pound|lb|ton|tonne|gallon|degree|dollar|euro|point|page"
    r"|person|people|user|member)s?",
    re.IGNORECASE,
)
_SCALED_WORD = re.compile(r"(?:[KkMmBbTtXx]|[Bb]n)[A-Z]")
# What must not touch such a name: a longer number or word, a sign or a currency before it, and
# after it anything that would make it one. "ex-3M" and "non-3M" are the name; "2-3M" is a range.
# A currency sign counts with a space after it too, which no lookbehind can say (`_priced`).
_NOT_BEFORE = r"(?<![\w.,+\u00ad\u2010-\u2015\u2043\u2212\ufe58\ufe63\uff0d])(?<![^A-Za-z]-)(?<!^-)"
_NOT_AFTER = r"(?![\w%+])"
# "3M" is a company and three million, and the words around it don't settle which: "at 3M" may be
# a price. So such a name counts only in a spelling that no amount has.
# Whatever a hyphen is typed as, an en dash included, "3M Company-wide" is an amount. An em
# dash joins clauses: "at 3M Company\u2014then sold it".
_HYPHENS = r"\-\u00ad\u058a\u2010-\u2013\u2043\u2212\ufe63\uff0d"
_COMPANY_WORD = rf"\s+(?:Company|Corporation|Co\.)(?![\w{_HYPHENS}])"
_AS_A_NAME = rf"(?:(?=['\u2019]s(?!\w))|{_COMPANY_WORD})"
# A fact may list "3M Co" without its full stop; a line may not write it so.
_LIKE_AN_AMOUNT = re.compile(rf"(\d[\d.,]*[A-Za-z]+)(?:{_COMPANY_WORD}|\s+Co)?")


def _cannot_be_an_amount(name: str) -> bool:
    found = _NOT_AN_AMOUNT.match(name)
    if found is None:
        return False
    word = found["word"]
    return _MEASURE.fullmatch(word) is None and _SCALED_WORD.match(word) is None


def _like_an_amount(name: str) -> str | None:
    """The "3M" of a listed "3M" or "3M Company", when it could be an amount as well."""
    found = None if _cannot_be_an_amount(name) else _LIKE_AN_AMOUNT.fullmatch(name)
    return found[1] if found else None


def _priced(text: str, start: int) -> bool:
    """Whether a currency sign, any there is, stands before `start`."""
    before = text[:start].rstrip()
    return bool(before) and unicodedata.category(before[-1]) == "Sc"


def _digit_led_spans(text: str, name: str) -> list[tuple[int, int]]:
    """Where `text` states `name`, which opens with a digit, as a name and not as an amount.

    A name such as "12 People" is a number and what it counts, so it is found nowhere."""
    # The same letters in the same case: "3m" is metres.
    if _cannot_be_an_amount(name):
        pattern = re.escape(name) + _NOT_AFTER
    elif short := _like_an_amount(name):
        pattern = re.escape(short) + _AS_A_NAME
    else:
        return []
    return [
        found.span()
        for found in re.finditer(_NOT_BEFORE + pattern, text)
        if not _priced(text, found.start())
    ]


def listed_name_spans(text: str, sources: Sequence[Fact]) -> list[tuple[int, int]]:
    """Where `text` states a listed name whose own digits or letters the rules would
    misread: the digits of "SHA-256", "Form 4" or "7-Eleven" are no quantity the bullet
    claims, and "AT" in "AT&T" is no acronym.

    A name counts only when a cited fact gives it whole. One that opens with a
    letter and holds a digit must stand in the fact's `entities` and in its
    text: the first makes it a name rather than a phrase that happens to hold a
    number, the second ties it to words the candidate read. One that opens with
    a digit, or holds an ampersand, is most often the employer's own, so
    `entities` or `organization` is enough; the review shows both. With an
    ampersand and a digit ("P&L 5M") it must stand in the fact's text as well.

    Someone who worked at 3M has not saved "$3M" or served "3M people", so a
    name that could itself be an amount counts only as "3M's" or with a company
    word after it, "3M Company" (`_digit_led_spans`).

    The spans are of the name's own occurrences. `check_bullet` excuses a
    number only when the whole of it, magnitude and currency sign included,
    lies inside one: "Form 4 million" states four million, which no name
    holds, and the same digits standing elsewhere in the bullet are a
    quantity like any other.
    """
    spans: list[tuple[int, int]] = []
    for fact in sources:
        names = {(e.strip(), True) for e in fact.entities}
        names.add(((fact.organization or "").strip(), False))
        for name, listed in sorted(names):
            if name[:1].isdigit():
                spans.extend(_digit_led_spans(text, name))
            elif "&" in name:
                exact = rf"(?<![\w&]){re.escape(name)}(?![\w&])"
                if any(c.isdigit() for c in name) and not re.search(exact, fact.text):
                    continue
                spans.extend(found.span() for found in re.finditer(exact, text))
            elif listed and name[:1].isalpha() and any(c.isdigit() for c in name):
                pattern = _whole(name)
                if pattern.search(fact.text):
                    spans.extend(found.span() for found in pattern.finditer(text))
    return spans


def _inside(start: int, end: int, spans: Sequence[tuple[int, int]]) -> bool:
    return any(a <= start and end <= b for a, b in spans)


def _what_to_write(text: str, start: int, sources: Sequence[Fact]) -> str | None:
    """What to write in place of the listed name at `start`, refused because it opens with a
    digit and may be an amount; `None` when no such name stands there."""
    companies: set[str] = set()
    others: set[str] = set()
    for fact in sources:
        named = (fact.organization or "").strip()
        for name in {named, *(e.strip() for e in fact.entities)}:
            # Digits alone are no name to leave out.
            if not re.match(r"\d.*[A-Za-z]", name) or _cannot_be_an_amount(name):
                continue
            short = _like_an_amount(name)
            if short is None:
                if re.match(re.escape(name) + r"(?!\w)", text[start:]):
                    return (
                        f"a listed name such as {name!r} can't be told from an amount, so "
                        "write the line without the name"
                    )
            elif name == named or name != short:
                companies.add(short)
            else:
                others.add(short)
    written = re.match(r"\d[\d.,]*[A-Za-z]+(?!\w)", text[start:])
    if written is None or written.group() not in companies | others:
        return None
    if (name := written.group()) in companies:
        return f'it reads as an amount, so for the name write "{name} Company" or "{name}\'s"'
    # "3M" may be the employer and "3D" is none; the entities alone don't say.
    return (
        "it reads as an amount. If it is a company's name, put the word Company right after it; "
        "if it is not, say it without the digits"
    )


def _unlisted_name(
    text: str, start: int, sources: Sequence[Fact], known: Collection[str]
) -> str | None:
    """A word such as "7-Eleven" at `start` that a cited fact's text states and none lists."""
    found = re.match(r"\d[\d.,]*-?[A-Za-z][\w-]*", text[start:])
    if found is None or not any(c.isupper() for c in found.group()) or found.group() in known:
        return None
    word = found.group()
    whole = _NOT_BEFORE + re.escape(word) + _NOT_AFTER
    return word if any(re.search(whole, f.text) for f in sources) else None


def _joined_by_ampersand(text: str, start: int, token: str) -> str | None:
    """The whole of a name such as "AT&T" when `token` is a part of it that no tool is called,
    so that a finding names what has to be listed rather than "AT"."""
    if token.lower() in ALIAS_TABLE:
        return None
    for found in re.finditer(r"[A-Z]+(?:&[A-Z]+)+(?!\w)", text):
        if _inside(start, start + len(token), [found.span()]):
            return found.group()
    return None


def _names_a_technology(token: str) -> bool:
    # "AWS-hosted" is neither a table entry nor identifier-shaped as a whole,
    # so without this a suffix would hide an uncited technology. Only a
    # component that is itself a table entry of two or more letters counts:
    # the shape rule would also catch "US-based", and the one-letter entry
    # "R" would catch "R-squared", both ordinary English.
    return any(len(p) >= 2 and p.lower() in ALIAS_TABLE for p in token.split("-"))


def _miss_detail(label: str, part: str, fact_text: str) -> str:
    # A token the cited fact's own text states is usually a drafting gap in
    # the fact, not an invention in the bullet. It still fails -- a mention
    # is not use ("migrated off AWS") -- but the message names the fix.
    if _has_words(part, fact_text):
        return (
            f"{label} is in a cited fact's text but not its entities; add it there "
            "if that fact shows it in use"
        )
    return f"{label} appears in no cited fact"


_PERCENT_UNITS = frozenset({"%", "percent", "pct", "percentage"})


def _is_percent(unit: str | None) -> bool:
    return unit is not None and unit.strip().casefold() in _PERCENT_UNITS


def _is_count(unit: str | None) -> bool:
    """A unit that is present and is not a percent: a percent claim cannot
    rest on it. A quantity with no unit may back either kind of claim."""
    return unit is not None and not _is_percent(unit)


# Words that assert something a reader will take as a specific claim --
# recognition, rank, ownership, scale -- and that the number and entity rules
# cannot see because they carry no digit and no capital. Each must be stated
# in a cited fact. Deliberately a short, readable list: every entry is a word a
# resume uses to inflate, not a word it uses to describe.
_CLAIM_PHRASES = (
    r"awards?",
    r"awarded",
    r"patents?",
    r"patented",
    r"promoted",
    r"promotion",
    r"(?:co-?)?founded",
    r"(?:co-?)?founder",
    r"scholar",
    r"scholarship",
    r"valedictorian",
    r"salutatorian",
    r"summa cum laude",
    r"magna cum laude",
    r"cum laude",
    r"honou?rs",
    r"dean's list",
    r"doubled",
    r"tripled",
    r"quadrupled",
    r"halved",
    r"tenfold",
    r"dozens",
    r"hundreds",
    r"thousands",
    r"millions",
    r"billions",
    # Rank words only in the phrases that make them a rank: "first-pass" and
    # "best practices" are ordinary wording.
    r"first to",
    r"first[- ]ever",
    r"first[- ](?:place|prize|author)",
    r"sole (?:owner|author|developer|engineer|maintainer|contributor)",
    r"best[- ](?:paper|in[- ]class|performing|ranked)",
    r"head of",
    r"led a team",
    r"managed a team",
    # A relationship with the reader -- "we met", "Alex referred me" -- is a
    # claim about the candidate's history like any other.
    # "met every deadline" and "introduced caching" describe work, not people.
    r"(?:we|i|you) met",
    r"met (?:with|at|through)",
    r"suggested",
    r"referred",
    r"referral",
    r"introduced (?:me|us|by)",
    r"recommended",
    r"mutual",
    r"reach(?:ed)? out",
)
_CLAIM_WORDS = re.compile(
    r"(?<![\w'])(?:" + "|".join(_CLAIM_PHRASES) + r")(?![\w'])", re.IGNORECASE
)

_NUMBER_WORDS: dict[str, float] = {
    w: float(n)
    for n, w in enumerate(
        [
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
            "twenty",
        ]
    )
} | {
    "thirty": 30.0,
    "forty": 40.0,
    "fifty": 50.0,
    "sixty": 60.0,
    "seventy": 70.0,
    "eighty": 80.0,
    "ninety": 90.0,
    "dozen": 12.0,
    "hundred": 100.0,
    "thousand": 1_000.0,
    "million": 1_000_000.0,
}
# "one" is excluded: "one of the", "one-off" and "no one" are not quantities.
_NUMBER_WORD = re.compile(
    r"(?<![\w-])(" + "|".join(w for w in _NUMBER_WORDS if w != "one") + r")(?![\w-])",
    re.IGNORECASE,
)

_MONTH_AND_DAY_NAMES = frozenset(
    [
        "january",
        "february",
        "march",
        "april",
        "may",
        "june",
        "july",
        "august",
        "september",
        "october",
        "november",
        "december",
        "jan",
        "feb",
        "mar",
        "apr",
        "jun",
        "jul",
        "aug",
        "sep",
        "sept",
        "oct",
        "nov",
        "dec",
        "monday",
        "tuesday",
        "wednesday",
        "thursday",
        "friday",
        "saturday",
        "sunday",
    ]
)
# Characters after which a capitalised word may be the first of a sentence, so
# its capital says nothing about it being a name. Only sentence-ending
# punctuation counts: a semicolon, colon or dash joins clauses inside one
# bullet, so "in Python; Google adopted it" names Google mid-sentence. An
# opening bracket or quote is not a break either.
_SENTENCE_BREAK = ".!?"
# A list marker left at the start of a bullet: the word after it is the first.
_LEADING_MARKERS = frozenset("-*\u2013\u2014\u2022")


def _support_corpus(sources: Sequence[Fact]) -> str:
    """Everything the cited facts state in words, normalised for matching."""
    parts: list[str] = []
    for f in sources:
        parts.append(f.text)
        parts.extend(f.entities)
        parts.extend(v for v in (f.organization, f.title, f.location) if v)
    return " ".join(" ".join(parts).casefold().split())


def _has_words(phrase: str, corpus: str) -> bool:
    # The bullet's tokenizer stops at an apostrophe ("Moody's" -> "Moody")
    # while the corpus keeps it, so a lookahead forbidding an apostrophe would
    # reject a name the cited fact states verbatim. A possessive "'s" is
    # therefore allowed to follow the match.
    pattern = (
        r"(?<![\w'])" + re.escape(" ".join(phrase.casefold().split())) + r"(?:['\u2019]s)?(?![\w'])"
    )
    return re.search(pattern, corpus) is not None


def states(phrase: str, sources: Sequence[Fact]) -> bool:
    """Whether the cited facts state `phrase` in words."""
    return _has_words(phrase, _support_corpus(sources))


def is_name_exempt(word: str) -> bool:
    """Whether a capitalised `word` is another rule's to judge: a month or a day
    (the date rule), a known technology or an identifier (the entity rule), or "I" or "A"."""
    return (
        word.casefold() in _MONTH_AND_DAY_NAMES
        or word in {"I", "A"}
        or word.lower() in ALIAS_TABLE
        or _SHAPED.match(word) is not None
    )


def _unsupported_names(
    text: str, corpus: str, cited_entities: set[str], listed: Sequence[tuple[int, int]]
) -> list[str]:
    """Capitalised words, other than a sentence's first, absent from the cited facts.

    A capital mid-sentence marks a name -- a client, a partner, an award, a
    title -- and a name is a claim. The first word of a sentence is exempt,
    because bullets begin with a capitalised verb. Tokens the entity rule
    already checks (known technologies, identifier-shaped tokens) and month
    and day names (the date rule's) are left to those rules.
    """
    unsupported: list[str] = []
    for match in _TOKEN.finditer(text):
        word = match.group().rstrip(".")
        if not word or not word[0].isupper():
            continue
        if _inside(match.start(), match.start() + len(word), listed):
            continue
        if match.start() and text[match.start() - 1].isalnum():
            # Glued to what precedes it: a magnitude ("1.2M") or part of an
            # identifier, which the number and entity rules own.
            continue
        before = text[: match.start()].rstrip()
        if not before or before[-1] in _SENTENCE_BREAK or set(before) <= _LEADING_MARKERS:
            continue
        for part in (p for p in word.split("-") if p and p[0].isupper()):
            if is_name_exempt(part):
                continue
            if _has_words(part, corpus) or canonicalize(part) in cited_entities:
                continue
            unsupported.append(part)
    return unsupported


def _number_findings(text: str, sources: Sequence[Fact], index: int) -> tuple[list[Finding], bool]:
    """Every number in `text` that no cited quantity, derivation or date backs,
    and whether any number needed a recomputed derivation."""
    findings: list[Finding] = []
    used_derivation = False
    quantities = [q for f in sources for q in f.numbers.values()]
    percent_values = {q.value for q in quantities if not _is_count(q.unit)}
    count_values = {q.value for q in quantities if not _is_percent(q.unit)}

    derived_values: set[float] = set()
    for f in sources:
        for derivation in f.derived:
            try:
                derived_values.add(compute(derivation, sources))
            except DerivationError as exc:
                # A broken derivation names a defect in the profile's own
                # data, not an unresolved number in the bullet's text, so it
                # gets a finding kind of its own rather than being folded
                # into `unresolved_number`.
                findings.append(
                    Finding(
                        index,
                        FindingKind.INVALID_DERIVATION,
                        f"derivation {derivation.label!r} could not be recomputed: {exc}",
                    )
                )

    start, end = date_hull(sources)

    names = listed_name_spans(text, sources)
    given = {n for f in sources for n in (*f.entities, f.organization) if n}
    known = {n for n in given if any(c.isalpha() for c in n)}
    for number in parse_numbers(text):
        if _inside(*number.span, names):
            continue
        # A quantity recorded as a percent never backs a plain count, so
        # "42 direct reports" cannot rest on a fact that says 42%.
        # A percentage's direction is carried by its verb ("cut churn by 15%"),
        # so it is compared by magnitude; a count's sign is part of its value.
        if number.is_percent:
            if any(
                values_match(abs(number.value), abs(v), step=number.step) for v in percent_values
            ):
                continue
        elif any(values_match(number.value, source, step=number.step) for source in count_values):
            continue
        # A percentage is compared against the *magnitude* of a derived
        # value: the sign of a `pct_change` derivation only reflects the
        # order its two inputs were cited in, not whether the underlying
        # change was an increase or a reduction, so comparing signed values
        # would reject a truthful "increased X 50%" bullet whenever the
        # derivation happened to be phrased as before/after.
        claimed = abs(number.value) if number.is_percent else number.value
        derived_pool = (
            (abs(v) for v in derived_values) if number.is_percent else iter(derived_values)
        )
        if any(values_match(claimed, source, step=number.step) for source in derived_pool):
            used_derivation = True
            continue
        if (
            _looks_like_year(number.value)
            and _year_context(text, number.span)
            and _year_within_hull(number.value, start, end)
        ):
            continue
        detail = f"{number.raw!r} is not derivable from the cited facts"
        if advice := _what_to_write(text, number.span[0], sources):
            detail += f"; {advice}"
        elif name := _unlisted_name(text, number.span[0], sources, known):
            detail += (
                f"; {name!r} is in a cited fact's text: if it is a name, add it to the entities"
            )
        findings.append(Finding(index, FindingKind.UNRESOLVED_NUMBER, detail))
    return findings, used_derivation


def _entity_findings(text: str, sources: Sequence[Fact], index: int) -> tuple[list[Finding], bool]:
    """Every technology or identifier-shaped token the cited facts' entities do
    not list, and whether any needed alias resolution."""
    findings: list[Finding] = []
    used_alias = False
    cited_entities = {canonicalize(e) for f in sources for e in f.entities}
    # The facts' prose alone, not their structured fields: the fix a miss
    # message names is only right when the prose states the token.
    fact_text = " ".join(" ".join(f.text for f in sources).casefold().split())
    names = listed_name_spans(text, sources)
    for start, token in _checkable_tokens(text):
        if _inside(start, start + len(token), names):
            continue
        joined = _joined_by_ampersand(text, start, token)
        if joined:
            findings.append(
                Finding(
                    index,
                    FindingKind.UNKNOWN_ENTITY,
                    _miss_detail(f"{token!r} (part of {joined!r})", joined, fact_text),
                )
            )
            continue
        canonical = canonicalize(token)
        if canonical in cited_entities:
            if canonical != token:
                used_alias = True
            continue
        # The token as a whole doesn't match, but it may be a hyphenated
        # compound built around a cited entity ("S3-backed"). `_TOKEN`
        # deliberately keeps '-' as part of a token (needed intact for
        # table entries like "scikit-learn", tried above as a whole), so a
        # compound is only recovered here by splitting on '-'.
        #
        # Every *checkable* component must match — not just one of them.
        # Accepting on any single component match would let a hyphen hide
        # an uncited technology sitting next to a cited one: "S3-H100"
        # would pass on "S3" alone even though "H100" (identifier-shaped
        # in its own right) is not cited, while the same claim written with
        # a space ("S3 H100") is correctly rejected. A component that is
        # not itself checkable ("backed", "Redshift" — no digit, no
        # all-caps shape, no alias-table entry) is ignored, exactly as it
        # would be as a standalone word: "S3-Redshift" passes on "S3" alone
        # for the same reason "S3 Redshift" does, which is the documented
        # entity-detection limitation, not a hole specific to hyphens.
        if "-" in token:
            parts = [p for p in token.split("-") if p]
            checkable_parts = [p for p in parts if p.lower() in ALIAS_TABLE or _SHAPED.match(p)]
            if checkable_parts:
                missing = [p for p in checkable_parts if canonicalize(p) not in cited_entities]
                if not missing:
                    if any(canonicalize(p) != p for p in checkable_parts):
                        used_alias = True
                    continue
                for part in missing:
                    findings.append(
                        Finding(
                            index,
                            FindingKind.UNKNOWN_ENTITY,
                            _miss_detail(f"{part!r} (component of {token!r})", part, fact_text),
                        )
                    )
                continue
            # No component of the hyphenated token is itself checkable
            # (e.g. "scikit-learn" split into "scikit" and "learn", neither
            # a known technology nor identifier-shaped on its own) — there
            # is no compound to recover, so this falls through to the
            # whole-token miss below.

        findings.append(
            Finding(
                index,
                FindingKind.UNKNOWN_ENTITY,
                _miss_detail(f"{token!r} (canonical form {canonical!r})", token, fact_text),
            )
        )
    return findings, used_alias


def _word_findings(text: str, sources: Sequence[Fact], index: int) -> list[Finding]:
    """Names, claim words and spelled-out numbers the cited facts do not state."""
    findings: list[Finding] = []
    cited_entities = {canonicalize(e) for f in sources for e in f.entities}
    all_values = {q.value for f in sources for q in f.numbers.values()}
    corpus = _support_corpus(sources)
    listed = listed_name_spans(text, sources)
    for word in _unsupported_names(text, corpus, cited_entities, listed):
        findings.append(
            Finding(index, FindingKind.UNSUPPORTED_NAME, f"{word!r} appears in no cited fact")
        )
    for claim in _CLAIM_WORDS.findall(text):
        if not _has_words(claim, corpus):
            findings.append(
                Finding(
                    index,
                    FindingKind.UNSUPPORTED_CLAIM_WORD,
                    f"claim {claim!r} is not stated in any cited fact",
                )
            )
    # "1.2 million" is one number, not a number and the word one million:
    # `parse_numbers` folds the word into the value, and its span covers it.
    folded = [n.span for n in parse_numbers(text)]
    for match in _NUMBER_WORD.finditer(text):
        if any(start <= match.start() and match.end() <= end for start, end in folded):
            continue
        word = match.group(0)
        value = _NUMBER_WORDS[word.casefold()]
        if not _has_words(word, corpus) and not any(values_match(value, v) for v in all_values):
            findings.append(
                Finding(
                    index,
                    FindingKind.UNRESOLVED_NUMBER,
                    f"{word!r} ({value:g}) is not derivable from the cited facts",
                )
            )
    return findings


def _date_findings(text: str, sources: Sequence[Fact], index: int) -> list[Finding]:
    """Every month-precision date in `text` outside the cited facts' span."""
    findings: list[Finding] = []
    start, end = date_hull(sources)
    # A year-precision bound covers the whole year: "2024" as an upper bound
    # is 2024-12, not 2024-01, and a plain string comparison makes every month
    # of that year fall outside it.
    low = f"{start}-01" if start is not None and len(start) == 4 else start
    high = f"{end}-12" if end is not None and len(end) == 4 else end
    for iso in iso_month_dates(text):
        if (low is not None and iso < low) or (high is not None and iso > high):
            findings.append(
                Finding(index, FindingKind.UNRESOLVED_DATE, f"{iso} falls outside {low}..{high}")
            )
    return findings


def check_bullet(
    text: str, sources: Sequence[Fact], *, index: int = 0
) -> tuple[Verdict, list[Finding]]:
    """Ground a single bullet's numbers, entities and dates against `sources`.

    Returns `Verdict.FAIL` with at least one `Finding` for any unresolved
    claim. Otherwise returns the strongest verdict that explains how the
    bullet passed: `DERIVED_VERIFIED` if any number needed a recomputed
    derivation, else `ALIAS_MATCH` if any entity needed alias resolution,
    else plain `PASS`.
    """
    if not carries_content(text):
        return Verdict.FAIL, [
            Finding(index, FindingKind.EMPTY_BULLET, "bullet has no letter or digit to ground")
        ]
    if not sources:
        return Verdict.FAIL, [Finding(index, FindingKind.MISSING_SOURCE, "bullet cites no fact")]

    unselectable = [f.id for f in sources if not f.selectable()]
    if unselectable:
        return Verdict.FAIL, [
            Finding(
                index,
                FindingKind.UNSELECTABLE_FACT,
                f"facts not confirmed by the user: {unselectable}",
            )
        ]

    findings, used_derivation = _number_findings(text, sources, index)
    entity_findings, used_alias = _entity_findings(text, sources, index)
    findings += entity_findings
    findings += _word_findings(text, sources, index)
    findings += _date_findings(text, sources, index)

    if findings:
        return Verdict.FAIL, findings
    if used_derivation:
        return Verdict.DERIVED_VERIFIED, []
    if used_alias:
        return Verdict.ALIAS_MATCH, []
    return Verdict.PASS, []


def check_document(
    bullets: Sequence[tuple[str, Sequence[Fact]]],
) -> tuple[Verdict, list[Finding]]:
    """Ground every bullet in a document, indexing each finding to its bullet.

    Fails the whole document if any bullet fails; otherwise reports the
    strongest verdict seen across all bullets (derived, then alias, then
    plain pass), so a document composed entirely of literal restatements is
    distinguished from one that leaned on recomputed derivations or aliases.

    A document with no bullets fails: every check below is per-bullet, so
    with nothing to iterate none of them fires, and a plain pass would be
    indistinguishable from a document whose every bullet was verified.
    """
    if not bullets:
        return Verdict.FAIL, [
            Finding(-1, FindingKind.EMPTY_DOCUMENT, "document has no bullets to ground")
        ]
    all_findings: list[Finding] = []
    verdicts: list[Verdict] = []
    for i, (text, sources) in enumerate(bullets):
        verdict, findings = check_bullet(text, sources, index=i)
        verdicts.append(verdict)
        all_findings.extend(findings)

    if Verdict.FAIL in verdicts:
        return Verdict.FAIL, all_findings
    if Verdict.DERIVED_VERIFIED in verdicts:
        return Verdict.DERIVED_VERIFIED, []
    if Verdict.ALIAS_MATCH in verdicts:
        return Verdict.ALIAS_MATCH, []
    return Verdict.PASS, []
