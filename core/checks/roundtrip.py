"""The round-trip gate: can a naive parser read the resume back out of the PDF?

The parser is `core.checks.naive_extract`: it groups words into rows by height
and reads each row left to right. A pass shows that such a reader recovers the
critical fields. It says nothing about any named applicant-tracking system, whose
internals are not published.

Three things are measured, and reported apart because each can fail alone:

- **Recovery**: every critical field's text is found in the region of the page
  where it belongs.
- **Order**: the entries' headings come in the order the document declares them.
  In a two-column layout every value can be on the page and the order still
  lost: in the 20-entry fixture of `tests/fixtures/make_two_column.py` each
  heading can be found, but 9 can't be reached in order.
- **`char_ratio`**: the length of all recovered declared text (critical fields,
  bullets and skills) over the length of all declared text.

Comparisons ignore case, since the template prints section titles in capitals.

**Order** looks at headings only. Within an entry the template puts heading and
dates on one row, so the declared field order is not the printed one. Headings
are searched with a cursor that only moves forward: a resume may repeat a value,
and searching for each from the top would find the first one every time.

**Regions.** A value is searched for only where it belongs. Otherwise a location
missing from one job would be "found" in another job in the same city, or a
made-up name in an employer's name. `_Scope` lists the regions and `_region`
resolves them:

- An entry runs from its heading to the next heading found, or to the end.
- Identity is everything before the summary, or before the first entry found.
- A section's title lies between the last entry found before the section and the
  section's own first entry.
- Skills lie after their section's title and before whatever follows the section.
- An entry's heading has no region, because it defines one.

If an entry's heading isn't found, its other fields are searched for on the whole
page, so that one ordering problem isn't reported as many missing fields. The
same holds for identity when neither a summary nor any entry is found.

**Matching.** Most values must stand inside one segment (`_matches`). A heading
long enough to wrap is therefore reported as not recovered, and that is the
right answer: its fragments have the location or dates between them, and a naive
parser can't put it back together. Don't fix that by joining rows here, or by
raising `y_tolerance` or `gap_factor` in `naive_segments`; either makes the gate
a better reader than the one it stands for. Two kinds of value may cross rows:
bullets and the summary, which fill whole rows of their own (`_find_bullet`), and
skills, which are separated by commas (`_find_skill`).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

import pdfplumber

from core.checks.naive_extract import naive_segments, normalize
from core.resume.models import SUMMARY_TITLE, Entry, ResumeDoc

# The least share of declared characters that must come back; see `char_ratio` in
# the module docstring.
_CHAR_RATIO_THRESHOLD = 0.98


@dataclass(frozen=True)
class FieldResult:
    """Whether one critical field was found in its region, and the segment where
    it was found (for a value over several rows, the first)."""

    field: str
    value: str
    recovered: bool
    segment: str | None


@dataclass
class RoundTripResult:
    """The gate's verdict and what led to it.

    A heading in `out_of_order` is on the page, but before the point the previous
    heading had reached. A `critical` entry with `recovered=False` was not found
    where it belongs. The first is a layout problem, the second is missing text.
    """

    # `list[FieldResult]`, not `list`: pyright strict can't infer the element
    # type from a bare `list`.
    critical: list[FieldResult] = field(default_factory=list[FieldResult])
    char_ratio: float = 1.0
    order_ok: bool = True
    out_of_order: list[str] = field(default_factory=list[str])
    # Skills not read back from their own section. They don't fail the document,
    # but a keyword filter would miss them, so they are reported by name.
    skills_unrecovered: list[str] = field(default_factory=list[str])
    verdict: str = "pass"
    findings: list[str] = field(default_factory=list[str])


class _Scope(Enum):
    """The region of the page a declared value must be found in.

    `_Declared.scope` has no default, so every kind of value has to be given one.
    `DOCUMENT` is the exception, for an entry's own heading: the heading defines the
    entry's region, so it can't be searched for inside it.
    """

    HEADER = "header"
    """Identity (name, email, phone): the region before the first entry."""

    SECTION = "section"
    """A section's own title, and every skill declared on it: the region
    between the previous section's last found entry and this section's own
    first found entry. A skill shares its section's region rather than
    getting a scope of its own, because it has no narrower anchor to be
    scoped to -- a skills run carries no heading, by construction (see
    `core.resume.models.Section`), so there is nothing under it to define
    an `ENTRY`-sized region the way an entry's own fields get one. This is
    the fifth category of declared value this module has had to place (see
    the class docstring), and it is placed here rather than given a scope
    of its own because the fix for the first four categories was "give the
    value its own boundary" -- for a skill, that boundary already exists
    and is exactly its section's."""

    SUMMARY = "summary"
    """The summary's heading and its text: from the row that is the heading
    alone to the end of the text (`_summary_span`). Found before anything
    else, because its prose may hold any other declared value whole -- an
    employer, the word "experience" -- and every other region begins after it
    or, for identity, ends before it."""

    ENTRY = "entry"
    """Everything an entry owns except its own heading (subheading,
    location, dates, bullets): that entry's own region."""

    DOCUMENT = "document"
    """An entry's own heading. The one deliberate exception -- see the
    class docstring."""


