"""The style gate: writing that reads like a template rather than like the candidate.

Grounding proves a sentence is backed by the facts it cites; it cannot tell
whether the sentence is any good. This gate catches the three failures that
are decidable without judgement:

- **A stock phrase fails.** `UNCONDITIONAL` holds phrases with no use in a
  resume or letter except as filler. `PHRASE_ONLY` holds words that are
  technical terms in the candidate's fields ("leverage ratio", "robust
  standard errors", "dynamic programming") and are filler only in the
  phrases listed, so only those phrases are matched. A brief may add its
  own. Matching is case-insensitive and whole-word, so "Steam players" is
  not "team players", and runs on text folded by `_FOLD`, so a phrase
  written with a non-breaking hyphen, an en dash or a soft hyphen is still
  the phrase.
- **Copying an exemplar fails.** A brief's exemplars show the field's
  register; a draft that shares `MIN_COPIED_WORDS` consecutive words with one
  has taken its wording, not its structure. A word here is a token between
  non-word characters, so a hyphen, an apostrophe or a decimal point splits
  one: "state-of-the-art" is four. A run that also occurs in a fact the
  sentence cites is the candidate's own wording and is not copying.
- **A resume bullet with nothing specific warns.** No digit, and none of its
  cited facts' entities in its text. A bullet can be grounded and still say
  nothing a reader can check. It warns rather than fails: some good bullets
  carry neither. A line about a degree is not asked: coursework, honors and
  the like say what was studied, which is not an outcome to put a size on.

A line in the first person ("Moved 5 jobs myself") warns too: a resume leaves
the person out. A fact may say it, being the candidate's own words.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence

from core.aliases import canonicalize, synonyms
from core.briefs import Brief
from core.checks.claims import lineage
from core.checks.grounding import checkable_entity_tokens
from core.checks.openers import opening
from core.profile.models import HEADER_KINDS, Fact, FactKind
from core.resume.models import Bullet, Entry, ResumeDoc

MIN_COPIED_WORDS = 6

# A space in a pattern matches any run of whitespace (`_whole`), so
# "(?:-| )" is a hyphen or any whitespace between two words.
UNCONDITIONAL = (
    r"spearhead(?:s|ed|ing)?",
    r"results(?:-| )driven",
    r"proven track records?",
    r"passionate about",
    r"cutting(?:-| )edge",
    r"fast(?:-| )paced environments?",
    r"team(?:-| )players?",
    r"detail(?:-| )oriented",
    r"i(?: am|'m) excited to apply",
    r"i am writing to express",
)
PHRASE_ONLY = (
    # Not the bare verb: "the leverage the bank took on" is the finance noun.
    r"leverag(?:ed|ing) (?:my|our|the)",
    r"leveraging state(?:-| )of(?:-| )the(?:-| )art",
    r"data(?:-| )driven insights?",
)

# Folded before any phrase is matched or any word counted: every Unicode
# dash and the minus sign read as a hyphen, the typographic and modifier
# apostrophes as the ASCII one, and the soft hyphen and zero-width
# characters, which render as nothing, are removed.
_FOLD = str.maketrans(
    {
        **dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2015\u2212", "-"),
        **dict.fromkeys("\u2019\u02bc\uff07", "'"),
        **dict.fromkeys("\u00ad\u200b\u200c\u200d", None),
    }
)


def _whole(body: str, edge: str = r"\w") -> re.Pattern[str]:
    return re.compile(rf"(?<!{edge}){body.replace(' ', r'\s+')}(?!{edge})", re.IGNORECASE)


_BUILT_IN = tuple(_whole(p) for p in (*UNCONDITIONAL, *PHRASE_ONLY))


def _literal(phrase: str, edge: str = r"\w") -> re.Pattern[str]:
    return _whole(" ".join(re.escape(w) for w in phrase.split()), edge)


def _phrase(phrase: str) -> re.Pattern[str]:
    # A brief's phrase, its words joined like the built-in list's: a hyphen
    # or whitespace in either the phrase or the text, so "self-starter"
    # matches "self starter" and the reverse.
    words = re.split(r"[-\s]+", phrase.translate(_FOLD).strip())
    return _whole("(?:-| )".join(re.escape(w) for w in words))


def _entity(name: str) -> re.Pattern[str]:
    # A one-letter name ("R", "C") sits inside compounds like "R-squared",
    # "R&D", "C++" and "C-suite"; those are not the name used on its own.
    return _literal(name, r"[\w&+#-]" if len(name.strip()) == 1 else r"\w")


# "I" is also a numeral and a letter: "Calculus I", "World War I", "phase I trials", "I/O",
# "I-95", "I. Newton". So it counts only before a word or a contraction, and not after a
# capitalised word or one that gets numbered. In capitals the others are something else
# ("ME", "My Fitness Pal"), but for a line's first word.
_NUMERAL_BEFORE = re.compile(
    r"(?:\b[A-Z][\w.]*|\b(?:phase|type|level|part|class|grade|stage|tier|group|volume))\s+$"
)
_FIRST_PERSON = re.compile(
    r"(?<![\w'/&.-])(?:I(?='(?:m|ve|d|ll)\b|\s+(?!and\b|or\b|to\b)[a-z])|my|myself|MYSELF|me)"
    r"(?![\w/&-])|^(?:My|Myself)(?=\s+[a-z0-9])"
)
# After a capitalised word "I" does count where a line opens "In Python I wrote" or "At Google I
# built": a few words, "I", and what a person did. It doesn't where "I" is part of a name: after a
# word that gets numbered ("NCAA Division I"), and, but for "At", after a course that comes in
# numbered parts ("In Calculus I graded 40 exams" may mean the course).
_NUMBERED = (
    "Chapter|Class|Collagen|Division|Grade|Group|Level|Part|Phase|Photosystem|Schedule|Stage|Tier"
    "|Title|Type|Volume|War"
)
_COURSE = r"Accounting|Algebra|Anatomy|Calculus|Composition|Programming|\w+(?:ics|logy|istry|ysis)"
_OPENING = re.compile(
    rf"(?:At|(?:In|For|With|Using|During)(?!\s[^,;:]*\b(?:{_COURSE})\s+I\s))\s+(?:[^\s,;:]+\s+){{0,4}}"
    rf"(?!(?:{_NUMBERED})\b)[A-Z][\w.+#&'-]*\s+"
    r"(?=I\s+(?:also\s+)?(?:[a-z]+ed|am|had|have|was|began|brought|built|cut|drew|found|gave|got|grew"
    r"|held|kept|led|made|oversaw|put|ran|rewrote|sent|set|sold|spoke|taught|took|won|wrote)\b)"
)


def first_person(text: str) -> list[str]:
    """The words in `text` that speak as the candidate, each once, as written."""
    folded = text.translate(_FOLD)
    opening = _OPENING.match(folded)
    return list(
        dict.fromkeys(
            m.group()
            for m in _FIRST_PERSON.finditer(folded)
            # No numeral is contracted: "At Google I've built".
            if m.group() != "I"
            or folded.startswith("'", m.end())
            or (opening and m.start() == opening.end())
            or not _NUMERAL_BEFORE.search(folded[: m.start()])
        )
    )


def stock_phrases(text: str, extra: Iterable[str] = ()) -> list[str]:
    """Every stock phrase in `text`, as written there once folded by `_FOLD`."""
    folded = text.translate(_FOLD)
    patterns = (*_BUILT_IN, *(_phrase(p) for p in extra))
    return [m.group(0) for p in patterns for m in p.finditer(folded)]


def _words(text: str) -> list[str]:
    return re.sub(r"[^\w%]+", " ", text.translate(_FOLD).casefold()).split()


def _runs(texts: Iterable[str], n: int) -> set[tuple[str, ...]]:
    return {
        tuple(words[i : i + n])
        for t in texts
        for words in [_words(t)]
        for i in range(len(words) - n + 1)
    }


def copied_run(
    text: str, sources: Iterable[str], n: int = MIN_COPIED_WORDS, own: Iterable[str] = ()
) -> str | None:
    """The first run of `n` consecutive words `text` shares with any of
    `sources` and with none of `own`, the texts the candidate's sentence
    cites: wording already in their own facts is not copied from an exemplar."""
    grams = _runs(sources, n) - _runs(own, n)
    mine = _words(text)
    return next(
        (
            " ".join(mine[i : i + n])
            for i in range(len(mine) - n + 1)
            if tuple(mine[i : i + n]) in grams
        ),
        None,
    )


def is_specific(text: str, cited: Sequence[Fact]) -> bool:
    """Whether `text` carries a digit or names one of its cited facts' entities,
    literally, by any spelling the alias table gives it, or through a
    checkable token that canonicalizes to one."""
    if any(c.isdigit() for c in text):
        return True
    entities = [e for f in cited for e in f.entities if e.split()]
    forms = {form for e in entities for form in synonyms(canonicalize(e))}
    if any(_entity(form).search(text) for form in forms):
        return True
    canonical = {canonicalize(e) for e in entities}
    return any(canonicalize(t) in canonical for t in checkable_entity_tokens(text))


def text_findings(
    label: str, text: str, brief: Brief | None, *, own: Iterable[str] = ()
) -> list[str]:
    """The failing findings for one sentence or bullet: stock phrases, and
    copying an exemplar beyond the wording of `own`, the cited facts' texts."""
    extra = brief.phrases_to_avoid if brief else ()
    found = [f"{label}: stock phrase {p!r}" for p in stock_phrases(text, extra)]
    if brief is not None:
        run = copied_run(text, (e.text for e in brief.exemplars), own=own)
        if run is not None:
            found.append(f"{label}: copies an exemplar of the {brief.field} brief: {run!r}")
    return found


