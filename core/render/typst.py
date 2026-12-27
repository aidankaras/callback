"""Rendering a resume to PDF with Typst, the same bytes for the same input.

The gates measure the PDF, so it must not depend on the machine or the time:

- System fonts are ignored and the family in `templates/fonts/` is passed by
  path. Otherwise a font that isn't found falls back to one the machine has,
  which changes glyph widths and line breaks.
- Any compiler warning is a failure. Typst reports a font substitution as a
  warning, not an error.
- The embedded timestamp is fixed (`timestamp=0`). Typst's default is the current
  time in whole seconds, so two renders a second apart would differ.

Hyphenation is off in `templates/resume.typ`: a break such as "infra-" /
"structure" would split a keyword that a text match depends on. `render` doesn't
check for a line ending in a hyphen, since a compound word can end one;
`tests/test_render.py` checks it on a sample.
"""

from __future__ import annotations

import io
import json
from dataclasses import dataclass
from pathlib import Path

import typst
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject

from core.resume.models import SUMMARY_TITLE, ResumeDoc

REPO_ROOT = Path(__file__).resolve().parents[2]
TEMPLATE_DIR = REPO_ROOT / "templates"
FONT_DIR = TEMPLATE_DIR / "fonts"
DEFAULT_FONT = "Libertinus Serif"


class RenderError(RuntimeError):
    """Raised when Typst warned about anything, or the PDF doesn't embed the font
    that was asked for."""


@dataclass(frozen=True)
class RenderResult:
    """A successful render: the bytes, the source that produced them, and the
    names of the fonts embedded."""

    pdf_bytes: bytes
    typst_source: str
    font_families: list[str]


def _contact_line(doc: ResumeDoc) -> str:
    parts = [
        *([doc.identity.location] if doc.identity.location else []),
        doc.identity.email,
        *([doc.identity.phone] if doc.identity.phone else []),
        *doc.identity.links,
    ]
    return "  |  ".join(parts)


def _dates(start: str | None, end: str | None) -> str:
    # An en dash. The round-trip gate declares the span with a hyphen, and its
    # extractor folds every dash to one (`core.checks.naive_extract._DASHES`).
    if start and end:
        return f"{start} \u2013 {end}"
    return start or end or ""


def _payload(doc: ResumeDoc) -> dict[str, object]:
    return {
        "identity": {"name": doc.identity.name, "contact_line": _contact_line(doc)},
        "summary": {"title": SUMMARY_TITLE, "text": doc.summary_text} if doc.summary else None,
        "sections": [
            {
                "title": section.title,
                "skills": section.skills,
                "skill_groups": [
                    {"label": group.label, "skills": group.skills} for group in section.skill_groups
                ],
                "entries": [
                    {
                        "heading": entry.heading,
                        "subheading": entry.subheading,
                        "right_line": "  ".join(
                            p for p in [entry.location, _dates(entry.start, entry.end)] if p
                        ),
                        "location": entry.location,
                        "dates": _dates(entry.start, entry.end),
                        "bullets": [b.text for b in entry.bullets],
                    }
                    for entry in section.entries
                ],
            }
            for section in doc.sections
        ],
    }


def build_source(doc: ResumeDoc, *, font_family: str = DEFAULT_FONT) -> str:
    """Render the document's data into a standalone Typst source file.

    In the import path, Typst reads a leading `/` as "from the project root".
    The source is handed to the compiler as bytes, so neither it nor the output
    has to lie inside that root. The data goes in as one JSON literal, decoded at
    compile time, so a quote or a Typst markup character in a value can't break
    the source.
    """
    data = json.dumps(_payload(doc), ensure_ascii=False)
    return (
        '#import "/templates/resume.typ": resume\n'
        # `json` parses `bytes` and would read a string as a file's path.
        # `json.decode` does not exist in the pinned typst 0.15.0.
        f"#let data = json(bytes({json.dumps(data)}))\n"
        "#resume(identity: data.identity, summary: data.summary, sections: data.sections, "
        f'font: "{font_family}")\n'
    )


def render(doc: ResumeDoc, out_pdf: Path, *, font_family: str = DEFAULT_FONT) -> RenderResult:
    """Render `doc` to `out_pdf` and return the bytes, source, and embedded fonts.

    Raises `RenderError` as `compile_source` does."""
    return compile_source(
        build_source(doc, font_family=font_family), out_pdf, font_family=font_family
    )


