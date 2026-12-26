"""Structural grounding for what bullet grounding cannot see: headers, identity, skills.

Bullet grounding checks a bullet's own claims against its cited facts. This
module checks everything else a resume asserts, and holds it to a stricter
rule than prose can be held to, because none of it is prose.

**An entry header must be one cited fact, field for field.** Exactly one
cited fact of kind experience, education or project must have an
`organization` equal to the heading, a `title` equal to the subheading, a
`location` equal to the location, and dates equal to the entry's dates.
Every field is compared against that same fact. Checking each field against
*any* cited fact let one entry take its employer from one fact and its dates
from another -- an education fact's start date spliced onto a job inflated
its tenure -- and matching against free text let "reported to the Chief
Technology Officer" become the candidate's own title. A title must be equal,
not contained: dropping "Intern" from "Data Engineering Intern" is
inflation, not shortening.

**A bullet cites only its own entry's facts**: the entry's `sources`, or a
fact whose `parent` is one of them. Otherwise a percentage from one job can
back a bullet under another.

**The identity block** -- name, email, phone, city, each link -- must equal an
entity of a confirmed `links` fact, or, for the city, its `location`. It is
otherwise free text rendered at the top of the page, where a credential
appended to a name or a clearance listed as a "link" is the first thing a
reader sees.

**Section titles** come from a fixed list (`SECTION_TITLES`), with "&" read
as "and". A title is rendered in bold capitals, and "Experience - Forbes 30
Under 30" is a claim.

**Skills**: every listed skill must be backed by a confirmed fact -- a
`skill` fact naming it, an entity of a fact a bullet cites, or an entity of
a detail of a role or project, cited or not -- compared through the alias
table, so "k8s" and "Kubernetes" are one skill. The last route exists so the
skills line does not depend on what the bullets happen to quote: requiring a
citation made the only way to list a tool a bullet written to name it.

That route takes an `experience_detail` whose chain of parents reaches a
confirmed experience or project through details only. Not the role or
project itself, whose entities are an employer or a client; not an absent or
declined fact, which records the skill as missing; not a course detail,
whose entities are what a course covered ("Data Science in R"), even when
its degree is filed under a role. Those back a skill only where a bullet
visibly cites them.

It rests on the premise `skills_shown_by_entries` already makes: a detail's
entities record what the candidate used. A detail that names something else
-- the company's own platforms, a mentor -- breaks that premise silently, and
the remedy is to correct its entities. A fact that is false is retired, and
a retired fact, or a detail under a retired role, backs nothing.

Every rule fails closed. Only confirmed facts count, matching `Fact.selectable`.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Literal

from core.aliases import canonicalize
from core.checks.grounding import iso_month_dates
from core.profile.models import HEADER_KINDS, Fact, FactKind, Identity
from core.resume.models import Entry, ResumeDoc

_YEAR = re.compile(r"^\d{4}$")
# A header date is the date alone: one month and year, nothing around it,
# since the cell renders bold and "Aug 2025 · Promoted to Lead" holds one date.
_MONTH_YEAR = re.compile(r"[A-Za-z]{3,9}\.?\s+\d{4}")
# "Expected May 2027" and "May 2027 (expected)": an end date that is still ahead.
_EXPECTED = re.compile(r"expected\s+(.+)|(.+?)\s*\(expected\)", re.IGNORECASE)

SECTION_TITLES = frozenset(
    {
        "experience",
        "work experience",
        "professional experience",
        "research experience",
        "relevant experience",
        "teaching experience",
        "teaching and mentoring",
        "leadership experience",
        "volunteer experience",
        "education",
        "projects",
        "selected projects",
        "research",
        "skills",
        "technical skills",
        "languages",
        "tools",
        "certifications",
        "publications",
        "leadership",
        "activities",
        "leadership and activities",
        "awards",
        "honors",
        "honors and awards",
        "coursework",
        "relevant coursework",
    }
)

# A skill group's label renders bold beside its skills, and bold text reads as a
# claim, yet no fact can back a heading. So a label is a category name from this
# list, never free text: "Certified Cloud Architect: Python" would otherwise pass
# every gate. Compared casefolded, with "&" read as "and", and only when the
# label is printable ASCII: casefolding maps the long s (U+017F) to "s" and the Kelvin sign to
# "k", so "Tools" spelled with it would otherwise pass and print as something off the list.
SKILL_GROUP_LABELS = frozenset(
    {
        "languages",
        "programming languages",
        "tools",
        "languages and tools",
        "libraries",
        "frameworks",
        "libraries and frameworks",
        "databases",
        "data",
        "data engineering",
        "cloud",
        "cloud and devops",
        "devops",
        "platforms",
        "machine learning",
        "ai engineering",
        "statistics",
        "mathematics",
        "quantitative methods",
        "methods",
        "software engineering",
        "engineering practices",
        "web development",
    }
)


@dataclass(frozen=True)
class ClaimsResult:
    """One finding per unsupported claim; the verdict follows from them."""

    findings: tuple[str, ...] = ()

    @property
    def verdict(self) -> Literal["pass", "fail"]:
        return "fail" if self.findings else "pass"


def _norm(text: str) -> str:
    return " ".join(text.casefold().split())


def _canon(term: str) -> str:
    return _norm(canonicalize(term))


def _date_ok(value: str, fact_date: str | None, *, is_end: bool) -> bool:
    """Whether a header date names the same month (or year) as `fact_date`."""
    if _norm(value) == "present":
        return is_end and fact_date is None
    if fact_date is None:
        return False
    if _YEAR.match(value.strip()):
        return value.strip() == fact_date[:4]
    parsed = iso_month_dates(value)
    return (
        _MONTH_YEAR.fullmatch(value.strip()) is not None
        and len(parsed) == 1
        and parsed[0] == fact_date[:7]
    )


def _end_ok(value: str, fact: Fact) -> bool:
    """Whether a header's end date says what `fact` says, "expected" included.

    The word is held to both ways: a header may not call a finished degree
    expected, nor print an expected one as if it were finished.
    """
    if fact.dates is None:
        return False
    found = _EXPECTED.fullmatch(value.strip())
    if (found is not None) != fact.dates.expected:
        return False
    if found is None:
        return _date_ok(value, fact.dates.end, is_end=True)
    # Not `is_end`: "Expected Present" names no date.
    return _date_ok(found[1] or found[2], fact.dates.end, is_end=False)


def _mismatches(entry: Entry, fact: Fact) -> list[str]:
    """Every header field of `entry` that `fact` does not state identically."""
    wrong: list[str] = []
    for name, claimed, stated in (
        ("title", entry.subheading, fact.title),
        ("location", entry.location, fact.location),
    ):
        if claimed is not None and (stated is None or _norm(claimed) != _norm(stated)):
            wrong.append(f"{name} {claimed!r} (fact says {stated!r})")
    start = fact.dates.start if fact.dates else None
    end = fact.dates.end if fact.dates else None
    if entry.start and (fact.dates is None or not _date_ok(entry.start, start, is_end=False)):
        wrong.append(f"start date {entry.start!r} (fact says {start!r})")
    if entry.end and not _end_ok(entry.end, fact):
        stated_end = end or "no end"
        if fact.dates is not None and fact.dates.expected:
            stated_end = f"expected {stated_end}"
        wrong.append(f"end date {entry.end!r} (fact says {stated_end!r})")
    return wrong


def _check_entry(label: str, entry: Entry, facts: Mapping[str, Fact]) -> list[str]:
    if not entry.sources:
        return [f"{label}: header cites no fact"]
    unknown = [s for s in entry.sources if s not in facts]
    if unknown:
        return [f"{label}: header cites unknown fact(s) {unknown}"]
    cited = [facts[s] for s in entry.sources]
    unconfirmed = [f.id for f in cited if not f.selectable()]
    if unconfirmed:
        return [f"{label}: header cites fact(s) not confirmed by the candidate {unconfirmed}"]

    findings: list[str] = []
    anchors = [
        f
        for f in cited
        if f.kind in HEADER_KINDS
        and f.organization is not None
        and _norm(f.organization) == _norm(entry.heading)
    ]
    if not anchors:
        findings.append(
            f"{label}: employer {entry.heading!r} is not the organization of any cited "
            "experience, education or project fact"
        )
    elif all(mismatches := [_mismatches(entry, f) for f in anchors]):
        findings.append(f"{label}: header does not match its fact: " + "; ".join(mismatches[0]))

    own = set(entry.sources)
    for n, bullet in enumerate(entry.bullets, start=1):
        foreign = [
            s
            for s in bullet.sources
            if s not in own and (s not in facts or facts[s].parent not in own)
        ]
        if foreign:
            findings.append(
                f"{label}: bullet {n} cites fact(s) that belong to no fact of this entry {foreign}"
            )
    return findings


def _stated_identity(facts: Mapping[str, Fact]) -> set[str]:
    return {
        _norm(e)
        for f in facts.values()
        if f.selectable() and f.kind is FactKind.LINKS
        for e in f.entities
    }


def name_findings(name: str, facts: Mapping[str, Fact]) -> list[str]:
    """Whether `name` is the candidate's name as a confirmed links fact states it."""
    if _norm(name) in _stated_identity(facts):
        return []
    return [f"candidate name {name!r} is not an entity of any confirmed links fact"]