@dataclass(frozen=True)
class _Declared:
    """One string the rendered document should contain.

    `critical` values fail the document when they are missing: identity, the
    summary, section titles and every entry header field. A section title counts
    because a parser that misses it can misfile every entry below it. Bullets and
    skills count toward `char_ratio` only.

    `region_index` is the section's index for `SECTION` scope and the entry's for
    `ENTRY` scope, and `None` otherwise.

    `is_skill` selects `_find_skill` for matching and `is_bullet` selects
    `_find_bullet`; with neither it is `_find`. They are never both set.
    """

    field: str
    value: str
    critical: bool
    scope: _Scope
    region_index: int | None = None
    is_skill: bool = False
    is_bullet: bool = False


def declared_fields(doc: ResumeDoc) -> list[_Declared]:
    out: list[_Declared] = [
        _Declared("name", doc.identity.name, critical=True, scope=_Scope.HEADER),
        _Declared("email", doc.identity.email, critical=True, scope=_Scope.HEADER),
    ]
    if doc.identity.phone:
        out.append(_Declared("phone", doc.identity.phone, critical=True, scope=_Scope.HEADER))
    if doc.identity.location:
        out.append(_Declared("city", doc.identity.location, critical=True, scope=_Scope.HEADER))
    if doc.summary:
        out.append(_Declared("summary_title", SUMMARY_TITLE, critical=True, scope=_Scope.SUMMARY))
        out.append(
            _Declared(
                "summary", doc.summary_text, critical=True, scope=_Scope.SUMMARY, is_bullet=True
            )
        )
    index = 0
    for section_index, section in enumerate(doc.sections):
        out.append(
            _Declared(
                f"section_title[{section_index}]",
                section.title,
                critical=True,
                scope=_Scope.SECTION,
                region_index=section_index,
            )
        )
        for skill_index, skill in enumerate(section.all_skills):
            out.append(
                _Declared(
                    f"skill[{section_index}][{skill_index}]",
                    skill,
                    critical=False,
                    scope=_Scope.SECTION,
                    region_index=section_index,
                    is_skill=True,
                )
            )
        for entry in section.entries:
            out.append(
                _Declared(f"employer[{index}]", entry.heading, critical=True, scope=_Scope.DOCUMENT)
            )
            if entry.subheading:
                out.append(
                    _Declared(
                        f"title[{index}]",
                        entry.subheading,
                        critical=True,
                        scope=_Scope.ENTRY,
                        region_index=index,
                    )
                )
            if entry.location:
                out.append(
                    _Declared(
                        f"location[{index}]",
                        entry.location,
                        critical=True,
                        scope=_Scope.ENTRY,
                        region_index=index,
                    )
                )
            # The renderer prints `start - end`, or the one it has.
            if entry.start or entry.end:
                span = (
                    f"{entry.start} - {entry.end}"
                    if entry.start and entry.end
                    else (entry.start or entry.end or "")
                )
                out.append(
                    _Declared(
                        f"dates[{index}]",
                        span,
                        critical=True,
                        scope=_Scope.ENTRY,
                        region_index=index,
                    )
                )
            for bullet_index, bullet in enumerate(entry.bullets):
                out.append(
                    _Declared(
                        f"bullet[{index}][{bullet_index}]",
                        bullet.text,
                        critical=False,
                        scope=_Scope.ENTRY,
                        region_index=index,
                        is_bullet=True,
                    )
                )
            index += 1
    return out


