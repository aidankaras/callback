"""What the receipts page shows: each line of the last build, its state, and its facts.

A line's state has three sources, and none of them is new here:

- **refused** is what the build's record says failed on this very line, or `check_bullet`'s
  word, run again now on the line's text and the facts it cites, with the summary's rule about
  an opening name as the build applies it.
- **look at this** means a person is asked to read it: the session that read the lines beside
  their facts questioned it (`core.meaning`), or a gate of the build left a note on it.
- **backed** is what is left: the check accepts the line's numbers, dates, tools and names
  against its facts. It never says that the line means what they say.

**The build's record decides.** Asking a check again can add a refusal and never take one away,
and a failure that belongs to no line, heading, skill or contact detail is said openly above the
resume. "Nothing was refused" is said only of a record without a failure.

**The page reports the check and never reads the fact.** The fact stands beside the line for the
person to read. Of a word or a number the page says only what the check did with it: it accepts
it, or it could not match it. Nothing here says that something is or is not in a fact. A word is
named whole, as the line writes it, or not named.

The words lit in a line and in its fact are the same words in both. No state depends on them.

A reworded line is judged by the same call. What was read or built before was about the old
wording, so it no longer counts: a line Claude questioned stays one to look at, and says that
nobody has read the new wording. So does one the build refused for more than its words' backing.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, cast

from core.checks.grounding import (
    check_bullet,
    checkable_entity_tokens,
    is_name_exempt,
    iso_month_dates,
    listed_name_spans,
)
from core.checks.numbers import parse_numbers
from core.checks.openers import opening
from core.checks.style import resume_findings
from core.copyout import to_look_at
from core.gates import GATES
from core.meaning import BEST, ReadAgain, Reading, reading_of, section
from core.paths import resolve_inside
from core.places import entry_names, line_names
from core.profile.models import Fact, FactKind
from core.profile.store import facts_sha256, load_facts
from core.resume.io import parse_doc
from core.resume.models import ResumeDoc
from core.review import fact_lines, header_fields, month, plain

# A wording longer than any line a resume prints is not one, and is not checked.
MAX_WORDING = 2000
TOO_LONG = (
    f"This wording was not checked: it is longer than the {MAX_WORDING:,} characters this page "
    "takes. Shorten it and it will be checked."
)

WORDS = {"backed": "backed", "look": "look at this", "refused": "refused"}
GLOSS = {
    "backed": "The meaning is not checked: read the two together.",
    "look": "",
    "refused": "",
}
HEADING_GLOSS = (
    "A heading is compared whole with its fact when the resume is built: employer, title, "
    "place and dates. To change one, change the document and build again."
)
CONTACT_GLOSS = "The contact line is compared with your contact fact when the resume is built."
SKILLS_GLOSS = "Each skill is compared with your confirmed facts when the resume is built."
SAME = "The check finds nothing new. Whether it says what your fact says is for you to judge."
RECORD_IT = "If the figure is written in your fact, tell Claude to record it."
LIST_IT = "If the name is written in your fact, tell Claude to list it."
NOT_READ = "Nobody has read this one."
NOT_BUILT = (
    "Nobody has read this wording, and it has not been built: only its numbers, dates, tools "
    "and names were checked."
)
REFUSED_BEFORE = (
    "The build refused the old wording for a reason this page can't check again. Build to see "
    "whether the new one passes."
)
STALE = (
    "The resume or your facts have changed since this page was opened, so it no longer shows "
    "the last build. Build again, then run callback receipts again."
)
REBUILT = (
    "The resume has been built again since this page was opened, so it no longer shows the "
    "last build. Run callback receipts again to see it."
)
MORE = "Could say more: "

_JOB_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
# A word as the check reads one, so that a refused "C" is not looked for in "C++".
_WORD = re.compile(r"[A-Za-z][\w+#.-]*")
# Words every line and every fact share; lighting them would show nothing.
_SMALL = frozenset(
    {"a", "an", "and", "as", "at", "by", "for", "from", "in", "into", "of", "on", "or", "the"}
    | {"to", "with", "that", "this", "it", "its", "is", "are", "was", "were", "be", "been"}
)
# How a finding names what it refused: `'40' is not derivable ...`, `claim 'awarded' is ...`.
_QUOTED = re.compile(r"""(?:claim )?(?P<q>['"])(?P<token>.+?)(?P=q)""")
_OUTSIDE = re.compile(r"(?P<date>\S+) falls outside (?P<low>\S+)\.\.(?P<high>\S+)")
_BULLET = re.compile(r"bullet (?P<n>\d+) (?P<rest>.+)", re.DOTALL)
_STRAIGHT = str.maketrans("\u2019\u2018\u201c\u201d", "''\"\"")
# A month as a line writes it, and what may follow a number and belong to it.
_MONTH = re.compile(r"\b[A-Za-z]{3,9}\.?\s+\d{4}\b")
_GOES_ON = re.compile(
    r"(?:(?:\s+|-)(?:percent(?:age)?|pct|basis|points?|dozen|hundred|thousand|million|billion"
    r"|trillion|bn|mn|[KkMmBb])(?![^\s.,;:!?)\]]))+",
    re.IGNORECASE,
)
_GROUPED = re.compile(r"(?<![\w.,])\d{1,3}(?: \d{3})+(?!\w|[.,]\d)")
# The word right before a number, as in "Form 4" and "S&P 500", and the words and codes that
# stand before a figure all the same: "GPA 3.9", "USD 30".
_BEFORE = re.compile(r"[A-Za-z][\w&+#.-]*(?= $)")
_NO_NAME = frozenset({"GPA", "SAT", "ACT", "GRE", "GMAT", "USD", "EUR", "GBP", "CAD", "AUD"})
_YEAR = re.compile(r"(?:19|20)\d\d")
_STOCK = re.compile(r"[Ss]tock phrase (?P<q>['\"])(?P<phrase>.+)(?P=q)")
_HEADING = re.compile(r"(?:^|; )(title|location|start date|end date) ['\"]")
_CRASHED = "gate raised "
# What each gate looks at, for a failure that has no words of its own.
_GATES = {
    "grounding": "check of each line against its facts",
    "claims": "check of the headings, the skills and the contact line",
    "roundtrip": "check that the PDF reads back as text",
    "hidden": "check for hidden text",
    "skills": "check of the skills",
    "lints": "check of the layout",
    "style": "check of the wording",
}

_DIGIT_COMMA = re.compile(r"(?<=\d),(?=\d{3})")
# What may stand against a word and is no part of it.
_OPENING = "([{\"'\u201c\u2018"
_CLOSING = ".,;:!?)]}\"'\u201d\u2019\u2026"

Segments = list[tuple[str, str]]
Noted = list[tuple[str, bool]]


class ReceiptsError(ValueError):
    """There is no build to show, or it is not about the draft and facts as they stand."""


@dataclass(frozen=True)
class Built:
    """The last build of one job: the document, the facts and what was said of them."""

    job_id: str
    doc: ResumeDoc
    facts: Mapping[str, Fact]
    outcomes: tuple[Mapping[str, Any], ...]
    reading: Reading | None
    draft: Path
    doc_sha256: str
    facts_sha256: str | None
    verdict: str = "pass"


@dataclass
class Refused:
    """What the check refused of one wording: the words it could not match, whole, and where
    they stand; what else it said, in sentences; where it may have refused something, named or
    not; and what to do about a number among them: record a figure, or list a name."""

    words: list[str]
    spans: list[tuple[int, int]]
    said: list[str]
    around: list[tuple[int, int]]
    hints: list[str]


def _failing(verdict: object) -> bool:
    """Whether a gate's recorded verdict is a failure. Any word but the two that let a
    document through is one, as in `core.gates.aggregate`."""
    return verdict not in {"pass", "warn"}


@dataclass(frozen=True)
class _Record:
    """A build's report: what each gate found, and the document and facts it judged."""

    outcomes: tuple[Mapping[str, Any], ...]
    doc_sha256: str
    facts_sha256: str | None
    verdict: str


def _record(report: Path) -> _Record:
    record = cast("dict[str, Any]", json.loads(report.read_text(encoding="utf-8")))
    outcomes = tuple(
        {
            "gate": str(o["gate"]),
            "verdict": str(o["verdict"]),
            "findings": [str(f) for f in o["findings"]],
            "notes": [str(n) for n in o.get("notes", [])],
        }
        for o in record["outcomes"]
    )
    judged = record.get("facts_sha256")
    return _Record(
        outcomes,
        str(record["doc_sha256"]),
        str(judged) if judged is not None else None,
        str(record["verdict"]),
    )


def load(job_id: str) -> Built:
    """The job's last build, read once. Nothing is written, here or later.

    Refused when the document or the facts have changed since: the page would show lines
    the PDF doesn't hold, or judge them by facts the build never saw.
    """
    if not _JOB_ID.fullmatch(job_id):
        raise ReceiptsError(f"no job is called {job_id!r}")
    draft = resolve_inside(f"outputs/{job_id}/draft")
    report, document = draft / "report.json", draft / "resume.yaml"
    if not report.is_file() or not document.is_file():
        raise ReceiptsError("no resume has been built for this job yet: run `callback build` first")
    try:
        record = _record(report)
    except (ValueError, KeyError, TypeError) as exc:
        raise ReceiptsError(
            "the build's report cannot be read: run `callback build` again"
        ) from exc
    doc_bytes = document.read_bytes()
    if hashlib.sha256(doc_bytes).hexdigest() != record.doc_sha256:
        raise ReceiptsError(
            "resume.yaml has changed since it was built: run `callback build` again"
        )
    if facts_sha256() != record.facts_sha256:
        raise ReceiptsError(
            "the facts have changed since the resume was built: run `callback build` again"
        )
    doc = parse_doc(doc_bytes, origin=document)
    facts = load_facts()
    reading = reading_of(draft, doc, facts)
    return Built(
        job_id,
        doc,
        facts,
        record.outcomes,
        reading,
        draft,
        record.doc_sha256,
        record.facts_sha256,
        record.verdict,
    )


def stale(built: Built) -> str:
    """What to do once the page no longer shows the last build: `REBUILT` when there is a newer
    one to show, `STALE` when the draft or the facts have changed and nothing has been built
    from them; else ""."""
    try:
        now = _record(built.draft / "report.json")
        document = hashlib.sha256((built.draft / "resume.yaml").read_bytes()).hexdigest()
        facts_now = facts_sha256()
    except (OSError, ValueError, KeyError, TypeError):
        return STALE
    if now.doc_sha256 != document or now.facts_sha256 != facts_now:
        return STALE
    same = (
        document == built.doc_sha256
        and facts_now == built.facts_sha256
        and now.outcomes == built.outcomes
    )
    return "" if same else REBUILT


def judge(built: Built, line: int, text: str) -> list[tuple[str, str]]:
    """Why `text` is refused as line `line` of the document: each finding's kind and detail.

    Empty when nothing is. This is the build's own judgement of a line
    (`core.gates`), for one line and whatever wording it is given."""
    _, bullet = built.doc.statements()[line]
    unknown = [s for s in bullet.sources if s not in built.facts]
    if unknown:
        return [("unknown_fact", f"cites unknown fact(s) {unknown}")]
    cited = [built.facts[s] for s in bullet.sources]
    _, findings = check_bullet(text, cited, index=line)
    found = [(str(f.kind), f.detail) for f in findings]
    if line < len(built.doc.summary):
        # A summary's sentence may not open with a name its facts don't state.
        names = opening(text, cited, built.facts.values()).names
        found += [("unsupported_name", f"{name!r} appears in no cited fact") for name in names]
    return found


def _recorded(built: Built, line: int) -> list[tuple[str, str]]:
    """What the build's own record says the line check refused in line `line`."""
    label, _ = built.doc.statements()[line]
    found: list[tuple[str, str]] = []
    for outcome in built.outcomes:
        if outcome["gate"] != "grounding" or not _failing(outcome["verdict"]):
            continue
        for finding in cast("list[str]", outcome["findings"]):
            if finding.startswith(f"{label}: "):
                rest = finding[len(label) + 2 :]
                kind, _, detail = rest.partition(": ")
                # The one finding written without its kind is a fact that isn't there.
                if rest.startswith("cites unknown fact(s)"):
                    kind, detail = "unknown_fact", rest
                found.append((kind, detail))
    return found


def _judged_as_built(built: Built, line: int) -> tuple[list[tuple[str, str]], bool]:
    """Why line `line` is refused as it was built: the record's findings, and any that asking
    again adds. Also whether the record holds one that asking again doesn't give."""
    recorded = _recorded(built, line)
    again = judge(built, line, built.doc.statements()[line][1].text)
    lost = any(f not in again for f in recorded)
    return [*recorded, *(f for f in again if f not in recorded)], lost


def _cited(built: Built, line: int) -> list[Fact]:
    _, bullet = built.doc.statements()[line]
    return [built.facts[s] for s in bullet.sources if s in built.facts]


def _tokens(text: str) -> list[tuple[int, int, str]]:
    """Each word of `text`, with where it starts and ends."""
    found: list[tuple[int, int, str]] = []
    for match in _WORD.finditer(text):
        word = match.group().rstrip(".-")
        if word:
            found.append((match.start(), match.start() + len(word), word))
    return found


def _whole(token: str, text: str) -> list[tuple[int, int]]:
    """Where `token` stands in `text` with no letter or digit against it."""
    pattern = rf"(?<![A-Za-z0-9]){re.escape(token)}(?![A-Za-z0-9])"
    return [m.span() for m in re.finditer(pattern, text)]


class _Text:
    """One wording, read once: where its words stand and end. Every number and word of it is
    looked up here, so that a long paste is not gone through again for each of them."""

    def __init__(self, text: str) -> None:
        self.text = text
        self._edges = {True: _edges(text, "\u2014"), False: _edges(text, "\u2014/")}
        self._grouped: dict[int, tuple[int, int]] = {}
        for found in _GROUPED.finditer(text):
            self._grouped |= dict.fromkeys(range(*found.span()), found.span())
        self._runs: dict[tuple[int, int], tuple[int, int]] = {}
        self._words: dict[str, list[tuple[int, int]]] = {}
        for start, end, word in _tokens(text):
            for part in {word, *word.split("-")}:
                self._words.setdefault(part, []).append((start, end))

    def places(self, token: str) -> list[tuple[int, int]]:
        """Where a refused word or phrase stands: as a word, a part of one with hyphens, or
        words."""
        return self._words.get(token) or _whole(token, self.text)

    def run(self, start: int, end: int, *, number: bool = False) -> tuple[int, int]:
        """The whole word that `text[start:end]` is a part of, as the line writes it: the "24/7"
        around its 24, the "30 percentage points" that opens with 30. A slash parts two words,
        and not two numbers; a character that doesn't show parts them as a space does."""
        if number and (grouped := self._grouped.get(start)) and end <= grouped[1]:
            start, end = grouped
        lefts, rights = self._edges[number]
        start, end = lefts[start], rights[end]
        if number and (more := _GOES_ON.match(self.text, end)):
            end = self._edges[False][1][more.end()]
        if (start, end) not in self._runs:
            self._runs[start, end] = self._bare(start, end)
        return self._runs[start, end]

    def _bare(self, start: int, end: int) -> tuple[int, int]:
        """The same without the punctuation that stands against it."""
        while start < end and self.text[start] in _OPENING:
            start += 1
        while end > start and self.text[end - 1] in _CLOSING:
            end -= 1
        return start, end


def _edges(text: str, parting: str) -> tuple[list[int], list[int]]:
    """For each place in `text`, where the word around it starts and where it ends."""
    parted = [c.isspace() or not c.isprintable() or c in parting for c in text]
    lefts, rights = list(range(len(text) + 1)), list(range(len(text) + 1))
    for at in range(1, len(text) + 1):
        if not parted[at - 1]:
            lefts[at] = lefts[at - 1]
    for at in range(len(text) - 1, -1, -1):
        if not parted[at]:
            rights[at] = rights[at + 1]
    return lefts, rights


def _shown(token: str) -> str:
    # A number stands as it is; a word or a phrase is quoted, so it reads as one.
    return token if re.match(r"[^\w\s]{0,2}\d", token) else f"\u201c{token}\u201d"


def _your(cited: Sequence[Fact]) -> str:
    return "your facts" if len(cited) > 1 else "your fact"


def _date(
    months: Mapping[str, re.Match[str]], found: re.Match[str], cited: Sequence[Fact]
) -> tuple[str, tuple[int, int]]:
    """A month the check refused, and where the line writes it."""
    at = months.get(found["date"])
    name = at.group() if at else "a month in this line"
    dates = "your facts' dates" if len(cited) > 1 else "your fact's dates"
    low, high = found["low"], found["high"]
    if low == "None":
        span = f"which end in {month(high)}"
    elif high == "None":
        span = f"which start in {month(low)}"
    else:
        span = f"{month(low)} to {month(high)}"
    said = f"The check could not match {name} to {dates}, {span}."
    return said, at.span() if at else (0, 0)


_PLAINLY = {
    "unknown_fact": "This line points to a fact that no longer exists.",
    "empty_bullet": "The line is empty.",
    "missing_source": "This line cites no fact.",
    "unselectable_fact": "This line rests on a fact you have not confirmed, or took out of use.",
    "invalid_derivation": "A number your fact says to work out could not be worked out.",
}


@lru_cache(maxsize=64)
def _name_if_listed(word: str) -> bool:
    """Whether the check would take `word` for a name if a fact listed it: 7-Eleven, not 5GHz."""
    listed = Fact.model_construct(text=word, entities=[word], organization=None)
    return bool(listed_name_spans(word, [listed]))


def _hint(text: str, start: int, whole: str, advice: str) -> str:
    """What to do about the refused number at `start` of `text`, which stands in the word
    `whole`: record a figure, or list a name with digits, such as "7-Eleven", "S&P 500" or
    "Form 4". Nothing, when neither is sure to help."""
    if "is listed in a cited fact, but" in advice:
        return ""  # It is listed already.
    if "add it to the entities" in advice:
        return LIST_IT
    if start and unicodedata.category(text[start - 1]) == "Sc":
        return RECORD_IT  # The 30 of "US$30".
    if whole[0].isalpha():
        # The 17 of "C++17", but not the 40 of "approx.40".
        return LIST_IT if whole[0].isupper() else ""
    if _name_if_listed(whole):
        return LIST_IT
    before = _BEFORE.search(text, 0, start)
    if before is None or not whole.replace(".", "").isdigit() or _YEAR.fullmatch(whole):
        return RECORD_IT
    word, ahead = before.group(), text[: before.start()].rstrip()
    # A sentence's first word has its capital from standing there: "Closed 40 tickets".
    opens = (not ahead or ahead[-1] in ".!?") and "&" not in word
    named = word[0].isupper() and not opens and word not in _NO_NAME
    return LIST_IT if named and not iso_month_dates(f"{word} 2000") else RECORD_IT


def _refused(text: str, found: Sequence[tuple[str, str]], cited: Sequence[Fact]) -> Refused:
    """The check's findings on `text`, for the person whose resume it is."""
    refused = Refused([], [], [], [], [])
    if not found:
        return refused
    read = _Text(text)
    numbers: dict[str, list[tuple[int, int]]] = {}
    for n in parse_numbers(text):
        numbers.setdefault(n.raw, []).append(n.span)
    months: dict[str, re.Match[str]] = {}
    for month_at in _MONTH.finditer(text):
        for date in iso_month_dates(month_at.group()):
            months.setdefault(date, month_at)
    # The check says the same of each of a number's places, one finding for each.
    times = Counter(q["token"] for _, d in found if (q := _QUOTED.match(d)) and d[0] in "'\"")
    for kind, detail in dict.fromkeys(found):
        quoted, outside = _QUOTED.match(detail), _OUTSIDE.fullmatch(detail)
        if kind in _PLAINLY:
            refused.said.append(_PLAINLY[kind])
        elif outside:
            said, span = _date(months, outside, cited)
            refused.said.append(said)
            refused.spans.append(span)
            refused.around.append(span)
        elif quoted is None:
            why = f": {detail}" if detail.strip() else " and does not say why"
            refused.said.append(f"The check refused this line{why}.")
        else:
            token, figure = quoted["token"], kind == "unresolved_number"
            at = numbers.get(token, []) if figure else []
            number = bool(at)
            # A year may be let through in one place and refused in another; the finding
            # doesn't say where, so then it is not named.
            sure = not number or times[token] == len(at)
            places = at or read.places(token)
            runs = [read.run(*a, number=number) for a in places]
            spans = list(dict.fromkeys(runs))
            words = [text[a:b] for a, b in spans] if sure else []
            words = [w for w in words if w.isprintable()]
            refused.around += spans
            refused.spans += spans if words else []
            _, _, advice = detail.partition("; ")
            if words and advice.startswith(("it reads as an amount", "a listed name such as")):
                # How to write a name that opens with a digit. It is about the line alone, as
                # the check's other advice is not.
                refused.said.append(
                    f"The check can't use {_shown(words[0])} as written here: {advice}."
                )
                continue
            unnamed = "a number in this line" if figure else "a word in this line"
            refused.words += [_shown(w) for w in words] or [unnamed]
            if number:
                refused.hints += [
                    _hint(text, a, text[slice(*run)], advice)
                    for (a, _), run in zip(places, runs, strict=True)
                ]
            elif figure:
                refused.hints.append(RECORD_IT)  # Written as a word: "twelve".
    refused.words = list(dict.fromkeys(refused.words))
    refused.said = list(dict.fromkeys(refused.said))
    refused.spans = list(dict.fromkeys(refused.spans))
    refused.around = list(dict.fromkeys(refused.around))
    refused.hints = [h for h in (RECORD_IT, LIST_IT) if h in refused.hints]
    return refused


def _whys(refused: Refused, cited: Sequence[Fact]) -> list[str]:
    """Why a wording is refused, in sentences; none when it isn't."""
    if not refused.words:
        return refused.said
    said = f"The check could not match {_listed(refused.words, 'or')} to {_your(cited)}."
    return [said, *refused.said]


def _listed(items: Sequence[str], last: str) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} {last} {items[-1]}"


def _segments(text: str, layers: Sequence[tuple[str, Sequence[tuple[int, int]]]]) -> Segments:
    """`text` in pieces, each with the kind of mark on it ("" for none). A later layer is
    drawn over an earlier one. Pieces and not offsets, so the page never counts characters."""
    kinds = [""] * len(text)
    for kind, spans in layers:
        for start, end in spans:
            kinds[start:end] = [kind] * len(kinds[start:end])
    pieces: Segments = []
    start = 0
    for at in range(1, len(text) + 1):
        if at == len(text) or kinds[at] != kinds[start]:
            pieces.append((text[start:at], kinds[start]))
            start = at
    return pieces


def _quoted(quotes: Sequence[str], text: str) -> list[tuple[int, int]]:
    # A quote was compared with its straight quotation marks; they are one character each,
    # so a place in the straightened text is the same place in `text`.
    straight = text.translate(_STRAIGHT)
    return [span for q in quotes for span in _whole(q, straight)]


def _words(text: str) -> dict[tuple[int, int], str]:
    """Each word and number of `text` that is worth lighting, by where it stands."""
    found: dict[tuple[int, int], str] = {}
    read = _Text(text)
    for match in re.finditer(r"[^\s\u2014]+", text):
        start, end = read.run(*match.span())
        word = _DIGIT_COMMA.sub("", text[start:end]).casefold()
        if word not in _SMALL and any(c.isalnum() for c in word):
            found[start, end] = word
    return found


def _lit(text: str, others: Sequence[str]) -> list[tuple[int, int]]:
    """Where `text` has a word that one of `others` has too."""
    theirs = {word for other in others for word in _words(other).values()}
    return [span for span, word in _words(text).items() if word in theirs]


def _about(said: str, names: Sequence[str]) -> int | None:
    """Which line a note of the build opens with, if it names one."""
    folded = said.casefold()
    for at, name in enumerate(names):
        rest = folded[len(name) :]
        if folded.startswith(name.casefold()) and not rest[:1].isdigit():
            return at
    return None


@dataclass(frozen=True)
class _Notes:
    """What the build's gates, other than the line check, said: of a line, a heading, the
    contact line, a skill, or the page as a whole. Each note comes with whether it is a
    failure; a warning of a gate that failed elsewhere is not one. A failure that finds no
    place, the line check's included, is the page's."""

    lines: Mapping[int, Noted]
    heads: Mapping[int, Noted]
    contact: Noted
    skills: Mapping[str, Noted]
    page: Noted


def _only_warned(built: Built, findings: Sequence[str]) -> set[str]:
    """Which findings of a style check that failed are warnings. The record keeps both kinds
    in one list, so the warnings, which rest on the document and the facts alone, are worked
    out again. Whatever isn't surely one of them counts as a failure, and if none would be
    left to explain why the check failed, all of them do."""
    try:
        warned = set(findings) & set(resume_findings(built.doc, built.facts, None)[1])
    except Exception:
        return set()
    return warned if set(findings) - warned else set()


def _quoted_as(value: str) -> str:
    """`value` as a finding quotes it, on one line as `to_look_at` gives it."""
    return " ".join(repr(value).split())


def _contact_note(doc: ResumeDoc, said: str) -> str | None:
    """A finding about the contact line, in plain words; `None` when it is about no part of it."""
    identity = doc.identity
    values = [("name", identity.name), ("email", identity.email), ("phone", identity.phone)]
    values += [("location", identity.location), *(("link", link) for link in identity.links)]
    for what, value in values:
        if value is None:
            continue
        opens = [f"identity {what} {_quoted_as(value)} is not "]
        if what == "name":
            opens.append(f"candidate name {_quoted_as(value)} is not ")
        if said.startswith(tuple(opens)):
            return f"The check could not match the {what} {plain(value)} to your contact fact."
    return None


def _skill_note(doc: ResumeDoc, said: str) -> tuple[str, str] | None:
    """The listed skill a finding is about, and the finding in plain words."""
    for skill in (skill for listed in doc.sections for skill in listed.all_skills):
        name, match = _quoted_as(skill), f"The check could not match the skill {plain(skill)} to"
        if said == f"skill {name} is backed by no confirmed fact":
            return skill, f"{match} your confirmed facts."
        if said.startswith(f"skill {name} is listed but no grounded bullet names it"):
            return skill, f"{match} a line or an entry on the page."
        if said.startswith((f"skill {name} ", f"{name} ")):
            return skill, said
    return None


def _heading_note(doc: ResumeDoc, head: int, said: str) -> str:
    """A finding about an entry's heading, in plain words. Its fact is shown beside it."""
    _, entry = doc.entries()[head]
    match = "The check could not match the {} to the fact behind this heading."
    if said.startswith(f"employer {_quoted_as(entry.heading)} is not "):
        return match.format(f"name {plain(entry.heading)}")
    fields = _HEADING.findall(said.partition("header does not match its fact: ")[2])
    if fields:
        return match.format(_listed(fields, "or"))
    return re.sub(r"^header ", "This heading ", said)


def _page_note(doc: ResumeDoc, said: str) -> str:
    """A finding that belongs to no one place, without the program's own terms."""
    for part in doc.sections:
        if said == f"section title {_quoted_as(part.title)} is not a recognised section name":
            title = plain(part.title)
            return f"The section title \u201c{title}\u201d is not one callback knows."
        for group in part.skill_groups:
            if said.startswith(f"skill group label {_quoted_as(group.label)} is not "):
                label = plain(group.label)
                return f"The skill group name \u201c{label}\u201d is not one callback knows."
    return said


def _notes(built: Built) -> _Notes:
    names = line_names(built.doc)
    entries = built.doc.entries()
    labels = [" ".join(label.split()) for label, _ in entries]
    # Where each entry's first line stands among the document's statements.
    starts: list[int] = []
    at = len(built.doc.summary)
    for _, entry in entries:
        starts.append(at)
        at += len(entry.bullets)
    lines: dict[int, Noted] = {}
    heads: dict[int, Noted] = {}
    contact: Noted = []
    skills: dict[str, Noted] = {}
    page: Noted = []

    def put(said: str, failed: bool) -> None:
        """Hang one thing the build said on the part of the page it is about."""
        line = _about(said.removeprefix(MORE), names)
        if line is not None:
            # Shown with the line, so its name is left off; `_about` read it in any case.
            rest = said[len(names[line]) :]
            text = f"{rest[2:3].upper()}{rest[3:]}" if rest.startswith(": ") else said
            text = text.replace(", which no fact it cites states and which may", ", which may")
            if failed and (stock := _STOCK.fullmatch(text)):
                text = f"The build refuses the stock phrase \u201c{stock['phrase']}\u201d."
            lines.setdefault(line, []).append((text, failed))
            return
        head = next((k for k, x in enumerate(labels) if said.startswith(f"{x}: ")), None)
        if head is not None:
            rest = said[len(labels[head]) + 2 :]
            bullet = _BULLET.fullmatch(rest)
            if bullet is None:
                heads.setdefault(head, []).append((_heading_note(built.doc, head, rest), failed))
                return
            # About one of the entry's lines, not its heading.
            n, text = int(bullet["n"]), bullet["rest"]
            if text.startswith("cites fact(s) that belong to no fact of this entry"):
                text = "It cites a fact that does not belong to this entry."
            if 1 <= n <= len(entries[head][1].bullets):
                lines.setdefault(starts[head] + n - 1, []).append((text, failed))
                return
        elif (note := _contact_note(built.doc, said)) is not None:
            contact.append((note, failed))
            return
        elif (about := _skill_note(built.doc, said)) is not None:
            skills.setdefault(about[0], []).append((about[1], failed))
            return
        page.append((_page_note(built.doc, said), failed))

    statements = [f"{label}: " for label, _ in built.doc.statements()]
    for outcome in built.outcomes:
        gate = str(outcome["gate"])
        findings = [f for f in cast("list[str]", outcome["findings"]) if f.strip()]
        failing, check = _failing(outcome["verdict"]), _GATES.get(str(outcome["gate"]), gate)
        warned = _only_warned(built, findings) if gate == "style" and failing else set[str]()
        if failing and not findings:
            page.append((f"The {check} failed, and the build does not say on what.", True))
        for finding in findings:
            failed = failing and finding not in warned
            if finding.startswith(_CRASHED):
                error = plain(finding.removeprefix(_CRASHED))
                page.append((f"The {check} could not run, which counts as failed: {error}", failed))
            elif gate == "grounding":
                # Shown with its line (`_judged_as_built`), if it is about one.
                if not finding.startswith(tuple(statements)):
                    page.append((plain(finding), failed))
            else:
                one = {**outcome, "findings": [finding], "notes": []}
                told = to_look_at(built.doc, built.facts, [one])
                for said in told or ([plain(finding)] if failed else []):
                    put(said, failed)
        page += [(n, False) for n in cast("list[str]", outcome["notes"]) if n.strip()]
    for gate in GATES:
        if all(outcome["gate"] != gate for outcome in built.outcomes):
            page.append((f"The build's report leaves out the {_GATES[gate]}.", True))
    if _failing(built.verdict) and not any(_failing(o["verdict"]) for o in built.outcomes):
        page.append(("The build failed, and does not say on what.", True))
    return _Notes(lines, heads, contact, skills, page)


def _state(noted: Noted) -> str:
    return "refused" if any(failed for _, failed in noted) else "look" if noted else "backed"


def _entry_fact(built: Built, line: int) -> Fact | None:
    """The fact behind the heading that line `line` stands under; `None` for the summary."""
    at = len(built.doc.summary)
    for _, entry in built.doc.entries():
        if at <= line < at + len(entry.bullets):
            return next((built.facts[s] for s in entry.sources if s in built.facts), None)
        at += len(entry.bullets)
    return None


def _fact_views(
    built: Built,
    sources: Sequence[str],
    line: str,
    named: Sequence[str],
    under: Fact | None,
) -> list[dict[str, Any]]:
    shown: list[dict[str, Any]] = []
    for source in sources:
        fact = built.facts.get(source)
        if fact is None:
            shown.append({"segments": [("A fact that no longer exists.", "")], "more": []})
            continue
        text = plain(fact.text)
        shown.append(
            {
                "segments": _segments(
                    text, [("same", _lit(text, [line])), ("named", _quoted(named, text))]
                ),
                # What the fact holds beside its sentence: its figures, the names a line
                # may use from it, and where it belongs when that is not this entry.
                "more": fact_lines(fact, built.facts, under=under)[1:],
            }
        )
    return shown


def _named(entries: Sequence[ReadAgain]) -> list[dict[str, str]]:
    return [
        {
            "said": f"Claude questioned this: {e.what}. It can be wrong.",
            "fact_says": e.fact_words,
            "line_says": e.line_words,
        }
        for e in entries
    ]


def line_view(
    built: Built, line: int, wording: str | None = None, notes: _Notes | None = None
) -> dict[str, Any]:
    """Line `line` as the page shows it: as built, or reworded as `wording`."""
    where = line_names(built.doc)[line]
    _, bullet = built.doc.statements()[line]
    as_built = plain(bullet.text)
    edited = wording is not None and plain(wording) != as_built
    text = wording if edited and wording is not None else bullet.text
    cited = _cited(built, line)
    as_judged, lost = _judged_as_built(built, line)
    read = built.reading
    entries = [e for e in read.entries if e.where == where] if read else []
    noted: Noted = list((notes or _notes(built)).lines.get(line, []))
    if edited:
        # What the build refused beyond this check may hold for the new wording too.
        noted = [(REFUSED_BEFORE, False)] if lost or any(bad for _, bad in noted) else []
        if line < len(built.doc.summary):
            # The build's note on a sentence's first word, for the new wording.
            noted += [
                (
                    f"It opens with {_shown(word)}, which may be a name. If it is one, take it "
                    "out or cite the fact that states it.",
                    False,
                )
                for word in opening(text, cited, built.facts.values()).unsure
            ]
    shown = plain(text)
    found = judge(built, line, text) if edited else as_judged
    refused = _refused(" ".join(text.split()), found, cited)
    why = _whys(refused, cited)
    # A hint stands once: with the line as it was built, if it came with that.
    hinted = _refused(as_built, as_judged, cited).hints if edited else []
    if why or any(failed for _, failed in noted):
        state = "refused"
    elif entries or noted:
        state = "look"
    else:
        state = "backed"
    unread = ""
    if edited:
        unread = f"Claude questioned the old wording. {NOT_READ}" if entries else NOT_BUILT
    quotes = ([e.line_words for e in entries], [e.fact_words for e in entries])
    return {
        "id": line,
        "where": where,
        "text": shown,
        "state": state,
        "word": WORDS[state],
        "gloss": GLOSS[state],
        "why": why,
        "hint": " ".join(h for h in refused.hints if h not in hinted),
        "notes": [said for said, _ in noted],
        "named": [] if edited else _named(entries),
        "unread": unread,
        "edited": edited,
        "segments": _segments(
            shown,
            [
                ("same", _lit(shown, [plain(f.text) for f in cited])),
                ("named", [] if edited else _quoted(quotes[0], shown)),
                ("not", _refused(shown, found, cited).spans),
            ],
        ),
        "facts": _fact_views(
            built,
            bullet.sources,
            shown,
            [] if edited else quotes[1],
            _entry_fact(built, line),
        ),
    }


def _head_views(built: Built, notes: _Notes) -> list[dict[str, Any]]:
    """Each entry's heading with the fact it rests on, judged when the resume was built."""
    views: list[dict[str, Any]] = []
    entries = built.doc.entries()
    for at, (name, (_, entry)) in enumerate(zip(entry_names(built.doc), entries, strict=True)):
        said = notes.heads.get(at, [])
        state = _state(said)
        facts = [built.facts[s] for s in entry.sources if s in built.facts]
        views.append(
            {
                "id": at,
                "where": f"{name}, heading",
                "state": state,
                "word": WORDS[state],
                "gloss": HEADING_GLOSS,
                "why": [text for text, _ in said],
                "facts": [
                    {"segments": [(header_fields(f) or plain(f.text), "")], "more": []}
                    for f in facts
                ],
            }
        )
    return views


def _part_views(built: Built, notes: _Notes) -> list[dict[str, Any]]:
    """The parts of the page that are not lines of prose: the contact line, then each
    list of skills. They are judged when the resume is built."""
    contact = [f for f in built.facts.values() if f.kind is FactKind.LINKS and f.selectable()]
    state = _state(notes.contact)
    views: list[dict[str, Any]] = [
        {
            "id": 0,
            "where": "Contact line",
            "state": state,
            "word": WORDS[state],
            "gloss": CONTACT_GLOSS,
            "why": [text for text, _ in notes.contact],
            "facts": [
                {
                    "segments": [(plain(f.text), "")],
                    "more": fact_lines(f, built.facts, under=None)[1:],
                }
                for f in contact
            ],
        }
    ]
    for listed in built.doc.sections:
        if not listed.all_skills:
            continue
        said = [note for skill in listed.all_skills for note in notes.skills.get(skill, [])]
        state = _state(said)
        views.append(
            {
                "id": len(views),
                "where": f"{plain(listed.title)}, the list",
                "state": state,
                "word": WORDS[state],
                "gloss": SKILLS_GLOSS,
                "why": [text for text, _ in said],
                "facts": [],
            }
        )
    return views


def _reading_said(reading: Reading | None) -> str:
    """What the report says of the reading as a whole, without its list: the page shows the
    lines it names where they stand."""
    said = [x for x in section(reading)[1:] if not x.startswith("  ")]
    # The report's list follows its sentence there; here the lines themselves are marked.
    text = " ".join(said).replace(
        "These may say something else than the fact does. The list can be wrong, and it can miss "
        "changes:",
        "It can be wrong, and it can miss changes.",
    )
    return re.sub(
        r"(On the others: n|N)othing noticed; this can miss changes, so",
        lambda m: (
            ("On the others it" if m[1] != "N" else "It")
            + " questioned nothing. It can miss changes, so"
        ),
        text,
    )


def _reader(reading: Reading | None) -> str:
    """Said in plain sight when the lines were not read by the model that reads them best:
    a page without a questioned line then means less."""
    if reading is None:
        return "Claude has not read these lines beside your facts, so none is questioned."
    if reading.model == BEST:
        return ""
    who = f"Claude {reading.model}" if reading.model else "Claude, on a model that isn't known,"
    return f"{who} read the lines. A model other than {BEST} may miss more."


def page_data(built: Built) -> dict[str, Any]:
    """Everything the page shows of the build."""
    notes = _notes(built)
    lines = [line_view(built, at, notes=notes) for at in range(len(built.doc.statements()))]
    heads, parts = _head_views(built, notes), _part_views(built, notes)
    failed = [said for said, bad in notes.page if bad]
    marked = [v["state"] for v in (*lines, *heads, *parts) if v["state"] != "backed"]
    refused = marked.count("refused")
    if refused:
        standing = "One line was refused." if refused == 1 else "Some lines were refused."
    elif failed:
        standing = "The build failed on something that is no one line."
    elif marked:
        standing = "One line needs a look." if len(marked) == 1 else "Some lines need a look."
    else:
        # Every failure on record is a refusal or stands in `failed`, so this has none.
        standing = "Nothing was refused or questioned. That does not make it true."
    return {
        "job": built.job_id,
        "standing": standing,
        "reader": _reader(built.reading),
        "reading": _reading_said(built.reading),
        "failed": failed,
        "notes": [said for said, bad in notes.page if not bad],
        "stale": stale(built),
        "longest": MAX_WORDING,
        "too_long": TOO_LONG,
        "lines": lines,
        "heads": heads,
        "parts": parts,
    }


def _accepted(text: str, refused: Refused, cited: Sequence[Fact]) -> list[str]:
    """The numbers, tools and names of `text` that the check looked at and let through, whole."""
    # "3M Company" and "SHA-256", where a fact lists them, are names to the check, and no numbers.
    spans = [(span, False) for span in sorted(listed_name_spans(text, cited))]
    spans += [(n.span, True) for n in parse_numbers(text)]
    tools = set(checkable_entity_tokens(text))
    for start, end, word in _tokens(text):
        before = text[:start].rstrip()
        opens = not before or before[-1] in ".!?"
        if word in tools or (word[0].isupper() and not opens and not is_name_exempt(word)):
            spans.append(((start, end), False))
    read, taken = _Text(text), bytearray(len(text))
    for start, end in refused.around:
        taken[start:end] = b"\1" * (end - start)
    found: list[str] = []
    for (start, end), number in spans:
        start, end = read.run(start, end, number=number)
        if not any(taken[start:end]) and text[start:end].isprintable():
            found.append(_shown(text[start:end]))
            taken[start:end] = b"\1" * (end - start)
    return [x for x in dict.fromkeys(found) if x not in refused.words]


def _stands(shown: str, text: str) -> bool:
    """Whether the word that `_shown` gives as `shown` stands in `text`, whole."""
    word, number, read = shown.strip("\u201c\u201d"), shown[0] != "\u201c", _Text(text)
    return any(text[slice(*read.run(*span, number=number))] == word for span in _whole(word, text))


def _changed(built: Built, line: int, wording: str) -> str:
    """What the check says of line `line` reworded as `wording`: "The check accepted 14 before.
    It could not match 40 to your fact."

    What it accepts is said of what is new in the line and, beside a refusal, of what a word
    of the same sort said before: in the past, once that word is out of the line. A refusal
    always comes with its reason."""
    _, bullet = built.doc.statements()[line]
    cited = _cited(built, line)
    built_text, text = (" ".join(t.split()) for t in (bullet.text, wording))
    before = _refused(built_text, _judged_as_built(built, line)[0], cited)
    after = _refused(text, judge(built, line, wording), cited)
    was, now = _accepted(built_text, before, cited), _accepted(text, after, cited)
    quoted = {w.startswith("\u201c") for w in after.words}
    still = {*now, *(_shown(text[a:b]) for a, b in after.around)}
    old = [x for x in was if x not in still and x.startswith("\u201c") in quoted]
    gone = [x for x in old if not _stands(x, text)]
    accepts = [x for x in old if x not in gone] + [x for x in now if x not in was]
    whys = _whys(after, cited)
    said = [f"The check accepted {_listed(gone, 'and')} before."] if gone else []
    if accepts:
        said.append(f"{'It' if said else 'The check'} accepts {_listed(accepts, 'and')}.")
    if said and whys:
        whys[0] = re.sub("^The check ", "It ", whys[0])
    if not whys and _whys(before, cited):
        whys = ["The check refuses nothing in the line now."]
    return " ".join([*said, *whys]) or SAME


def check(built: Built, line: int, wording: str) -> dict[str, Any]:
    """Line `line` reworded as `wording`: how it stands now, and what changed."""
    view = line_view(built, line, wording)
    said = _changed(built, line, wording) if view["edited"] else "This is the line as it was built."
    return {"line": view, "changed": said}
