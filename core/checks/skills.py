"""Which listed skills are named in a bullet that passed grounding, and which are not.

This is a report, not a gate: it returns no verdict and never fails a document. A
skill that no bullet names may well be true, and failing it would teach people to
stuff bullets with keywords.

The caller passes the text of the grounded lines, so this module needs no facts and
doesn't decide what "grounded" means.

A skill is looked for as a whole word or phrase, under every name
`core.aliases.synonyms` knows for it, so "Postgres" in a bullet backs a listed
"PostgreSQL". Plain containment would let "Going" back "Go". The round-trip gate
matches skills differently (`core.checks.roundtrip._find_skill`), because on the
page they are separated by commas.

**Why not Python's `\\b`.** `\\b` needs a word character on one side and a non-word
character on the other. "C++" ends in a non-word character, so `\\bC\\+\\+\\b` doesn't
match "C++ is great". Matching uses `(?<![A-Za-z0-9])` and `(?![A-Za-z0-9])`, which
ask only whether the character just outside the match is a letter or a digit.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from core.aliases import canonicalize, synonyms
from core.resume.models import ResumeDoc

# What may not stand on either side of a match; see "Why not Python's `\b`" above.
_NOT_ALNUM = "[A-Za-z0-9]"


@dataclass
class SkillsResult:
    """The document's skills, split by whether grounded text names them.

    Every skill in `listed` is in exactly one of `evidenced` and `listed_only`.
    `evidenced_ratio` is 1.0 when nothing is listed: 0.0 would read as "no skill on
    this resume is backed".
    """

    # `list[str]`, not `list`: pyright strict can't infer the element type from a
    # bare `list`.
    listed: list[str] = field(default_factory=list[str])
    evidenced: list[str] = field(default_factory=list[str])
    listed_only: list[str] = field(default_factory=list[str])
    evidenced_ratio: float = 1.0
    findings: list[str] = field(default_factory=list[str])


def _mentions(form: str, text: str) -> bool:
    """Whether `form` occurs in `text` as a whole word or phrase, ignoring case.

    `form` is escaped, since a skill such as "C++" holds regex characters. It must
    not be blank: an empty pattern would match in almost any text. `Section`
    refuses a blank skill (`core.resume.models`), so there is no check here.
    """
    pattern = re.compile(
        rf"(?<!{_NOT_ALNUM}){re.escape(form)}(?!{_NOT_ALNUM})",
        re.IGNORECASE,
    )
    return pattern.search(text) is not None


def _named_in(skill: str, texts: Sequence[str]) -> bool:
    """Whether any of `texts` names `skill` under any name the alias table has for it."""
    forms = synonyms(canonicalize(skill))
    return any(_mentions(form, text) for text in texts for form in forms)


def _all_skills(doc: ResumeDoc) -> list[str]:
    """Every skill in `doc`, in declared order, each counted once.

    Repeats are found by canonical name, so "Postgres" and "PostgreSQL" are one
    skill; the spelling declared first is kept.
    """
    seen: set[str] = set()
    out: list[str] = []
    for section in doc.sections:
        for skill in section.all_skills:
            canonical = canonicalize(skill)
            if canonical in seen:
                continue
            seen.add(canonical)
            out.append(skill)
    return out


def _all_bullet_texts(doc: ResumeDoc) -> list[str]:
    """The text of every line: the summary's sentences, then the bullets in order."""
    return [line.text for _, line in doc.statements()]


def check_skills(doc: ResumeDoc, grounded_bullets: Sequence[str]) -> SkillsResult:
    """Split `doc`'s skills into evidenced and listed-only.

    A skill is evidenced when at least one of `grounded_bullets` names it. One that
    is named only in a line that is not among them is listed-only and also gets a
    finding, since there is a line to fix. One that no line names gets none.
    """
    listed = _all_skills(doc)
    if not listed:
        return SkillsResult()

    grounded = list(grounded_bullets)
    ungrounded = [text for text in _all_bullet_texts(doc) if text not in set(grounded)]

    evidenced: list[str] = []
    listed_only: list[str] = []
    findings: list[str] = []
    for skill in listed:
        if _named_in(skill, grounded):
            evidenced.append(skill)
            continue
        listed_only.append(skill)
        if _named_in(skill, ungrounded):
            findings.append(
                f"{skill!r} is named in a bullet that did not pass grounding, "
                "so it is listed but not evidenced"
            )

    return SkillsResult(
        listed=listed,
        evidenced=evidenced,
        listed_only=listed_only,
        evidenced_ratio=len(evidenced) / len(listed),
        findings=findings,
    )
