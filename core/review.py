"""Showing the candidate their facts the way a resume reads.

`core.factscmd.confirm` asks; this module decides what is on the screen when it
does. Facts are grouped as the resume groups them -- contact details, then each
job, degree or project with what is filed under it, then skills -- so one
answer can cover a group instead of one line.

One answer covering several facts puts a duty on the screen: whatever a fact
can later back must be visible before it is answered about. A bullet may rest
on a fact's text, its figures, the names it lists, its dates, its header
fields, what it is filed under, and a value worked out from its figures, so
`fact_lines` prints each of those the fact carries. A field is left out only
where the same words already stand on the line above it. Lines confirmed
earlier and filed under a fact come with it: a bullet under that job can cite
them once the job is confirmed, so they are printed too, marked as confirmed.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal

from core.checks.claims import lineage
from core.profile.models import HEADER_KINDS, Dates, Derivation, Fact, FactKind, Quantity

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_ISO = re.compile(r"(\d{4})-(0[1-9]|1[0-2])(?:-(\d{2}))?")

_NOUN = {
    FactKind.EXPERIENCE: "job",
    FactKind.EDUCATION: "degree",
    FactKind.PROJECT: "project",
}
# What a header's `organization` and `title` are called for each kind of entry.
_FIELDS = {
    FactKind.EXPERIENCE: ("employer", "title"),
    FactKind.EDUCATION: ("school", "degree"),
    FactKind.PROJECT: ("project", "subtitle"),
}
_ALONE = {
    FactKind.ABSENT: "Something you said you don't have",
    FactKind.DECLINED: "Something you chose not to say",
}


@dataclass(frozen=True)
class Group:
    """Facts answered about together, under the heading they are shown with.

    `context` is what the candidate needs to know about the heading itself
    when the fact it comes from is not one of `facts`.
    """

    heading: str
    facts: tuple[Fact, ...]
    context: str = ""


def plain(text: str) -> str:
    """`text` on one line, with every character that would not show made visible.

    Fact text can come from an imported file. An escape sequence in it could
    erase what the terminal has already printed, and a zero-width character
    could hide a word, so neither reaches the screen as itself.
    """
    joined = " ".join(text.split())
    return "".join(c if c.isprintable() else f"<U+{ord(c):04X}>" for c in joined)


def month(iso: str) -> str:
    """ "2024-06" as "Jun 2024"; anything that is not an ISO month as written."""
    found = _ISO.fullmatch(iso)
    if found is None:
        return plain(iso)
    year, number, day = found.groups()
    named = f"{_MONTHS[int(number) - 1]} {year}"
    return f"{int(day)} {named}" if day else named


def span(dates: Dates) -> str:
    """A date range in words: "Jun 2024 to now", "Aug 2023 to May 2027 (expected)"."""
    if not dates.start and not dates.end:
        # Empty dates still let a header print "Present", so they are not nothing.
        return "still going on, with no start given"
    end = month(dates.end) if dates.end else "now"
    if dates.expected:
        end += " (expected)"
    return f"{month(dates.start)} to {end}" if dates.start else end


def _words(label: str) -> str:
    return plain(label.replace("_", " ").replace("-", " "))


def _figure(label: str, quantity: Quantity) -> str:
    # In full, whatever its size: "1.2e+10" is not a figure anyone checks.
    whole = quantity.value.is_integer()
    value = f"{int(quantity.value):,}" if whole else f"{Decimal(repr(quantity.value)):,f}"
    if whole and 1900 <= quantity.value < 2100 and quantity.unit in (None, "", "year"):
        # Most likely a year, and a count loses nothing by it: "2020", not "2,020".
        value = str(int(quantity.value))
    unit = plain(quantity.unit or "")
    if unit == "%":
        return f"{_words(label)}: {value}%"
    return f"{_words(label)}: {value} {unit}".rstrip()


def _worked_out(derivation: Derivation) -> str:
    parts = [_words(source) for source in derivation.from_]
    how = {
        "pct_change": "the percent change from {} to {}",
        "difference": "{} minus {}",
        "ratio": "{} divided by {}",
        "count": "how many names are listed here",
    }.get(derivation.op)
    if derivation.op == "sum":
        said = " plus ".join(parts)
    elif how is not None and how.count("{}") in (0, len(parts)):
        said = how.format(*parts)
    else:
        said = f"{_words(derivation.op)} of {', '.join(parts)}"
    return f"{_words(derivation.label)} = {said}"


def _named(fact: Fact) -> str:
    """The short name of an entry: "Data Engineer, Northwind Analytics"."""
    parts = [plain(p) for p in (fact.title, fact.organization) if p]
    return ", ".join(parts) or plain(fact.text)


def header_fields(fact: Fact) -> str:
    """The fields a header is compared with, named in words: "employer: X | title: Y"."""
    organization, title = _FIELDS.get(fact.kind, ("organization", "title"))
    pairs = [
        (organization, fact.organization),
        (title, fact.title),
        ("city" if fact.kind is FactKind.LINKS else "place", fact.location),
    ]
    said = [f"{name}: {plain(value)}" for name, value in pairs if value]
    if fact.dates is not None:
        said.append(f"dates: {span(fact.dates)}")
    return " | ".join(said)


def _listed_names(fact: Fact) -> list[str]:
    """The names a fact lists, less any that repeats a whole item on its lines.

    The list says which of the tools in a text were *used*, which the text
    alone does not ("migrated off AWS"), so a name is not left out for being
    mentioned there, nor for being the employer's: a job at Salesforce that
    lists Salesforce lets a bullet claim the product. It is left out only when
    it is one of the items a contact line or a skill consists of.
    """
    said: set[str] = set()
    if fact.kind in (FactKind.LINKS, FactKind.SKILL):
        said = {_folded(item) for item in re.split(r"[,|;]", fact.text)}
    return [plain(e) for e in fact.entities if _folded(e) not in said]


def _folded(text: str) -> str:
    return plain(text).casefold()


def fact_lines(fact: Fact, facts: Mapping[str, Fact], *, under: Fact | None) -> list[str]:
    """Everything confirming `fact` would let a document say, in plain words.

    `under` is the entry the fact is shown beneath. Being filed under anything
    else is said, since it decides which entry the fact may back.
    """
    noun = _NOUN.get(fact.kind)
    lines = [f"The {noun}: {plain(fact.text)}" if noun else plain(fact.text)]
    header = header_fields(fact)
    if header:
        lines.append(header)
    if fact.numbers:
        lines.append("figures: " + "; ".join(_figure(k, q) for k, q in fact.numbers.items()))
    if fact.derived:
        lines.append("worked out from them: " + "; ".join(_worked_out(d) for d in fact.derived))
    names = _listed_names(fact)
    if names:
        lines.append(f"names as used: {', '.join(names)}")
    if fact.parent and (under is None or fact.parent != under.id):
        parent = facts.get(fact.parent)
        lines.append(f"part of: {_named(parent) if parent else 'something that is not on file'}")
    return lines


def _entry_of(fact: Fact, facts: Mapping[str, Fact]) -> Fact | None:
    """The job, degree or project `fact` is a detail of, if it reaches one."""
    if fact.kind in HEADER_KINDS:
        return fact
    if fact.kind is not FactKind.EXPERIENCE_DETAIL:
        return None
    above = [facts[fid] for fid in lineage(fact.id, facts)]
    return next((f for f in above if f.kind in HEADER_KINDS), None)


def confirmed_under(fact: Fact, facts: Mapping[str, Fact]) -> list[Fact]:
    """The confirmed facts filed under `fact`, at any depth, in the order they are stored.

    Confirming `fact` puts them under whatever it now says. A draft can be replaced, so that
    may be another job than the one they were confirmed under."""
    return [
        f
        for f in facts.values()
        if f.id != fact.id and f.selectable() and fact.id in lineage(f.id, facts)
    ]


def _taken_along(group: Group, facts: Mapping[str, Fact], entry: Fact | None) -> list[str]:
    """The lines confirmed earlier that a yes to `group` puts under one of its facts."""
    lines: list[str] = []
    for n, above in enumerate(group.facts, 1):
        found = confirmed_under(above, facts)
        if not found:
            continue
        noun = _NOUN.get(above.kind, "line")
        lines.append(f"  Already confirmed, and filed under this {noun}:")
        for fact in found:
            first, *rest = fact_lines(fact, facts, under=entry)
            lines.append(f"    - {first}")
            lines += [f"       {line}" for line in rest]
        wrong = f"type {n}" if len(group.facts) > 1 else "answer n"
        lines.append(f"  If one of them does not belong to this {noun}, {wrong}.")
    return lines


def _context(entry: Fact) -> str:
    if entry.retired_on is not None:
        return "You took this one out of use."
    if entry.selectable():
        return "You already confirmed this one; the lines below are new."
    if entry.declined_on is not None:
        return "You marked this one wrong before; only the lines below are asked about."
    return "This one is not confirmed yet; only the lines below are asked about."


def grouped(targets: Iterable[Fact], facts: Mapping[str, Fact]) -> list[Group]:
    """`targets` in the groups they are asked about in, each fact exactly once.

    Entries come in the order `facts` holds them, which is the order they were
    drafted from the resume, each with its own line first. A detail that
    belongs to no entry is asked about by itself.
    """
    wanted = {f.id for f in targets}
    contact: list[Fact] = []
    summary: list[Fact] = []
    skills: list[Fact] = []
    alone: list[Fact] = []
    entries: dict[str, list[Fact]] = {}
    for fact in facts.values():
        entry = _entry_of(fact, facts)
        if entry is not None:
            entries.setdefault(entry.id, [])
        if fact.id not in wanted:
            continue
        if entry is not None:
            entries[entry.id].append(fact)
        elif fact.kind is FactKind.LINKS:
            contact.append(fact)
        elif fact.kind is FactKind.SUMMARY:
            summary.append(fact)
        elif fact.kind is FactKind.SKILL:
            skills.append(fact)
        else:
            alone.append(fact)

    groups: list[Group] = []
    if contact:
        groups.append(Group("Your contact details", tuple(contact)))
    if summary:
        groups.append(Group("Your summary, the lines at the top", tuple(summary)))
    for fid, members in entries.items():
        if not members:
            continue
        entry = facts[fid]
        own_line_first = sorted(members, key=lambda f: f.id != fid)
        context = "" if fid in wanted else _context(entry)
        groups.append(Group(_named(entry), tuple(own_line_first), context))
    if skills:
        groups.append(Group("Skills you can list", tuple(skills)))
    groups += [
        Group(_ALONE.get(f.kind, "On its own, under no job, degree or project"), (f,))
        for f in alone
    ]
    return groups


def group_text(group: Group, facts: Mapping[str, Fact], *, position: str) -> str:
    """`group` as it is printed, its facts numbered from 1 when there are several."""
    lines = ["", f"--- {position}: {group.heading} ---"]
    if group.context:
        lines.append(f"  {group.context}")
    several = len(group.facts) > 1
    entry = _entry_of(group.facts[0], facts)
    for n, fact in enumerate(group.facts, 1):
        first, *rest = fact_lines(fact, facts, under=entry)
        lines.append(f"  {n}. {first}" if several else f"  {first}")
        lines += [f"       {line}" for line in rest]
    lines += _taken_along(group, facts, entry)
    return "\n".join(lines) + "\n"
