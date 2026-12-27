"""Generate a genuinely two-column resume whose reading order is ambiguous.

The round-trip gate exists to reject documents like this one. A parser that
follows the PDF content stream reconstructs it perfectly, which is why the gate
must not use one.
"""

from __future__ import annotations

import json
from pathlib import Path

import typst

from core.profile.models import Identity
from core.resume.models import Bullet, Entry, ResumeDoc, Section

TEMPLATE = """
#set page(paper: "us-letter", margin: 0.5in)
#set text(font: "Libertinus Serif", size: 10pt, hyphenate: false)
#columns(2, gutter: 24pt)[
{body}
]
"""


def build(out_pdf: Path, font_dir: Path, count: int = 70) -> None:
    body = "\n\n".join(
        f"Alpha{i} entry line describing work item {i}." for i in range(1, count + 1)
    )
    source = out_pdf.with_suffix(".typ")
    source.write_text(TEMPLATE.format(body=body), encoding="utf-8")
    # No `output` argument is passed, so the stub resolves to the overload
    # that always returns `bytes` (never `None` or `list[bytes]`) — no
    # isinstance narrowing needed, and pyright strict flags one as dead code
    # (reportUnnecessaryIsInstance) if added anyway.
    pdf, warnings = typst.compile_with_warnings(
        str(source), font_paths=[str(font_dir)], ignore_system_fonts=True, timestamp=0
    )
    if warnings:
        raise RuntimeError(f"fixture render warned: {warnings}")
    out_pdf.write_bytes(pdf)


# `#columns(2)` fills column one top to bottom, then continues at the top of
# column two -- so on a page tall enough to hold roughly half the entries per
# column, an entry near the end of column one sits at the same height as an
# entry near the start of column two. `naive_segments` bands purely by
# height, so a row at that height picks up fragments of both entries at
# once, sorted left to right: the reading order it reconstructs interleaves
# the tail of column one with the head of column two instead of finishing
# one column before starting the other.
_RESUME_TEMPLATE = """#let data = json(bytes({json_data}))
#set page(paper: "us-letter", margin: 0.5in)
#set text(font: "Libertinus Serif", size: 10pt, hyphenate: false)
#set par(justify: false, leading: 0.55em)
#align(center)[
  #text(size: 16pt, weight: "bold")[#data.identity.name]
  #linebreak()
  #text(size: 9pt)[#data.identity.contact_line]
]
#v(6pt)
#text(size: 11pt, weight: "bold")[#upper(data.section_title)]
#line(length: 100%, stroke: 0.5pt)
#v(2pt)
#columns(2, gutter: 24pt)[
#for entry in data.entries [
  #grid(
    columns: (1fr, auto),
    text(weight: "bold")[#entry.heading],
    text(size: 9pt)[#entry.right_line],
  )
  #text(style: "italic", size: 9.5pt)[#entry.subheading]
  #grid(columns: (10pt, 1fr), [•], [#entry.bullet])
  #v(4pt)
]
]
"""


def _two_column_payload(doc: ResumeDoc) -> dict[str, object]:
    contact = "  |  ".join(
        [doc.identity.email] + ([doc.identity.phone] if doc.identity.phone else [])
    )
    entries: list[dict[str, str]] = []
    for entry in doc.sections[0].entries:
        if entry.start and entry.end:
            dates = f"{entry.start} - {entry.end}"
        else:
            dates = entry.start or entry.end or ""
        entries.append(
            {
                "heading": entry.heading,
                "right_line": "  ".join(p for p in [entry.location, dates] if p),
                "subheading": entry.subheading or "",
                "bullet": entry.bullets[0].text if entry.bullets else "",
            }
        )
    return {
        "identity": {"name": doc.identity.name, "contact_line": contact},
        "section_title": doc.sections[0].title,
        "entries": entries,
    }


def build_two_column_resume(
    out_pdf: Path, font_dir: Path, entries: int = 20
) -> tuple[ResumeDoc, Path]:
    """Render a two-column `ResumeDoc` with `entries` entries to `out_pdf`; return both.

    Every declared value is somewhere on the page, so a presence-only check passes this document.
    What the layout breaks is the order: at `entries=20`, 9 of the 20 headings can't be reached by a
    cursor that only moves forward through the page as a naive parser reads it.

    Two bounds keep it so. At `entries=10` the body fits in one column and the order comes out
    right. From about 22, several headings in a row are out of reach, the spans that
    `core.checks.roundtrip._entry_spans` gives their neighbours are off, and the document also fails
    on recovery (at 24: one miss, `char_ratio` 0.9794 against 0.98). 20 fails on order alone.

    The fields go in as a JSON literal, as `core.render.typst.build_source` does: written into the
    markup, Typst would read the "@example.com" of an address as a reference."""
    doc = ResumeDoc(
        identity=Identity(name="Dana Vex", email="dana@example.com", phone="+1 555 0100"),
        sections=[
            Section(
                title="Experience",
                entries=[
                    Entry(
                        heading=f"Company {i}",
                        subheading=f"Engineer {i}",
                        location="Boston, MA",
                        start="Jun 2024",
                        end="Aug 2025",
                        bullets=[Bullet(text=f"Shipped milestone {i} on time", sources=["a"])],
                    )
                    for i in range(1, entries + 1)
                ],
            )
        ],
    )
    data = json.dumps(_two_column_payload(doc), ensure_ascii=False)
    source = _RESUME_TEMPLATE.format(json_data=json.dumps(data))
    source_path = out_pdf.with_suffix(".typ")
    source_path.write_text(source, encoding="utf-8")
    pdf, warnings = typst.compile_with_warnings(
        str(source_path), font_paths=[str(font_dir)], ignore_system_fonts=True, timestamp=0
    )
    if warnings:
        raise RuntimeError(f"fixture render warned: {warnings}")
    out_pdf.write_bytes(pdf)
    return doc, out_pdf