def _stated_locations(facts: Mapping[str, Fact]) -> list[str]:
    """The city each confirmed links fact gives, as written there."""
    return [
        f.location
        for f in facts.values()
        if f.selectable() and f.kind is FactKind.LINKS and f.location
    ]


def omitted_location(doc: ResumeDoc, facts: Mapping[str, Fact]) -> str | None:
    """The city the candidate's contact fact gives, when the page leaves it out.

    Leaving it out is allowed. Losing it without a word is not: a resume that
    printed one should not come back without it unnoticed.
    """
    stated = _stated_locations(facts)
    return stated[0] if stated and not doc.identity.location else None


def identity_findings(identity: Identity, facts: Mapping[str, Fact]) -> list[str]:
    """Every identity value -- name, email, phone, city, link -- that no confirmed
    links fact states. The header is rendered as-is, so it is a claim too."""
    stated = _stated_identity(facts)
    values = [("name", identity.name), ("email", identity.email)]
    if identity.phone:
        values.append(("phone", identity.phone))
    if identity.location and _norm(identity.location) not in {
        _norm(place) for place in _stated_locations(facts)
    }:
        values.append(("location", identity.location))
    values += [("link", link) for link in identity.links]
    return [
        f"identity {name} {value!r} is not an entity of any confirmed links fact"
        for name, value in values
        if _norm(value) not in stated
    ]