def _rests_on(sources: Iterable[str], facts: Mapping[str, Fact]) -> set[FactKind]:
    """The kinds of entry that the facts in `sources` are, or are filed under."""
    return {
        facts[above].kind
        for s in sources
        for above in lineage(s, facts)
        if facts[above].kind in HEADER_KINDS
    }


def _is_about_a_degree(entry: Entry, bullet: Bullet, facts: Mapping[str, Fact]) -> bool:
    """Whether `bullet` says what was studied: its entry's header rests on a
    degree and nothing else, and so do the facts the bullet itself cites.

    A job that also cites a degree is still a job, and a job's line placed under
    a degree is still a job's line, so both are still asked.
    """
    degree = {FactKind.EDUCATION}
    header = {facts[s].kind for s in entry.sources if s in facts} & HEADER_KINDS
    return header == degree and _rests_on(bullet.sources, facts) == degree


def resume_findings(
    doc: ResumeDoc, facts: Mapping[str, Fact], brief: Brief | None
) -> tuple[list[str], list[str]]:
    """`(fails, warns)` for every bullet and summary sentence in `doc`: stock
    phrases and copying fail; a line with nothing specific warns, unless it is
    about a degree, and so does one in the first person. So does a summary sentence
    whose first word may be a name: grounding refuses the ones that surely are
    (`core.checks.openers`)."""
    fails: list[str] = []
    warns: list[str] = []
    about_a_degree = {
        id(bullet)
        for _, entry in doc.entries()
        for bullet in entry.bullets
        if _is_about_a_degree(entry, bullet, facts)
    }
    for label, bullet in doc.statements():
        cited = [facts[s] for s in bullet.sources if s in facts]
        fails += text_findings(label, bullet.text, brief, own=[f.text for f in cited])
        if words := first_person(bullet.text):
            said = " and ".join(repr(w) for w in words)
            warns.append(f"{label}: it says {said}; a resume line leaves out I, my and myself")
        if id(bullet) not in about_a_degree and not is_specific(bullet.text, cited):
            warns.append(
                f"{label}: no number and none of its cited facts' entities; "
                "name the system, the scale or the result"
            )
    for n, sentence in enumerate(doc.summary, start=1):
        cited = [facts[s] for s in sentence.sources if s in facts]
        warns += [
            f"summary, sentence {n}: it opens with {word!r}, which no fact it cites states and "
            "which may be a name. If it is one, take it out or cite the fact that states it"
            for word in opening(sentence.text, cited, facts.values()).unsure
        ]
    return fails, warns
