"""The hidden-channel gate: does a PDF carry anything its reader can't see?

PDF text is stored apart from how it looks, so a page can show one thing and
give another to whatever extracts its text: a parser, a copy and paste, a
language model.

The gate has two kinds of input. In a document callback renders, resume text
is passed to the template as data and never read as Typst markup, so it can't
set a colour, a size or a position; there the gate mostly guards against
mistakes in the template, though a long unbroken word can still run off the
page. In an imported PDF nothing is under our control, and every channel below
is possible.

What is checked:

- `invisible_text`: neither the fill nor an explicitly set stroke contrasts
  with the page background. See `_invisible_fill`.
- `tiny_text`: a glyph smaller than `MIN_FONT_SIZE`.
- `offpage_text`: a glyph whose box crosses any edge of the page.
- `unpainted_text`: text drawn in a rendering mode that paints no ink. See
  `_unpainted_text`.
- `unicode_channel`: a character that Unicode defines as having no visible
  glyph. `bidi_override` also marks the ones that change reading order.
- `metadata_leak`: a document-info key outside `ALLOWED_METADATA`, such as
  `/Keywords`.

The kinds in `CANNOT_JUDGE` mean that a page could not be checked. They fail
the gate too.

A pass does not prove that nothing is hidden. Text inside an allowed metadata
key, XMP metadata and embedded files are never read.

**Documented, not implemented.** The checks read colours, sizes and positions
from the PDF, not the painted pixels. Comparing rendered pixels would cover the
cases below; nothing here does that. Not seen:

- *Zero opacity.* Transparent text reports an ordinary opaque colour, because
  `pdfplumber` doesn't expose a glyph's opacity (`ca`/`CA`).
- *Clipping.* Text inside an empty clipped box reports an ordinary colour, size
  and position.
- *A horizontal squash.* The reported size follows the vertical scale, so text
  squeezed to a sliver in width still reads as full size.
- *A colour-matched box.* Text in the colour of a small box behind it is
  compared with the page's background, since only a rectangle covering 90% of
  the page counts as one.
- *A gradient or pattern page background.* It has no single colour to compare
  with, so the page is reported as `background_unknown` and its text colours are
  not checked.
- *CMYK conversion bias.* `to_rgb` converts with `(1-c)(1-k)`, while the PDF
  specification's fallback is `1 - min(1, c+k)`, and what a viewer shows depends
  on its colour profiles. Near the floor the two disagree:
  `cmyk(23.4%, 8.5%, 18.7%, 5.7%)` on white has a contrast of 1.49 with the
  first, so it is flagged, and 1.52 with the second.
- *A stroke wide enough to cover its own fill.* Black text under a 3pt white
  stroke at 10pt is nearly blank, but its fill contrasts, so it passes.
  `pdfplumber` gives no stroke width per character. Judging by the stroke
  whenever one is set would instead flag readable text with a pale, thin
  outline.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, cast

import pdfplumber
from pypdf import PdfReader
from pypdf.generic import ContentStream, DictionaryObject

# In points. The smallest text in the templates is 9pt (the letter's contact
# line; 10pt in the resume), and footnotes usually sit at 7-8pt. This bounds what
# a person can read, so it doesn't move with the template's sizes.
MIN_FONT_SIZE = 6.0

# An allowlist, so that a key nobody thought of fails instead of passing
# unseen. The cost: a harmless new key, say from a Typst upgrade, fails until it
# is added here.
ALLOWED_METADATA = {"/Title", "/Author", "/Producer", "/Creator", "/CreationDate", "/ModDate"}

# WCAG asks for 3:1 (large text) or 4.5:1 for comfortable reading. This asks only
# whether the text can be seen at all, so it is lower. On white, 90% grey has
# 1.25:1 and is flagged; 80% grey, a plausible faint caption, has 1.61:1 and is
# not. A design fainter than the floor is treated as hidden.
MIN_CONTRAST_RATIO = 1.5

# Unicode's `Default_Ignorable_Code_Point` property, without the soft hyphen (see
# below the table). Ordinary combining accents, such as U+0301, are not in it, so
# accented names are never flagged. Written as numbers because the characters
# themselves would be invisible in this file.
_DEFAULT_IGNORABLE_RANGES: list[tuple[int, int]] = [
    (0x034F, 0x034F),  # COMBINING GRAPHEME JOINER
    (0x061C, 0x061C),  # ARABIC LETTER MARK
    (0x115F, 0x1160),  # HANGUL CHOSEONG/JUNGSEONG FILLER
    (0x17B4, 0x17B5),  # KHMER VOWEL INHERENT AQ/AA
    (0x180B, 0x180E),  # Mongolian free variation selectors + vowel separator
    (0x200B, 0x200F),  # ZERO WIDTH SPACE .. RIGHT-TO-LEFT MARK
    (0x202A, 0x202E),  # LRE, RLE, PDF, LRO, RLO (bidi embedding/override)
    (0x2060, 0x206F),  # WORD JOINER .. deprecated invisible operators/isolates
    (0x3164, 0x3164),  # HANGUL FILLER
    (0xFE00, 0xFE0F),  # VARIATION SELECTOR-1 .. VARIATION SELECTOR-16
    (0xFEFF, 0xFEFF),  # ZERO WIDTH NO-BREAK SPACE / BOM
    (0xFFA0, 0xFFA0),  # HALFWIDTH HANGUL FILLER
    (0xFFF0, 0xFFF8),  # unassigned specials reserved as default-ignorable
    (0x1BCA0, 0x1BCA3),  # Shorthand format controls
    (0x1D173, 0x1D17A),  # musical symbol format controls
    (0xE0000, 0xE0FFF),  # Unicode tag block + variation selectors supplement
]

# U+00AD SOFT HYPHEN is left out on purpose. Hyphenated, justified text from any
# word processor is full of them, so flagging it would fail ordinary imported
# PDFs. It carries no text of its own, and `core.checks.naive_extract.normalize`
# removes it before the round-trip gate compares text. A word broken up with soft
# hyphens to dodge a repetition check is not caught here.
#
# The table does include U+200D ZERO WIDTH JOINER, which also joins compound emoji. An
# emoji of that kind is therefore flagged: telling the two uses apart would need
# to know which neighbours are emoji, and such an emoji is rare in a resume.
_DEFAULT_IGNORABLE = re.compile(
    "[" + "".join(f"{chr(lo)}-{chr(hi)}" for lo, hi in _DEFAULT_IGNORABLE_RANGES) + "]"
)

_BIDI_RANGES: list[tuple[int, int]] = [
    (0x202A, 0x202E),  # LRE, RLE, PDF, LRO, RLO
    (0x2066, 0x2069),  # LRI, RLI, FSI, PDI
]
_BIDI_CONTROL = re.compile("[" + "".join(f"{chr(lo)}-{chr(hi)}" for lo, hi in _BIDI_RANGES) + "]")


def is_default_ignorable(text: str) -> bool:
    """True if `text` has a character from `_DEFAULT_IGNORABLE_RANGES`."""
    return _DEFAULT_IGNORABLE.search(text) is not None


class HiddenKind(StrEnum):
    """Every reason `check_hidden` can attach to a `HiddenFinding`."""

    INVISIBLE_TEXT = "invisible_text"
    TINY_TEXT = "tiny_text"
    OFFPAGE_TEXT = "offpage_text"
    METADATA_LEAK = "metadata_leak"
    UNICODE_CHANNEL = "unicode_channel"
    BIDI_OVERRIDE = "bidi_override"
    BACKGROUND_UNKNOWN = "background_unknown"
    FILL_UNKNOWN = "fill_unknown"
    NO_TEXT_LAYER = "no_text_layer"
    NO_PAGES = "no_pages"
    UNPAINTED_TEXT = "unpainted_text"
    FORM_TOO_DEEP = "form_too_deep"


# "This page could not be judged", as opposed to "judged, and something was
# found". Text is trusted after neither.
CANNOT_JUDGE = frozenset(
    {
        HiddenKind.BACKGROUND_UNKNOWN,
        HiddenKind.FILL_UNKNOWN,
        HiddenKind.NO_TEXT_LAYER,
        HiddenKind.NO_PAGES,
        HiddenKind.FORM_TOO_DEEP,
    }
)


@dataclass(frozen=True)
class HiddenFinding:
    """A single reason a document failed the hidden-channel gate."""

    kind: str
    detail: str


def to_rgb(colour: object) -> tuple[float, float, float] | None:
    """`colour` as `pdfplumber` reports it, converted to `(r, g, b)` in `[0, 1]`.

    Accepts a bare number or 1-tuple (grey), a 3-tuple (RGB) and a 4-tuple
    (CMYK). Returns `None` for anything else, such as the pattern name a gradient
    fill arrives as. The CMYK formula is uncalibrated: see "CMYK conversion bias"
    in the module docstring.
    """
    if colour is None:
        return None
    if isinstance(colour, int | float):
        g = float(colour)
        return (g, g, g)
    if isinstance(colour, list | tuple):
        components = cast("list[object] | tuple[object, ...]", colour)
        values = [float(v) for v in components if isinstance(v, int | float)]
        if len(values) == 1:
            g = values[0]
            return (g, g, g)
        if len(values) == 3:
            return (values[0], values[1], values[2])
        if len(values) == 4:
            c, m, y, k = values
            return ((1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k))
    return None


def _relative_luminance(rgb: tuple[float, float, float]) -> float:
    """WCAG relative luminance: linearize each channel, then weight them."""

    def channel(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast_ratio(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    """The WCAG contrast ratio between two colours, always `>= 1.0`."""
    la, lb = _relative_luminance(a), _relative_luminance(b)
    lighter, darker = max(la, lb), min(la, lb)
    return (lighter + 0.05) / (darker + 0.05)


def is_explicit_colour(colour: object) -> bool:
    """True when the document set `colour` itself, False for pdfminer's default.

    `pdfplumber` reports a stroke colour for every character, also when nothing
    is stroked. pdfminer's initial value is the `int` 0, while a colour operator
    always yields `float`s, even for black. So the type tells them apart, and the
    value can't.
    """
    if isinstance(colour, tuple | list):
        values = cast("tuple[object, ...] | list[object]", colour)
        return bool(values) and all(isinstance(v, float) for v in values)
    return isinstance(colour, float)


def page_background(page: Any) -> tuple[float, float, float] | None:
    """The colour behind ordinary text on `page`, or `None` if it can't be determined.

    White when nothing is painted. Otherwise the colour of a filled rectangle
    covering at least 90% of the page, which is how Typst's `#set page(fill: ...)`
    comes out; the last one wins, since later drawing paints over earlier.

    `None` when that rectangle's colour can't be read (a gradient or pattern) or
    the page has no area. Assuming white there would judge the text against a
    background nobody looked at. The cost: a harmless gradient page is reported as
    `background_unknown` and fails too.
    """
    area = float(page.width) * float(page.height)
    if area <= 0:
        # No rectangle can cover a page without area; don't fall through to white.
        return None
    background: tuple[float, float, float] | None = None
    found_unreadable = False
    for rect in page.rects:
        if not rect.get("fill"):
            continue
        covered = float(rect.get("width", 0)) * float(rect.get("height", 0))
        if covered / area < 0.9:
            continue
        colour = to_rgb(rect.get("non_stroking_color"))
        if colour is not None:
            background = colour
            found_unreadable = False
        else:
            background = None
            found_unreadable = True
    if found_unreadable:
        return None
    return background if background is not None else (1.0, 1.0, 1.0)


def _invisible_fill(
    page: Any, page_number: int, background: tuple[float, float, float]
) -> list[HiddenFinding]:
    """Flag text whose fill and explicitly set stroke both fail to contrast with `background`.

    The better of the two contrasts counts, so an outlined heading (white fill,
    black stroke) is not flagged. The stroke counts only when `is_explicit_colour`
    says so: the default stroke is black and would make any white text on white
    look visible. A stroke that covers its own fill is missed; see the module
    docstring.

    A glyph with no readable colour, such as a gradient fill without a stroke, is
    reported as `fill_unknown`, and the scan goes on, so that it can't mask
    invisible text after it. At most one finding of each kind is returned per page.

    A missing fill is judged as black, PDF's initial colour.
    """
    unknown: HiddenFinding | None = None
    for char in page.chars:
        text = str(char.get("text", ""))
        if not text.strip():
            continue
        contrasts: list[float] = []
        raw_fill = char.get("non_stroking_color")
        fill = (0.0, 0.0, 0.0) if raw_fill is None else to_rgb(raw_fill)
        if fill is not None:
            contrasts.append(contrast_ratio(fill, background))
        raw_stroke = char.get("stroking_color")
        if is_explicit_colour(raw_stroke):
            stroke = to_rgb(raw_stroke)
            if stroke is not None:
                contrasts.append(contrast_ratio(stroke, background))
        if not contrasts:
            unknown = unknown or HiddenFinding(
                HiddenKind.FILL_UNKNOWN,
                f"page {page_number}: {text!r} has a fill this check cannot read "
                f"({raw_fill!r}); its visibility could not be judged",
            )
            continue
        if max(contrasts) < MIN_CONTRAST_RATIO:
            return [
                *([unknown] if unknown else []),
                HiddenFinding(
                    HiddenKind.INVISIBLE_TEXT,
                    f"page {page_number}: {text!r} does not contrast against its background",
                ),
            ]
    return [unknown] if unknown else []


def _tiny_text(page: Any, page_number: int) -> list[HiddenFinding]:
    for char in page.chars:
        size = float(char.get("size", 12.0))
        if size < MIN_FONT_SIZE and str(char.get("text", "")).strip():
            return [
                HiddenFinding(HiddenKind.TINY_TEXT, f"page {page_number}: text at {size:.1f}pt")
            ]
    return []


def _offpage_text(page: Any, page_number: int) -> list[HiddenFinding]:
    width, height = float(page.width), float(page.height)
    for char in page.chars:
        if not str(char.get("text", "")).strip():
            continue
        x0, x1 = float(char.get("x0", 0)), float(char.get("x1", 0))
        top, bottom = float(char.get("top", 0)), float(char.get("bottom", 0))
        if x0 < 0 or x1 > width or top < 0 or bottom > height:
            return [
                HiddenFinding(
                    HiddenKind.OFFPAGE_TEXT, f"page {page_number}: glyph outside the page box"
                )
            ]
    return []


def _unicode_channel(page: Any, page_number: int) -> list[HiddenFinding]:
    text = page.extract_text() or ""
    findings: list[HiddenFinding] = []
    if is_default_ignorable(text):
        findings.append(
            HiddenFinding(
                HiddenKind.UNICODE_CHANNEL,
                f"page {page_number}: default-ignorable code points in extracted text",
            )
        )
    if _BIDI_CONTROL.search(text):
        findings.append(
            HiddenFinding(
                HiddenKind.BIDI_OVERRIDE,
                f"page {page_number}: a bidirectional control character reorders extracted text "
                "relative to what a reader sees",
            )
        )
    return findings


# Text rendering modes that paint no ink: 3 is "invisible", 7 adds the glyph
# outlines to the clipping path and nothing else.
_UNPAINTED_MODES = {3, 7}
_SHOW_TEXT = {b"Tj", b"TJ", b"'", b'"'}


# How deep form XObjects may nest before the scan gives up on a page. This is
# here to stop a cycle.
_MAX_FORM_DEPTH = 8


class _FormTooDeepError(Exception):
    pass


def _form(resources: DictionaryObject | None, name: object) -> DictionaryObject | None:
    """The form XObject `name` refers to in `resources`, or `None` if it is not one."""
    if resources is None:
        return None
    xobjects = resources.get("/XObject")
    if xobjects is None:
        return None
    target = cast("DictionaryObject", xobjects.get_object()).get(str(name))
    if target is None:
        return None
    form = cast("DictionaryObject", target.get_object())
    return form if form.get("/Subtype") == "/Form" else None


def _shows_unpainted(
    stream: object, resources: DictionaryObject | None, reader: PdfReader, mode: int, depth: int
) -> int | None:
    """The rendering mode of the first text shown unpainted in `stream`, or `None`.

    Follows `Do` into form XObjects. A form starts in the mode in force where it
    is drawn, and a mode it sets ends with it.
    """
    if depth > _MAX_FORM_DEPTH:
        raise _FormTooDeepError
    saved: list[int] = []
    operations = cast("list[tuple[list[object], bytes]]", ContentStream(stream, reader).operations)
    for operands, operator in operations:
        if operator == b"q":
            saved.append(mode)
        elif operator == b"Q":
            mode = saved.pop() if saved else 0
        elif operator == b"Tr" and operands:
            mode = int(cast("int", operands[0]))
        elif operator in _SHOW_TEXT and mode in _UNPAINTED_MODES:
            return mode
        elif operator == b"Do" and operands:
            form = _form(resources, operands[0])
            if form is not None:
                inner = form.get("/Resources")
                inner_resources = (
                    cast("DictionaryObject", inner.get_object()) if inner is not None else resources
                )
                found = _shows_unpainted(form, inner_resources, reader, mode, depth + 1)
                if found is not None:
                    return found
    return None


def _unpainted_text(pdf_path: Path) -> list[HiddenFinding]:
    """Flag a page that shows text while the rendering mode paints no ink.

    Such text extracts in full with an ordinary colour and size, and `pdfplumber`
    doesn't give the mode per character, so this reads the content stream itself,
    form XObjects included.

    An OCR'd scan stores its text layer the same way, in mode 3. The two can't be
    told apart here, so both are reported. Forms nested deeper than
    `_MAX_FORM_DEPTH` are reported as `form_too_deep`.
    """
    findings: list[HiddenFinding] = []
    reader = PdfReader(str(pdf_path))
    for page_number, page in enumerate(reader.pages):
        contents = page.get_contents()
        if contents is None:
            continue
        try:
            page_resources = page.get("/Resources")
            resources = (
                cast("DictionaryObject", page_resources.get_object())
                if page_resources is not None
                else None
            )
            mode = _shows_unpainted(contents, resources, reader, 0, 0)
        except _FormTooDeepError:
            findings.append(
                HiddenFinding(
                    HiddenKind.FORM_TOO_DEEP,
                    f"page {page_number}: form XObjects nest past {_MAX_FORM_DEPTH} levels; "
                    "unpainted-text screening could not finish",
                )
            )
            continue
        if mode is not None:
            findings.append(
                HiddenFinding(
                    HiddenKind.UNPAINTED_TEXT,
                    f"page {page_number}: text is drawn in rendering mode {mode}, which "
                    "paints no ink -- either hidden text or an OCR text layer",
                )
            )
    return findings


def _metadata_leak(pdf_path: Path) -> list[HiddenFinding]:
    reader = PdfReader(str(pdf_path))
    metadata = reader.metadata
    present: set[str] = {str(key) for key in metadata} if metadata is not None else set()
    extra = present - ALLOWED_METADATA
    if not extra:
        return []
    return [HiddenFinding(HiddenKind.METADATA_LEAK, f"unexpected metadata keys: {sorted(extra)}")]


def check_hidden(pdf_path: Path) -> tuple[str, list[HiddenFinding]]:
    """Run every check in this module on `pdf_path`.

    Returns `("fail", findings)` if there is any finding, else `("pass", [])`. The
    per-character checks stop at their first hit on a page, so the findings do not
    list every glyph. Metadata is checked once for the document.

    A page whose background is unknown gets `background_unknown`, and
    `invisible_text` is not run on it.

    A bidirectional control yields both `unicode_channel` and `bidi_override`. The
    second says that the letters are visible but extract in another order than
    they are read in.
    """
    findings: list[HiddenFinding] = []
    with pdfplumber.open(str(pdf_path)) as pdf:
        if not pdf.pages:
            findings.append(
                HiddenFinding(HiddenKind.NO_PAGES, "document has no pages; nothing was screened")
            )
        for page_number, page in enumerate(pdf.pages):
            if not any(str(c.get("text", "")).strip() for c in page.chars):
                # The per-character checks have nothing to look at here and would
                # pass the page.
                findings.append(
                    HiddenFinding(
                        HiddenKind.NO_TEXT_LAYER,
                        f"page {page_number}: no text layer; nothing on this page "
                        "could be screened or read by a parser",
                    )
                )
            background = page_background(page)
            if background is None:
                findings.append(
                    HiddenFinding(
                        HiddenKind.BACKGROUND_UNKNOWN,
                        f"page {page_number}: background fill could not be determined; "
                        "invisible-text check skipped for this page",
                    )
                )
            else:
                findings.extend(_invisible_fill(page, page_number, background))
            findings.extend(_tiny_text(page, page_number))
            findings.extend(_offpage_text(page, page_number))
            findings.extend(_unicode_channel(page, page_number))
    findings.extend(_unpainted_text(pdf_path))
    findings.extend(_metadata_leak(pdf_path))
    return ("fail" if findings else "pass"), findings
