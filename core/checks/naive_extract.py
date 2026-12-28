"""A deliberately pessimistic text extractor, for the round-trip gate.

Typst writes text in logical order, so an extractor that follows the content stream
reads even a two-column page correctly. That would show only that the renderer and
the reader agree. This module stands for a careless parser: it ignores the stream
order, groups words into rows by height, reads each row left to right, and takes a
wide gap for a field boundary.

**It must not become a better reader.** Rows are formed by rounding a word's `top`,
which can split one line or merge two. `core.render.geometry` clusters by distance
instead, because it has to report what was really printed. Doing that here would
make this reader better than the parsers it stands for, and the gate could then
pass a scrambled layout. docs/design-notes/01-adversarial-extraction.md has the reasoning.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any

import pdfplumber

_DASHES = dict.fromkeys(map(ord, "‐‑‒–—―−"), "-")  # noqa: RUF001
_QUOTES = {ord("“"): '"', ord("”"): '"', ord("‘"): "'", ord("’"): "'"}  # noqa: RUF001
_DROP = dict.fromkeys(map(ord, "•­​‌‍﻿"), None)


def normalize(text: str) -> str:
    """Fold away differences that come from rendering, not from content.

    - `NFKC` replaces compatibility forms: a ligature becomes its letters, a fullwidth
      form its ordinary one. It leaves curly quotes and most dashes alone, so
      `_DASHES` and `_QUOTES` fold those.
    - `_DROP` removes bullet markers and characters with no width: the soft hyphen,
      the zero-width space and joiners, and the byte order mark. The templates don't
      hyphenate, but pasted text may bring a soft hyphen along.
    - Any run of whitespace becomes one space. `\\s` covers every Unicode space.
    """
    folded = unicodedata.normalize("NFKC", text)
    folded = folded.translate(_DASHES | _QUOTES | _DROP)
    return re.sub(r"\s+", " ", folded).strip()


def naive_segments(
    pdf_path: Path, *, y_tolerance: float = 3.0, gap_factor: float = 2.0
) -> list[list[str]]:
    """Read `pdf_path` by position, as a careless parser would.

    Words belong to one row when `round(top / y_tolerance)` is equal. In a row, a gap
    wider than `gap_factor` times the page's median character width
    (`_space_advance`) starts a new segment; a narrower one is a space. So
    "Northwind Analytics" and a right-aligned "Boston, MA" on one row are two
    segments.

    The margins of `gap_factor=2.0`, measured on renders: on a one-entry resume the
    threshold is 10.1pt, against at most 6.3pt between a marker and its bullet and
    5.0pt between the words of the 20pt name, and 338pt between an employer and the
    date at the right. On the two-column fixture it is 8.8pt, against word gaps of
    2.5pt and a column gap of at least 102pt.

    Returns one list of segments per row, top to bottom, without blank segments.
    """
    out: list[list[str]] = []
    with pdfplumber.open(str(pdf_path)) as pdf:
        for page in pdf.pages:
            # The order of `words` doesn't matter: they are grouped by height and
            # sorted by `x0` below. `use_text_flow=False` therefore changes nothing
            # today. Keep it: if a later change relied on the input order, stream
            # order would make this reader too good.
            words = page.extract_words(use_text_flow=False)
            space = _space_advance(words)
            bands: dict[int, list[dict[str, Any]]] = {}
            for word in words:
                bands.setdefault(round(float(word["top"]) / y_tolerance), []).append(word)
            for key in sorted(bands):
                row = sorted(bands[key], key=lambda w: float(w["x0"]))
                segments: list[str] = []
                buffer: list[str] = []
                previous_x1: float | None = None
                for word in row:
                    x0, x1 = float(word["x0"]), float(word["x1"])
                    if previous_x1 is not None and (x0 - previous_x1) > gap_factor * space:
                        segments.append(normalize(" ".join(buffer)))
                        buffer = []
                    buffer.append(str(word["text"]))
                    previous_x1 = x1
                if buffer:
                    segments.append(normalize(" ".join(buffer)))
                out.append([s for s in segments if s])
    return out


def _space_advance(words: list[dict[str, Any]]) -> float:
    """The median character width over the page's words, the unit of `gap_factor`.

    A relative unit keeps `gap_factor` valid at other font sizes. It is a median so
    that one odd token doesn't move the threshold for the page; with an even number of
    words it is the upper of the two middle values. Without words it is 3.0.

    The width grows with the font size and is taken over the whole page. The risk is
    a page of mostly small text with one row set much larger: the threshold drops
    while that row's word gaps grow, and one field is split in two. In
    `templates/resume.typ` the largest text is the 20pt name, whose word gap has a
    margin of 2 (5.0pt against 10.1pt). Measure again after changing the sizes.
    """
    widths = [
        (float(w["x1"]) - float(w["x0"])) / max(len(str(w["text"])), 1)
        for w in words
        if str(w["text"]).strip()
    ]
    if not widths:
        return 3.0
    widths.sort()
    return widths[len(widths) // 2]


def naive_text(pdf_path: Path) -> str:
    """`naive_segments` as one string: tabs between segments, newlines between rows.

    The tab keeps a field boundary apart from a space inside a field.
    """
    return "\n".join("\t".join(line) for line in naive_segments(pdf_path))
