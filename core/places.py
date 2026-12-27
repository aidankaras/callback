"""How a line of the resume is called when the candidate is told about it.

Findings say `entry 2 (Corner Books), bullet 1`, which counts entries nobody
numbered. The candidate reads "Corner Books, line 1", and where two entries
share a heading, whatever tells them apart.
"""

from __future__ import annotations

from collections.abc import Callable

from core.resume.models import Entry, ResumeDoc


def _one_line(text: str | None) -> str:
    return " ".join((text or "").split())


def entry_names(doc: ResumeDoc) -> list[str]:
    """A name for each entry, in document order, no two alike: its heading, and if another
    has the same one, its title, else its dates, else both, else its place among them."""
    entries = [entry for _, entry in doc.entries()]

    def title(e: Entry) -> str:
        return _one_line(e.subheading)

    def dates(e: Entry) -> str:
        return " - ".join(d for d in (_one_line(e.start), _one_line(e.end)) if d)

    def both(e: Entry) -> str:
        return ", ".join(p for p in (title(e), dates(e)) if p)

    ways: list[Callable[[Entry], str]] = [title, dates, both]
    names = [_one_line(e.heading) for e in entries]
    for heading in {n for n in names if names.count(n) > 1}:
        same = [i for i, e in enumerate(entries) if _one_line(e.heading) == heading]
        for way in ways:
            said = [way(entries[i]) for i in same]
            if len(set(said)) == len(said):
                break
        else:
            said = [f"number {n} on the page" for n in range(1, len(same) + 1)]
        for i, more in zip(same, said, strict=True):
            names[i] = f"{heading} ({more})" if more else heading
    return names


def line_names(doc: ResumeDoc) -> list[str]:
    """A name for each of `doc.statements()`: "Summary, sentence 1", "Corner Books, line 2"."""
    named = [f"Summary, sentence {n}" for n in range(1, len(doc.summary) + 1)]
    for name, (_, entry) in zip(entry_names(doc), doc.entries(), strict=True):
        named += [f"{name}, line {n}" for n in range(1, len(entry.bullets) + 1)]
    return named