def compile_source(source: str, out_pdf: Path, *, font_family: str = DEFAULT_FONT) -> RenderResult:
    """Compile a Typst `source` that imports a template from `templates/` to `out_pdf`.

    Uses the fonts in `templates/fonts/` only. Raises `RenderError` on any
    compiler warning, or if the embedded fonts don't match `font_family`; that is
    checked after `out_pdf` is written.
    """
    # A `Compiler`, not the function `typst.compile_with_warnings`: that one's
    # type stub wants `root` to have the type of `input`, which is bytes here.
    compiler = typst.Compiler(font_paths=[str(FONT_DIR)], ignore_system_fonts=True)
    compiled, warnings = compiler.compile_with_warnings(
        source.encode("utf-8"), root=str(REPO_ROOT), timestamp=0
    )
    if warnings:
        raise RenderError(f"typst reported warnings, refusing output: {warnings}")
    if not isinstance(compiled, bytes):
        # Narrows the type: one source with no `output` compiles to one PDF's bytes.
        raise RenderError(f"expected a single PDF, got {type(compiled).__name__}")
    pdf_bytes = compiled
    out_pdf.write_bytes(pdf_bytes)
    families = _embedded_families(out_pdf)
    # Every embedded font's name must contain the requested family's first
    # word ("Libertinus"). That is a name check: another Libertinus family
    # (Sans, Math), or a Libertinus Serif from anywhere other than
    # templates/fonts/, would pass it. Ignoring system fonts, above, is what keeps
    # those out. `all`, not `any`: one weight (Bold, Italic) can fall back while
    # another doesn't.
    if not families or not all(font_family.split()[0] in family for family in families):
        raise RenderError(f"requested font {font_family!r} is not embedded; PDF reports {families}")
    return RenderResult(pdf_bytes=pdf_bytes, typst_source=source, font_families=families)


def _resolve(obj: DictionaryObject | IndirectObject) -> DictionaryObject:
    resolved = obj.get_object() if isinstance(obj, IndirectObject) else obj
    if not isinstance(resolved, DictionaryObject):
        raise RenderError(f"expected a font dictionary, got {type(resolved).__name__}")
    return resolved


def _embedded_families(pdf_path: Path) -> list[str]:
    """Every `/BaseFont` name embedded in `pdf_path`, with subset tags stripped.

    A subsetted font's `/BaseFont` starts with an arbitrary tag of six capitals
    and a `+` (`XWPWRT+LibertinusSerif-Regular`).
    """
    reader = PdfReader(str(pdf_path))
    names: set[str] = set()
    for page in reader.pages:
        resources = page.get("/Resources")
        if resources is None:
            continue
        fonts = _resolve(resources).get("/Font")
        if fonts is None:
            continue
        for ref in _resolve(fonts).values():
            font = _resolve(ref)
            base = font.get("/BaseFont")
            if base is not None:
                names.add(str(base).lstrip("/").split("+")[-1])
            descendants = font.get("/DescendantFonts")
            if isinstance(descendants, ArrayObject):
                for descendant in descendants:
                    sub_base = _resolve(descendant).get("/BaseFont")
                    if sub_base is not None:
                        names.add(str(sub_base).lstrip("/").split("+")[-1])
    return sorted(names)


DRAFT_STAMP = "DRAFT: did not pass its gates (see the report beside this file)"


def stamp_draft(pdf_path: Path, *, label: str = DRAFT_STAMP) -> bytes:
    """Overlay `label` across the top edge of every page of `pdf_path`; return the bytes.

    It marks a document that did not pass. Applied only after the gates have
    judged the unstamped bytes, so the hidden-content and round-trip gates never
    see the stamp.
    """
    reader = PdfReader(pdf_path)
    first = reader.pages[0].mediabox
    stamp_path = pdf_path.with_name(pdf_path.stem + ".stamp.pdf")
    source = (
        f"#set page(width: {float(first.width)}pt, height: {float(first.height)}pt, margin: 0pt)\n"
        f'#set text(font: "{DEFAULT_FONT}", size: 9pt, fill: rgb("#b00020"))\n'
        f"#place(top + center, dy: 8pt)[*{_typst_text(label)}*]\n"
    )
    compile_source(source, stamp_path)
    stamp = PdfReader(stamp_path).pages[0]
    writer = PdfWriter(clone_from=reader)
    for page in writer.pages:
        page.merge_page(stamp)
    out = io.BytesIO()
    writer.write(out)
    stamp_path.unlink(missing_ok=True)
    return out.getvalue()


def _typst_text(text: str) -> str:
    """Escape `text` for Typst markup mode."""
    return "".join("\\" + c if c in '\\#*_`$<>@[]=-+/"~' else c for c in text)
