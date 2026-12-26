"""A plain-text resume, for application forms that ask for one pasted in.

Many application systems take a resume as pasted text rather than a file, and
what they keep is whatever survives the paste. The export is therefore laid
out for a text box, not a page: no columns, no tabs, bullets as a leading
"- " with wrapped lines hanging under the text, and each entry's header on one
line.

Wrapping never breaks a word or a hyphenated token, so a field value can
move to the next line but is never split inside itself. `check_text_export`
then applies the same rule the PDF round-trip gate applies to critical
fields: each must be recoverable from the text, ignoring line breaks.
"""

from __future__ import annotations

import textwrap
from typing import Literal

from core.resume.models import SUMMARY_TITLE, Entry, ResumeDoc


def _dates(entry: Entry) -> str:
    if entry.start and entry.end:
        return f"{entry.start} - {entry.end}"
    return entry.start or entry.end or ""


def _wrap(text: str, width: int, *, first: str = "", rest: str = "") -> list[str]:
    return textwrap.wrap(
        text,
        width=width,
        initial_indent=first,
        subsequent_indent=rest,
        break_long_words=False,
        break_on_hyphens=False,
    )


def to_text(doc: ResumeDoc, *, width: int = 78) -> str:
    """`doc` as plain text, every line at most `width` characters where words allow."""
    identity = doc.identity
    parts = [identity.location, identity.email, identity.phone, *identity.links]
    contact = " | ".join(part for part in parts if part)
    lines = [identity.name, *_wrap(contact, width)]
    if doc.summary:
        lines += ["", SUMMARY_TITLE.upper(), *_wrap(doc.summary_text, width)]
    for section in doc.sections:
        lines += ["", section.title.upper()]
        for entry in section.entries:
            header = " | ".join(
                part
                for part in (
                    entry.heading,
                    entry.subheading,
                    entry.location,
                    _dates(entry),
                )
                if part
            )
            lines += _wrap(header, width)
            for bullet in entry.bullets:
                lines += _wrap(bullet.text, width, first="- ", rest="  ")
        if section.skills:
            lines += _wrap(", ".join(section.skills), width)
        for group in section.skill_groups:
            lines += _wrap(f"{group.label}: {', '.join(group.skills)}", width)
    return "\n".join(lines) + "\n"


def _flat(value: str) -> str:
    return " ".join(value.split())


def _document_fields(doc: ResumeDoc) -> list[tuple[str, str]]:
    """The critical fields that belong to the document as a whole."""
    identity = doc.identity
    fields = [("name", identity.name), ("email", identity.email)]
    if identity.phone:
        fields.append(("phone", identity.phone))
    if identity.location:
        fields.append(("city", identity.location))
    if doc.summary:
        fields += [("summary_title", SUMMARY_TITLE.upper()), ("summary", doc.summary_text)]
    for n, section in enumerate(doc.sections):
        fields.append((f"section_title[{n}]", section.title.upper()))
        fields += [(f"skill[{n}][{i}]", skill) for i, skill in enumerate(section.all_skills)]
    return fields


def _entry_fields(doc: ResumeDoc) -> list[list[tuple[str, str]]]:
    """Each entry's header fields, in document order, heading first."""
    entries: list[list[tuple[str, str]]] = []
    for entry in (e for section in doc.sections for e in section.entries):
        index = len(entries)
        fields = [(f"employer[{index}]", entry.heading)]
        for name, value in (
            ("title", entry.subheading),
            ("location", entry.location),
            ("dates", _dates(entry)),
        ):
            if value:
                fields.append((f"{name}[{index}]", value))
        entries.append(fields)
    return entries


def check_text_export(doc: ResumeDoc, text: str) -> tuple[Literal["pass", "fail"], list[str]]:
    """Every critical field of `doc` that cannot be found in `text`, ignoring line breaks.

    An entry's fields are looked for in that entry's own stretch of the text,
    not anywhere in it: two jobs in one city share "Boston, MA", and a search
    of the whole document would let one entry's location stand in for the
    other's lost one. Entries are walked in order. Where an entry's header
    appears exactly as `to_text` writes it, every field in it is present;
    where it does not, its stretch runs from its heading to the next entry's
    intact header, and each field is looked for there.
    """
    flat = _flat(text)
    missing = [
        f"{name}: {value!r}" for name, value in _document_fields(doc) if _flat(value) not in flat
    ]
    entries = _entry_fields(doc)
    headers = [" | ".join(_flat(v) for _, v in fields) for fields in entries]
    # Past the summary, which may name an employer before that employer's entry.
    summary = _flat(doc.summary_text)
    cursor = max(flat.find(summary), 0) + len(summary) if summary in flat else 0
    for k, fields in enumerate(entries):
        found = flat.find(headers[k], cursor)
        if found >= 0:
            cursor = found + len(headers[k])
            continue
        later = (flat.find(h, cursor) for h in headers[k + 1 :])
        end = min((p for p in later if p >= 0), default=len(flat))
        start = flat.find(_flat(fields[0][1]), cursor, end)
        region = flat[start if start >= 0 else cursor : end]
        lost = [f"{name}: {value!r}" for name, value in fields if _flat(value) not in region]
        missing += lost or [f"entry[{k}]: header not as written: {headers[k]!r}"]
    return ("fail" if missing else "pass"), missing