def _entries(doc: ResumeDoc) -> list[Entry]:
    """Every entry of all sections, in declared order.

    `region_index` of an `ENTRY` value counts in this list. A skills section adds
    nothing to it, since `Section` holds either entries or skills.
    """
    return [entry for section in doc.sections for entry in section.entries]


def _flatten(rows: list[list[str]]) -> list[str]:
    """The segments of all rows in reading order: top to bottom, left to right."""
    return [segment for row in rows for segment in row]


def _matches(value: str, segment: str, declared_values: Sequence[str]) -> bool:
    """Whether `value` can be read out of `segment`.

    Containment alone is not enough: "Analytics" stands inside another entry's
    "Northwind Analytics Group", and a wrong location "NY" inside the subheading
    "NY Ops Lead". So a match is refused when the segment also holds a longer
    declared value that contains this one. Two values of which neither contains
    the other, such as a location and a date span, can share a segment.

    Two limits. Equal values don't block each other, so this can't tell which of
    two entries a repeated city belongs to; regions do that. And a segment such as
    "NY Ops Lead in NY" is refused for "NY", though it stands there by itself too:
    a missed match is the safe error for this gate.
    """
    v = normalize(value).casefold()
    s = segment.casefold()
    if not v or v not in s:
        return False
    return not any(
        (w := normalize(other).casefold()) != v and v in w and w in s for other in declared_values
    )


def _find(
    value: str,
    flat: list[str],
    declared_values: Sequence[str],
    *,
    start: int = 0,
    end: int | None = None,
) -> int | None:
    """The position of the first segment in `[start, end)` that `value` can be read
    out of (`_matches`), or `None`. Without `end`, the search runs to the last
    segment."""
    if not normalize(value):
        return None
    limit = len(flat) if end is None else end
    for i in range(start, limit):
        if _matches(value, flat[i], declared_values):
            return i
    return None


def _row_items(segment: str) -> list[str]:
    """A skills segment's items, split at its commas, normalised and casefolded.

    Skills share one segment, and one is often part of another ("SQL" in
    "PostgreSQL"), so `_matches` would refuse good skills. Comparing whole items
    accepts "Go" in "SQL, Go, Golang" and refuses it in "Going through the backlog".

    No declared skill holds a comma or a colon (`core.resume.models` refuses
    both), so every comma separates two skills, and the part of an item up to its
    last colon is the row's label ("Tools: Git"). The label is dropped, so it can't
    stand in for a missing skill of the same name.
    """
    return [normalize(item.rpartition(":")[2]).casefold() for item in segment.split(",")]


def _find_skill(
    value: str, flat: list[str], *, start: int = 0, end: int | None = None
) -> int | None:
    """The position of the first segment in `[start, end)` that has `value` as one of
    its items (`_row_items`), or `None`.

    A long skills run wraps, and an item may be split between two rows ("Google
    Cloud" / "Platform", or "scikit-" / "learn"). So the last item of a row is also
    tried together with the first item of the next, read as `_joined` reads a break.
    Only one pair is ever joined, and only inside the region: joining more could add
    text that follows the skills to the last one.

    Not recovered: a skill over three rows.
    """
    target = normalize(value).casefold()
    if not target:
        return None
    limit = len(flat) if end is None else end
    for i in range(start, limit):
        items = _row_items(flat[i])
        if target in items:
            return i
        if (
            items
            and i + 1 < limit
            and (following := _row_items(flat[i + 1]))
            and target in _joined([items[-1], following[0]])
        ):
            return i
    return None


