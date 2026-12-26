"""What a build would refuse about a drafted fact itself, found before anyone confirms it.

The candidate should sit down to their facts once. A build judges a document
against confirmed facts, so a fault in a fact -- a project with no name to
print, a detail filed under nothing -- used to surface only after they had
answered, and cost a second sitting. `refusals` asks the same questions of the
draft. The gates stay the only judge of a document; nothing here is consulted
by `build`, and a fact with findings can still be stored.

`core.factscmd.check_facts` covers the other half: what a bullet quoting a
fact's own words would fail on.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime

from core.checks.claims import lineage
from core.checks.derive import DerivationError, compute
from core.checks.style import stock_phrases
from core.profile.models import HEADER_KINDS, Dates, Fact, FactKind, Trust

_ISO_DATE = re.compile(r"\d{4}(?:-(?:0[1-9]|1[0-2])(?:-\d{2})?)?")
# What an email, a phone number, a URL or a bare domain has and a name does not.
_ADDRESS = re.compile(r"[@/\d]|\.[a-z]{2,}$", re.IGNORECASE)
_QUOTED = frozenset({FactKind.EXPERIENCE_DETAIL, FactKind.PROJECT, FactKind.SUMMARY})
CONTACT = "contact details"


def _in_play(fact: Fact) -> bool:
    """Whether `fact` is confirmed or could still be."""
    return (
        fact.retired_on is None
        and fact.declined_on is None
        and fact.provenance.trust is not Trust.WEB
    )


def _date_findings(dates: Dates) -> list[str]:
    found = [
        f"`{name}` is {value!r}: write a date as YYYY-MM, or no header date can match it"
        + (". For something still going on, leave `end` out" if name == "end" else "")
        for name, value in (("start", dates.start), ("end", dates.end))
        if value is not None and not _ISO_DATE.fullmatch(value)
    ]
    if not found and dates.start and dates.end and dates.end[:7] < dates.start[:7]:
        found.append(f"it ends ({dates.end}) before it starts ({dates.start})")
    if dates.expected and dates.end is None:
        found.append("`expected` is set with no `end`: give the month it is expected to end")
    return found


def _filing_findings(fact: Fact, facts: Mapping[str, Fact]) -> list[str]:
    """Why no entry could hold a bullet citing `fact`, a detail."""
    said = "so no entry can cite it: a bullet may cite only facts filed under its own entry"
    if fact.parent is None:
        return [f"it names no `parent`, {said}"]
    above = lineage(fact.id, facts)
    entry = next((facts[a] for a in above if facts[a].kind in HEADER_KINDS), None)
    if entry is None:
        return [f"its `parent` ({fact.parent}) leads to no job, degree or project, {said}"]
    if not _in_play(entry):
        return [f"it is filed under {entry.id}, which is out of use, {said}"]
    if entry.id != fact.parent:
        return [f"it is filed under another line ({fact.parent}): name {entry.id} as its `parent`"]
    return []


def _contact_findings(fact: Fact, facts: Mapping[str, Fact]) -> list[str]:
    """What the contact line could not print. The details may be spread over
    several facts, so a name or an email missing here may stand in another."""
    contacts = [f for f in facts.values() if f.kind is FactKind.LINKS and _in_play(f)]
    listed = [e.strip() for f in contacts for e in f.entities]
    found: list[str] = []
    if not any("@" in e for e in listed):
        found.append("its `entities` hold no email address, and every resume prints one")
    if all(_ADDRESS.search(e) for e in listed):
        found.append("its `entities` hold no name, and every resume prints one")
    known = {e.casefold() for e in listed}
    found += [
        f"its `text` gives {item!r} and its `entities` do not, so no resume can print it"
        for item in (part.strip() for part in re.split(r"[,|;]", fact.text))
        if _ADDRESS.search(item) and item.casefold() not in known
    ]
    return found


def _skill_findings(fact: Fact) -> list[str]:
    if any("," not in name and ":" not in name for name in (fact.text, *fact.entities)):
        return []
    return ["it holds several skills in one line: write one fact for each skill"]


def _fact_findings(fact: Fact, facts: Mapping[str, Fact]) -> list[str]:
    found: list[str] = []
    if fact.kind in HEADER_KINDS and not fact.organization:
        what = {FactKind.EXPERIENCE: "employer", FactKind.EDUCATION: "school"}.get(
            fact.kind, "project's name"
        )
        found.append(f"it has no `organization`: put the {what} there, as the heading prints it")
    if fact.dates is not None:
        found += _date_findings(fact.dates)
    if fact.kind is FactKind.EXPERIENCE_DETAIL:
        found += _filing_findings(fact, facts)
    if fact.kind is FactKind.LINKS:
        found += _contact_findings(fact, facts)
    if fact.kind is FactKind.SKILL:
        found += _skill_findings(fact)
    if fact.kind in _QUOTED:
        found += [
            f"{phrase!r} is a stock phrase no bullet may use: say it in plain words here, "
            "so a bullet can repeat them"
            for phrase in stock_phrases(fact.text)
        ]
    else:
        # `check_facts` recomputes these for the facts a bullet quotes.
        for derivation in fact.derived:
            try:
                compute(derivation, [fact])
            except DerivationError as exc:
                found.append(str(exc))
    return found


def refusals(ids: Iterable[str], facts: Mapping[str, Fact]) -> dict[str, list[str]]:
    """What a build would refuse because of how each fact in `ids` is drafted, by id.

    Looked at against every stored fact, so the order of a file does not
    matter. When no fact holds the contact details, that is reported under
    `CONTACT`: a build needs a name and an email whatever else it is given.
    """
    found = {fid: _fact_findings(facts[fid], facts) for fid in ids if _in_play(facts[fid])}
    if not any(f.kind is FactKind.LINKS and _in_play(f) for f in facts.values()):
        found[CONTACT] = [
            "no `links` fact is on file: add one whose `entities` are the name, the email, "
            "the phone and each link"
        ]
    return {fid: findings for fid, findings in found.items() if findings}


def _still_ahead(dates: Dates | None, today: date) -> bool:
    """Whether `dates` end after this month without saying that is expected."""
    if dates is None or dates.expected or not dates.end:
        return False
    return bool(_ISO_DATE.fullmatch(dates.end)) and dates.end[:7] > f"{today:%Y-%m}"


def left_out(
    ids: Iterable[str], facts: Mapping[str, Fact], *, today: date | None = None
) -> dict[str, list[str]]:
    """The header fields each fact in `ids` does not state, by id.

    Often right: a project has no city. But a header can print only what its
    fact states, so one the resume prints and the draft forgot has to be added
    before the candidate is asked, not after.
    """
    today = today or datetime.now(tz=UTC).date()
    found: dict[str, list[str]] = {}
    for fid in ids:
        fact = facts[fid]
        if not _in_play(fact):
            continue
        if fact.kind is FactKind.LINKS:
            wanted = {"location (the city)": fact.location}
        elif fact.kind in HEADER_KINDS:
            dated = fact.dates is not None and (fact.dates.start or fact.dates.end)
            wanted = {"title": fact.title, "location": fact.location, "dates": dated}
        else:
            continue
        missing = [name for name, value in wanted.items() if not value]
        if _still_ahead(fact.dates, today):
            missing.append("dates.expected (its end is still ahead)")
        if missing:
            found[fid] = missing
    return found
