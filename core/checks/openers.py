"""The first word of a summary sentence: a name, an ordinary word, or neither for sure.

Grounding exempts a sentence's first word from its name rule, because the
capital there says nothing. For a bullet that costs little: bullets open with a
verb. A summary opens with who the person is, so "Google engineer who ..."
would put an employer nobody confirmed at the top of the page.

No program can tell every name from every word, so there are three answers. A
word the cited facts state is fine. One that is spelled as only a name is, that
is on `KNOWN_NAMES`, or that another stored fact gives as a name, is refused.
One on `ORDINARY` is passed. Every other capitalised word is reported for the person
to read, never passed in silence: that is what `unsure` is for, and why both lists can
stay short.

A small first letter settles less than it seems to: "eBay" and "ex-Google" start with
one. So each hyphened part is judged by itself, and a capital inside a part marks a name
as one at its start does. A part in small letters only is an ordinary word, unless it is
on `KNOWN_NAMES`; then it is reported and not refused, since "meta" is also a prefix.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from core.aliases import canonicalize
from core.checks.grounding import is_name_exempt, states
from core.profile.models import Fact


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


# Employers and schools a resume is likely to be inflated with. An aid, not the
# rule: a name that is not here is reported rather than refused.
KNOWN_NAMES = _words(
    """
    accenture adobe airbnb amazon anthropic apple berkeley bloomberg boeing caltech
    cambridge capgemini chase cisco citadel citigroup columbia cornell dartmouth databricks
    deloitte disney dropbox duke emory facebook fidelity github goldman google harvard
    honeywell infosys instagram intel jpmorgan kpmg lockheed lyft mastercard mckinsey meta
    microsoft moderna morgan nasa netflix nike northwestern nvidia openai oracle oxford
    palantir paypal pepsi pfizer pinterest princeton raytheon reddit salesforce samsung
    siemens snowflake sony spacex spotify stanford starbucks stripe tesla tiktok toyota
    twitter uber vanguard verizon visa walmart yale youtube zoom
    """
)
# Words a summary opens with. None is also the name of an employer or a school.
ORDINARY = _words(
    """
    able about academic accomplished accountant accounting accurate active actively
    adaptable additionally administrative administrator adult after aiming all also always
    ambitious an analyst analytical and architect artist as aspiring assistant associate at
    available back backed bilingual biologist both bringing brings broad builder building
    builds business but by calm capable career careful caring certified chef chemist clear
    clinical coach collaborative comfortable committed computer consultant content
    coordinator creative curious currently customer data dedicated dependable designer
    detail developer digital driven during early economics editor educator electrical
    elementary energetic engineer engineering english enjoys enthusiastic entry
    environmental equally every ex experience experienced familiar fast field finance financial
    finishing first flexible fluent focused for former formerly founder freelance friendly
    from front full graduate graduating graphic hands hard health high highly human in
    independent industrial information interested into junior keen knowledgeable known lab
    laboratory languages lawyer lead leader leads learning legal librarian licensed long
    looking machine maintains manager managing marketing mathematics mechanic mechanical
    medical mid middle motivated moving multilingual music my nearly new now nurse nursing
    of office on open operations organised organized over paralegal part passionate patient
    pharmacist physicist physics practical practiced practised pragmatic previously primary
    product production professional professor programmer project public quality quick ready
    recent registered reliable research researcher resourceful responsible results retail
    returning sales science scientist secondary seeking self senior server service skilled
    social software sound spanish special specialised specialising specialist specialized
    specializing statistician statistics steady strategic strong student studied studies
    studio studying substitute supervisor support systems taught teacher teaches teaching
    team technical technician technology the thorough thoughtful through tireless today
    trained trainer trilingual tutor undergraduate up used user using versatile veteran
    volunteer warehouse web welder well when while who willing with worked worker working
    works writer writes writing years young
    """
)
_INNER_CAPITAL = re.compile(r"[a-z][A-Z]")
_WORD = re.compile(r"[^\W\d_][\w.+#&'\u2019-]*")


@dataclass(frozen=True)
class Opening:
    """What the first word of one sentence turned out to be; both empty when it is fine."""

    names: tuple[str, ...] = ()
    unsure: tuple[str, ...] = ()


def _names_in(facts: Iterable[Fact]) -> set[str]:
    """Every word the facts give as part of a name, folded."""
    said: set[str] = set()
    for fact in facts:
        for name in (*fact.entities, *(v for v in (fact.organization, fact.location) if v)):
            said |= {w.casefold() for w in _WORD.findall(name) if w[0].isupper()}
    return said


def opening(text: str, cited: Sequence[Fact], stored: Iterable[Fact]) -> Opening:
    """Judge the first word of `text` against the facts it cites."""
    found = _WORD.search(text)
    if found is None:
        return Opening()
    word = found.group().rstrip(".'\u2019")
    possessive = re.fullmatch(r"(.+)['\u2019]s", word)
    if possessive:
        word = possessive[1]
    entities = {canonicalize(e) for f in cited for e in f.entities}
    elsewhere: set[str] | None = None
    names: list[str] = []
    unsure: list[str] = []
    for part in word.split("-"):
        if not part or is_name_exempt(part):
            continue
        inner = _INNER_CAPITAL.search(part) is not None
        capital = inner or part[0].isupper()
        if not capital and part.casefold() not in KNOWN_NAMES:
            continue
        if states(part, cited) or canonicalize(part) in entities:
            continue
        folded = part.casefold()
        if not capital:
            unsure.append(part)
            continue
        if elsewhere is None:
            elsewhere = _names_in(stored)
        if folded in KNOWN_NAMES or inner or possessive:
            names.append(part)
        elif folded in ORDINARY:
            continue
        elif folded in elsewhere:
            names.append(part)
        else:
            unsure.append(part)
    return Opening(tuple(names), tuple(unsure))