# Typst may break a line after these without a space: "month-" / "end", "CI/" / "CD",
# "C+" / "+". Not after a letter: "Post" / "gres" is a changed word, not "Postgres".
_BREAKS_AFTER = ("-", "/", "+", "|")


def _joined(rows: Sequence[str]) -> list[str]:
    """Every reading of `rows` as one run of text.

    Rows are joined with a space. After a row that ends in one of `_BREAKS_AFTER` there
    are two readings, with and without the space: a line may break inside a compound
    ("month-" / "end") or after a dash between two words.
    """
    readings = [rows[0]]
    for row in rows[1:]:
        spaced = [f"{r} {row}" for r in readings]
        glued = [f"{r}{row}" for r in readings if r.endswith(_BREAKS_AFTER)]
        readings = spaced + glued
    return readings


def _find_bullet(
    value: str,
    flat: list[str],
    declared_values: Sequence[str],
    *,
    start: int = 0,
    end: int | None = None,
) -> int | None:
    """The position of the first segment in `[start, end)` where `value` begins, or
    `None`.

    The value stands either inside that segment (`_matches`) or is the whole text
    of that segment and the ones after it, joined. The second has to be equality:
    a wrapped bullet fills whole rows by itself. In a two-column layout the other
    column's text stands between a bullet's rows, so it is not matched there.

    One declared bullet can't be told from two printed ones whose joined text
    equals it, since rows carry no bullet boundaries.
    """
    target = normalize(value).casefold()
    if not target:
        return None
    limit = len(flat) if end is None else end
    for i in range(start, limit):
        if _matches(value, flat[i], declared_values):
            return i
        rows = [flat[i].casefold()]
        # The length of the shortest reading `_joined` offers, so no space is
        # counted at such a break. Rows are added until this reaches the value's.
        shortest = len(rows[0])
        for j in range(i + 1, limit):
            if shortest >= len(target):
                break
            shortest += (0 if rows[-1].endswith(_BREAKS_AFTER) else 1) + len(flat[j])
            rows.append(flat[j].casefold())
            if target in _joined(rows):
                return i
    return None


def _entry_spans(anchors: list[int | None], flat_len: int) -> list[tuple[int, int] | None]:
    """The `[start, end)` region of each entry, or `None` where its heading wasn't found.

    `anchors` holds each heading's position. A region runs to the next heading that
    was found, so it also covers any entry in between whose heading was not. In
    that case a field can be reported as recovered from a neighbour's text, and a
    missing bullet can go unnoticed. The document still fails: a heading without an
    anchor is always reported, as `out_of_order` or as a missing critical field. So
    trust the verdict there, not the single `FieldResult`.

    `_section_regions` has the same limit when no heading of a section is found.
    """
    spans: list[tuple[int, int] | None] = []
    for i, position in enumerate(anchors):
        if position is None:
            spans.append(None)
            continue
        following = next((q for q in anchors[i + 1 :] if q is not None), flat_len)
        spans.append((position, following))
    return spans