def lineage(fid: str, confirmed: Mapping[str, Fact]) -> list[str]:
    """`fid` and its ancestors, nearest first, as far as `confirmed` holds them.

    The gates pass confirmed facts only. The review and the draft check pass
    every stored fact, to see where a draft is filed before it is confirmed.
    """
    seen: list[str] = []
    current: str | None = fid
    while current is not None and current in confirmed and current not in seen:
        seen.append(current)
        current = confirmed[current].parent
    return seen


_WORK_KINDS = frozenset({FactKind.EXPERIENCE, FactKind.PROJECT})


def _detail_of_work(fid: str, confirmed: Mapping[str, Fact]) -> bool:
    """Whether `fid` is a detail reaching a role or project through details only."""
    for ancestor in lineage(fid, confirmed):
        kind = confirmed[ancestor].kind
        if kind in _WORK_KINDS:
            return ancestor != fid
        if kind is not FactKind.EXPERIENCE_DETAIL:
            return False
    return False


def _skill_backing(doc: ResumeDoc, facts: Mapping[str, Fact]) -> set[str]:
    """Canonical forms of every skill a confirmed fact supports."""
    confirmed = {fid: f for fid, f in facts.items() if f.selectable()}
    backed: set[str] = set()
    for fid, f in confirmed.items():
        if f.kind is FactKind.SKILL:
            backed.add(_canon(f.text))
            backed |= {_canon(e) for e in f.entities}
        elif _detail_of_work(fid, confirmed):
            backed |= {_canon(e) for e in f.entities}
    for section in doc.sections:
        for entry in section.entries:
            for bullet in entry.bullets:
                for fid in bullet.sources:
                    if fid in confirmed:
                        backed |= {_canon(e) for e in confirmed[fid].entities}
    return backed


def backed_skills(skills: Iterable[str], doc: ResumeDoc, facts: Mapping[str, Fact]) -> set[str]:
    """Those of `skills` a confirmed fact supports, whether or not the page shows them."""
    backed = _skill_backing(doc, facts)
    return {skill for skill in skills if _canon(skill) in backed}


