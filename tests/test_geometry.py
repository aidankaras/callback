"""PDF geometry: line clustering, bullet-block segmentation, page fill.

Every test here renders the real fixture document once (module-scoped) and
measures its actual PDF, rather than asserting against a hand-built
expectation of what Typst *should* produce — the whole point of this module
is that Typst's own introspection cannot be trusted for line counts (see
`core.render.geometry`), so its tests can't trust a hand-rolled substitute
either.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from core.profile.models import Identity
from core.render.geometry import (
    TEMPLATE_Y_MARGIN,
    Line,
    Word,
    bullet_blocks,
    extract_lines,
    page_fill,
)
from core.render.typst import DEFAULT_FONT, REPO_ROOT, compile_source, render
from core.resume.models import Bullet, Entry, ResumeDoc, Section

LONG = (
    "Owned the migration of the nightly reporting pipeline to a partitioned store, "
    "coordinating the cutover across three separate teams and their release calendars"
)


def _doc() -> ResumeDoc:
    return ResumeDoc(
        identity=Identity(name="Dana Vex", email="dana@example.com"),
        sections=[
            Section(
                title="Experience",
                entries=[
                    Entry(
                        heading="Northwind Analytics",
                        subheading="Data Engineer",
                        location="Boston, MA",
                        start="Jun 2024",
                        end="Aug 2025",
                        bullets=[
                            Bullet(text="Cut the queue to 300 items", sources=["a"]),
                            Bullet(text=LONG, sources=["b"]),
                        ],
                    ),
                ],
            )
        ],
    )


@pytest.fixture(scope="module")
def pdf(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("geom") / "r.pdf"
    render(_doc(), out)
    return out


@pytest.mark.slow
def test_mixed_size_runs_are_one_line(tmp_path: Path) -> None:
    """A bold 10.5pt heading and a 9pt right-hand run share a baseline but
    land 0.28pt apart in `top`, because the two sizes have different ascents.
    Clustering on exact (or rounded) tops splits that one visual line in two.

    The template no longer sets two sizes on one row, so this builds the row
    directly; any template that brings one back is covered. The premise is
    asserted first: with no tolerance, the row does split. Mutation: default
    `tolerance_ratio` to 0.0 in `extract_lines` -- this fails.
    """
    out = tmp_path / "mixed.pdf"
    compile_source(
        '#set page(paper: "us-letter")\n'
        f'#set text(font: "{DEFAULT_FONT}", size: 10.5pt)\n'
        '#grid(columns: (1fr, auto), text(weight: "bold")[Northwind Analytics],'
        " text(size: 9pt)[Boston, MA])\n",
        out,
    )
    assert len(extract_lines(out, tolerance_ratio=0.0)) == 2, "fixture no longer splits"

    assert [ln.text for ln in extract_lines(out)] == ["Northwind Analytics Boston, MA"]


@pytest.mark.slow
def test_a_two_row_header_is_two_lines(pdf: Path) -> None:
    """Employer and dates on one row, title and place on the next."""
    texts = [ln.text for ln in extract_lines(pdf)]
    assert "Northwind Analytics Jun 2024 \u2013 Aug 2025" in texts, texts
    assert "Data Engineer Boston, MA" in texts, texts


@pytest.mark.slow
def test_bullet_blocks_count_their_own_lines(pdf: Path) -> None:
    """Mutation: swapping the continuation-line test in `bullet_blocks`
    from `abs(line.x0 - body_x0) < 1.0` to an always-false condition
    (never attach continuations) would still find both bullet starts but
    collapse the long bullet to a single line, failing
    `blocks[1].line_count >= 2`.
    """
    blocks = bullet_blocks(extract_lines(pdf))
    assert len(blocks) == 2
    assert blocks[0].line_count == 1
    assert blocks[1].line_count >= 2, "the long bullet should wrap"


@pytest.mark.slow
def test_last_line_words_support_widow_detection(pdf: Path) -> None:
    """The long bullet's second line reads "separate teams and their release calendars", six words.
    The exact count is asserted because `>= 1` would also pass on the wrong line. Mutation: index
    `self.lines[0]` (18 words) -- this fails.

    6 is measured, not an invariant. Change it only after looking at the rendered PDF, and never to
    a bound."""
    blocks = bullet_blocks(extract_lines(pdf))
    assert blocks[1].last_line_words == 6


@pytest.mark.slow
def test_page_fill_is_a_fraction(pdf: Path) -> None:
    """The right fraction on this fixture is 0.1711: `(bottom - top) / (792 - 64.8)` points, a
    US-letter page less the template's 0.45in margins. The full page height gives 0.1571 and a 0.5in
    margin 0.1728, and `0 < fill < 1` would pass all three. Mutation: drop the margin in
    `page_fill`, or set `TEMPLATE_Y_MARGIN` to 36.0 -- this fails.

    The interval is measured, not an invariant. Change it only after looking at the rendered PDF."""
    fills = page_fill(pdf)
    assert len(fills) == 1
    assert 0.170 < fills[0] < 0.172


def test_page_fill_margin_matches_the_template() -> None:
    """`page_fill` cannot read margins from a PDF, so it carries a copy of the
    template's. Mutation: change the template's y margin -- this fails."""
    template = (REPO_ROOT / "templates" / "resume.typ").read_text()
    match = re.search(r"set page\([^)]*margin: \(x: [\d.]+in, y: ([\d.]+)in\)", template)
    assert match, "the template's page margin is no longer written as this test expects"
    assert float(match.group(1)) * 72 == pytest.approx(TEMPLATE_Y_MARGIN)


@pytest.mark.slow
def test_bullet_marker_is_literal_text(pdf: Path) -> None:
    """`bullet_blocks` finds a bullet by its marker as an extracted word, which works only while the
    template prints the marker as text. If it were drawn as a shape, `bullet_blocks` would return no
    blocks and no error. Mutation: match another glyph, such as "◦" -- this fails."""
    lines = extract_lines(pdf)
    markers = [w.text for ln in lines for w in ln.words if w.text == "•"]
    assert len(markers) == 2, "bullet marker glyph not found as extractable text"


@pytest.mark.slow
def test_geometry_snapshot_is_stable(pdf: Path) -> None:
    """A Typst upgrade, another font or a template change that moves a line break must fail here,
    since every layout verdict counts lines.

    Measured on `LONG`: the first bullet is one line, and the long one breaks after "across three
    separate". Change the numbers only after looking at the rendered PDF. Mutation: a
    `tolerance_ratio` that merges or splits a line -- this fails."""
    blocks = bullet_blocks(extract_lines(pdf))
    observed = [b.line_count for b in blocks]
    assert observed == [1, 2], (
        f"line counts changed to {observed}; re-baseline only after inspecting the PDF"
    )


def _synthetic_bullet_lines(*continuation_x0: float) -> list[Line]:
    """A marker line at x=36 with body text at x=46, plus continuations.

    Built by hand rather than rendered so the horizontal offsets under test
    are exact. The body column at 46 is 10pt right of the marker at 36,
    matching the grid column width the real template uses.
    """
    marker = Line(
        page=0,
        top=100.0,
        words=[
            Word(text="\N{BULLET}", x0=36.0, x1=40.0, top=100.0),
            Word(text="Shipped", x0=46.0, x1=80.0, top=100.0),
        ],
    )
    rest = [
        Line(
            page=0,
            top=110.0 + i * 10,
            words=[Word(text="more", x0=x, x1=x + 30, top=110.0 + i * 10)],
        )
        for i, x in enumerate(continuation_x0)
    ]
    return [marker, *rest]


def test_continuation_slack_bounds_attachment_in_both_directions() -> None:
    """`continuation_slack` is how far a wrapped line's left edge may sit from the first body
    line's. Too narrow drops real continuations; too wide swallows the next heading. A line 0.5pt
    off attaches at the 1.0pt default, one 2.0pt off (a heading at a nearby indent) does not, and
    3.0pt attaches both. Mutation: hardcode `1.0` in the comparison -- the 3.0pt case fails."""
    lines = _synthetic_bullet_lines(46.5, 48.0)

    default = bullet_blocks(lines)
    assert default[0].line_count == 2, "a 0.5pt offset continuation should attach"

    loosened = bullet_blocks(lines, continuation_slack=3.0)
    assert loosened[0].line_count == 3, "a 2.0pt offset should attach once slack exceeds it"