def _summary_span(
    doc: ResumeDoc, flat: list[str], declared_values: Sequence[str]
) -> tuple[int | None, int | None, int]:
    """Where the summary's heading and text were found, and the first segment past them.

    The heading must be a row by itself, and the text is matched as a bullet is.
    When either is missing the end is 0, so that every other search covers the page
    from its start; the missing part is itself a critical failure.
    """
    title = SUMMARY_TITLE.casefold()
    title_at = next((i for i, s in enumerate(flat) if normalize(s).casefold() == title), None)
    if title_at is None:
        return None, None, 0
    text_at = _find_bullet(doc.summary_text, flat, declared_values, start=title_at + 1)
    if text_at is None:
        return title_at, None, 0
    # The rows the match used, counted by joining them the way it did.
    target = normalize(doc.summary_text).casefold()
    end = text_at + 1
    while target not in flat[text_at].casefold() and target not in _joined(
        [row.casefold() for row in flat[text_at:end]]
    ):
        end += 1
    return title_at, text_at, end


def _section_regions(
    doc: ResumeDoc, anchors: list[int | None], *, first: int = 0
) -> list[tuple[int, int | None]]:
    """The `[start, end)` region of each section's title, in declared order.

    It starts just past the last entry found in any earlier section, or at `first`
    (past the summary), and ends at the first entry found in the section itself.
    `None` as the end means the end of the page. See `_entry_spans` for what happens
    when headings are missing.
    """
    regions: list[tuple[int, int | None]] = []
    start = first
    index = 0
    for section in doc.sections:
        count = len(section.entries)
        section_anchors = anchors[index : index + count]
        end = next((a for a in section_anchors if a is not None), None)
        regions.append((start, end))
        found = [a for a in section_anchors if a is not None]
        if found:
            start = max(found) + 1
        index += count
    return regions


def _skills_region_end(
    doc: ResumeDoc,
    section_index: int,
    positions: dict[str, int | None],
    anchors: list[int | None],
) -> int | None:
    """Where a skills section ends: the first position found for a later section's
    title or a later entry's heading, or `None` if there is none.

    Without this end, a skill missing from its line could be found in a later
    section's bullet.
    """
    earlier_entries = sum(len(s.entries) for s in doc.sections[: section_index + 1])
    candidates = [
        positions.get(f"section_title[{j}]") for j in range(section_index + 1, len(doc.sections))
    ] + anchors[earlier_entries:]
    found = [c for c in candidates if c is not None]
    return min(found) if found else None


def _region(
    d: _Declared,
    *,
    header_end: int | None,
    section_regions: list[tuple[int, int | None]],
    entry_spans: list[tuple[int, int] | None],
) -> tuple[int, int | None]:
    """The `[start, end)` range in which `d.value` may be found, from `d.scope`."""
    if d.scope is _Scope.HEADER:
        return (0, header_end)
    if d.scope is _Scope.SECTION:
        assert d.region_index is not None, "a section-scoped field always names its section"
        return section_regions[d.region_index]
    if d.scope is _Scope.ENTRY:
        assert d.region_index is not None, "an entry-scoped field always names its entry"
        span = entry_spans[d.region_index]
        if span is not None:
            return span
        # No heading, no region: search the whole page, so that one ordering
        # problem isn't reported as a missing field for all the others.
        return (0, None)
    # `_Scope.DOCUMENT`: an entry's own heading.
    return (0, None)


def _field_result(d: _Declared, position: int | None, flat: list[str]) -> FieldResult:
    # `position` is a parameter so that pyright keeps the `is not None` check for
    # the index; two lookups in a dict would not.
    return FieldResult(
        field=d.field,
        value=d.value,
        recovered=position is not None,
        segment=flat[position] if position is not None else None,
    )