def skills_shown_by_entries(
    skills: Iterable[str], doc: ResumeDoc, facts: Mapping[str, Fact]
) -> set[str]:
    """Those of `skills` a printed entry stands behind: the ones a confirmed
    fact belonging to an entry on the page lists in its entities.

    A fact belongs to an entry when the entry's header or one of its bullets
    cites it, or when it is a detail that shares an ancestor with a fact they
    cite: a bullet that cites one detail of a role puts that role on the page,
    and the role's other details are facts about the same entry. A role's
    stack is usually recorded once, in a fact no bullet quotes, and a bullet
    written to name every tool reads as a keyword list.

    Only a detail is reached this way. A skill or a project that names a role
    as its parent is filed under the role, not done in it, and shows a skill
    only where an entry cites it.

    Entities only, never a fact's text: entities are where a fact records what
    was used, and its text may name a tool it moved away from. A skill fact,
    or a detail of a role that is not on the page, shows a skill nowhere on the
    page however true it is, so it backs a listed skill (`_skill_backing`)
    without appearing here.
    """
    confirmed = {fid: f for fid, f in facts.items() if f.selectable()}
    cited = {
        fid
        for section in doc.sections
        for entry in section.entries
        for fid in (*entry.sources, *(s for b in entry.bullets for s in b.sources))
    }
    on_page = {ancestor for fid in cited for ancestor in lineage(fid, confirmed)}
    listed = {
        _canon(entity)
        for fid, fact in confirmed.items()
        if fid in cited
        or (
            fact.kind is FactKind.EXPERIENCE_DETAIL
            and on_page.intersection(lineage(fid, confirmed))
        )
        for entity in fact.entities
    }
    return {skill for skill in skills if _canon(skill) in listed}


def omitted_current_roles(doc: ResumeDoc, facts: Mapping[str, Fact]) -> list[str]:
    """Confirmed current roles that nothing on the page cites, each named by its
    organization, else its title: the name reaches a lint message, so it is
    never the fact's id.

    A role is current when its dates have a start and no end. It is on the
    page when a cited fact is the role or descends from it, or when another
    current role at the same organization is: a retitled role is often a
    second header fact beside the first, both current, one cited. An ended
    role at the same organization does not count -- last summer's internship
    on the page says nothing about this year's job. A role with no dates is
    not judged; nothing says it is current.
    """
    confirmed = {fid: f for fid, f in facts.items() if f.selectable()}
    current = {
        fid: f
        for fid, f in confirmed.items()
        if f.kind is FactKind.EXPERIENCE
        and f.dates is not None
        and f.dates.start is not None
        and f.dates.end is None
    }
    cited = {
        fid
        for section in doc.sections
        for entry in section.entries
        for fid in (*entry.sources, *(s for b in entry.bullets for s in b.sources))
    }
    on_page = {a for fid in cited for a in lineage(fid, confirmed)}
    shown = {_norm(current[a].organization or a) for a in on_page if a in current}
    return sorted(
        {
            f.organization or f.title or "a role with no organization or title"
            for fid, f in current.items()
            if _norm(f.organization or fid) not in shown
        }
    )


# Grounding exempts the first word of a sentence from the name rule, so a second
# sentence in one line would carry an unchecked one. Glued on counts too.
_SECOND_SENTENCE = re.compile(r"[.!?](?:\s+\S|[A-Z])")
_GAPS = frozenset({FactKind.ABSENT, FactKind.DECLINED})


def _summary_findings(doc: ResumeDoc, facts: Mapping[str, Fact]) -> list[str]:
    """What the summary may not do that grounding does not see.

    It stands under no entry, so a sentence may cite any confirmed fact except
    one that records what the candidate does not have.
    """
    findings: list[str] = []
    for n, sentence in enumerate(doc.summary, start=1):
        label = f"summary, sentence {n}"
        if _SECOND_SENTENCE.search(sentence.text.rstrip()):
            findings.append(
                f"{label}: holds more than one sentence: give each its own `text` and `sources` "
                "(and write BS, not B.S.)"
            )
        gaps = [s for s in sentence.sources if s in facts and facts[s].kind in _GAPS]
        if gaps:
            findings.append(f"{label}: cites fact(s) that record something you don't have {gaps}")
    return findings


def check_claims(doc: ResumeDoc, facts: Mapping[str, Fact]) -> ClaimsResult:
    """Check identity, the summary, section titles, every entry header and every listed skill."""
    findings = identity_findings(doc.identity, facts) + _summary_findings(doc, facts)
    for section in doc.sections:
        if _norm(section.title).replace(" & ", " and ") not in SECTION_TITLES:
            findings.append(f"section title {section.title!r} is not a recognised section name")
        findings.extend(
            f"skill group label {group.label!r} is not a recognised category name"
            for group in section.skill_groups
            if not (group.label.isascii() and group.label.isprintable())
            or _norm(group.label).replace(" & ", " and ") not in SKILL_GROUP_LABELS
        )
    for label, entry in doc.entries():
        findings.extend(_check_entry(label, entry, facts))
    backed = _skill_backing(doc, facts)
    for section in doc.sections:
        for skill in section.all_skills:
            if _canon(skill) not in backed:
                findings.append(f"skill {skill!r} is backed by no confirmed fact")
    return ClaimsResult(findings=tuple(findings))