def check_roundtrip(doc: ResumeDoc, pdf_path: Path) -> RoundTripResult:
    """Check whether a naive, position-based parser recovers `doc` from `pdf_path`.

    Fails on a missing critical field, headings out of order, a `char_ratio` below
    `_CHAR_RATIO_THRESHOLD` or an image in the document. Warns when only skills are
    missing. See the module docstring for the rules.
    """
    flat = _flatten(naive_segments(pdf_path))
    findings: list[str] = []

    declared = declared_fields(doc)
    declared_values = [d.value for d in declared]
    entries = _entries(doc)

    summary_at, summary_text_at, past_summary = (
        _summary_span(doc, flat, declared_values) if doc.summary else (None, None, 0)
    )
    # The position of each entry's heading. The cursor moves past each one found,
    # so two entries with the same heading get two positions.
    anchors: list[int | None] = []
    cursor = past_summary
    for entry in entries:
        position = _find(entry.heading, flat, declared_values, start=cursor)
        anchors.append(position)
        if position is not None:
            cursor = position + 1

    entry_spans = _entry_spans(anchors, len(flat))
    section_regions = _section_regions(doc, anchors, first=past_summary)
    # Without a summary or any entry found, identity is searched for on the whole
    # page: `None` means no end.
    header_end = next((a for a in anchors if a is not None), None)
    if summary_at is not None:
        header_end = summary_at

    positions: dict[str, int | None] = {}
    if doc.summary:
        positions = {"summary_title": summary_at, "summary": summary_text_at}
    # Skills come last: a skills section ends where the next thing found begins,
    # so the other positions must be known.
    rest = [d for d in declared if d.scope is not _Scope.SUMMARY]
    for d in [d for d in rest if not d.is_skill] + [d for d in rest if d.is_skill]:
        start, end = _region(
            d, header_end=header_end, section_regions=section_regions, entry_spans=entry_spans
        )
        if d.is_skill:
            assert d.region_index is not None, "a skill always names its section"
            # Skills stand after their section's title. Without the title the
            # section can't be located, and the skill counts as not recovered.
            title_at = positions.get(f"section_title[{d.region_index}]")
            if title_at is None:
                positions[d.field] = None
                continue
            start = max(start, title_at + 1)
            if end is None:
                end = _skills_region_end(doc, d.region_index, positions, anchors)
            positions[d.field] = _find_skill(d.value, flat, start=start, end=end)
        elif d.is_bullet:
            positions[d.field] = _find_bullet(d.value, flat, declared_values, start=start, end=end)
        else:
            positions[d.field] = _find(d.value, flat, declared_values, start=start, end=end)

    critical = [_field_result(d, positions[d.field], flat) for d in declared if d.critical]
    missing = [f.field for f in critical if not f.recovered]
    if missing:
        findings.append(f"critical fields not recoverable by a naive parser: {missing}")

    recovered_chars = sum(
        len(normalize(d.value)) for d in declared if positions[d.field] is not None
    )
    total_chars = sum(len(normalize(d.value)) for d in declared)
    char_ratio = 1.0 if total_chars == 0 else recovered_chars / total_chars
    if total_chars and char_ratio < _CHAR_RATIO_THRESHOLD:
        findings.append(
            f"only {char_ratio:.0%} of declared characters recoverable by a naive parser"
        )

    # A heading not found from the cursor on is either missing, which is reported
    # above, or stands earlier on the page. Only the second is an order problem.
    out_of_order = [
        entries[i].heading
        for i, position in enumerate(anchors)
        if position is None and _find(entries[i].heading, flat, declared_values) is not None
    ]
    order_ok = not out_of_order
    if out_of_order:
        findings.append(
            f"entry headings present but not reachable in declared reading order: {out_of_order}"
        )

    with pdfplumber.open(str(pdf_path)) as pdf:
        images = sum(len(page.images) for page in pdf.pages)
    if images:
        findings.append(f"document contains {images} image(s); text must be text")

    skills_unrecovered = [d.value for d in declared if d.is_skill and positions[d.field] is None]
    verdict = "fail" if findings else ("warn" if skills_unrecovered else "pass")
    if skills_unrecovered:
        findings.append(
            f"skills a naive parser could not read from their section: {skills_unrecovered}"
        )
    return RoundTripResult(
        critical=critical,
        char_ratio=char_ratio,
        order_ok=order_ok,
        out_of_order=out_of_order,
        skills_unrecovered=skills_unrecovered,
        verdict=verdict,
        findings=findings,
    )
