"""Draw the README's pictures from a real run of the worked example.

    uv run python scripts/demo_svg.py

It runs `scripts/demo.py` and writes three files to `docs/images/`:

- `demo.svg`, the recording: one scene for each command, its lines coming up in the order they were
  printed. Each line is one `<text class="out">` element, coloured but otherwise unchanged.
- `demo.txt`, the same output as plain text, for a reader who can't see the recording.
- `example-resume.png`, the finished resume of that run, cut below its last line.

`scripts/demo.py` says which few lines are its own. Nothing the program says is typed by hand:
`tests/test_demo.py` runs the demo again and fails if the recording or the text differs from its
output. The caption above each scene (`class="title"`) is written here and is not part of that
comparison.

Where animation is off or not supported, the recording is a still of the refused draft. The colours
are checked against the background for WCAG AA contrast (4.5:1) before anything is written.
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path
from xml.sax.saxutils import escape

import demo
import pdfplumber

ROOT = Path(__file__).resolve().parent.parent
IMAGES = ROOT / "docs" / "images"

TITLE = "callback, run on a made-up person's resume"
# One caption for each command `scripts/demo.py` prints, in order.
SCENES = (
    "1 of 5: you confirm your facts, once, in your own terminal",
    "2 of 5: a draft with an invented number and tool is refused",
    "3 of 5: nothing is flagged, though bullet 1 claims more than its fact",
    "4 of 5: Claude Opus 5.6, as second reader, names bullet 1. It can miss one",
    "5 of 5: the finished PDF and its report, in your folder",
)
READER = "claude-opus-5-6"  # the model the fourth caption names
STILL = 1  # the scene shown where nothing moves

BACKGROUND = "#0d1117"
COLOURS = {
    "text": "#e6edf3",
    "title": "#9da7b3",
    "prompt": "#79c0ff",
    "pass": "#56d364",
    "fail": "#ff7b72",
    "warn": "#e3b341",
}

FONT_SIZE = 14
CHAR_WIDTH = 8.43  # a 14px monospace advance (0.602em), used only to size the canvas
LINE_HEIGHT = 18
PAD = 18

# Seconds: between two lines coming up, and how long a finished scene stays.
LINE_SECONDS = 0.12
HOLD_SECONDS = 8


def _luminance(colour: str) -> float:
    channels = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(fg: str, bg: str) -> float:
    """WCAG 2 contrast ratio between two `#rrggbb` colours."""
    hi, lo = sorted((_luminance(fg), _luminance(bg)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _coloured(text: str, colour: str, *, bold: bool = False) -> str:
    weight = ' font-weight="bold"' if bold else ""
    return f'<tspan fill="{COLOURS[colour]}"{weight}>{escape(text)}</tspan>'


def _spans(line: str) -> str:
    """One output line as escaped SVG text: commands, answers and verdicts coloured."""
    if line.startswith("$ "):
        return _coloured(line, "prompt")
    for head, colour in (
        ("FAIL", "fail"),
        ("NOT READY.", "fail"),
        ("NOTHING FLAGGED", "pass"),
        ("READY TO READ.", "pass"),
        ("LINES TO READ AGAIN", "warn"),
    ):
        if line.startswith(head):
            return _coloured(head, colour, bold=True) + escape(line[len(head) :])
    if line.endswith(": y"):
        return escape(line[:-1]) + _coloured("y", "prompt", bold=True)
    stripped = line.rstrip()
    last = stripped.rsplit(" ", 1)[-1]
    if line.startswith("  ") and last in ("pass", "warn", "fail"):
        return escape(stripped[: -len(last)]) + _coloured(last, last)
    return escape(line)


def scenes(output: str) -> list[list[str]]:
    """The demo's output, one list of lines for each command."""
    out: list[list[str]] = []
    for line in output.splitlines():
        if line.startswith("$ "):
            out.append([])
        out[-1].append(line)
    return out


def _keyframes(name: str, start: float, end: float, total: float) -> str:
    """Shown from `start` to `end` seconds of a loop of `total`. With `step-end` timing each
    value holds until the next one."""
    steps = {0.0: 0, 100 * start / total: 1, 100 * end / total: 0}
    return (
        f"@keyframes {name}{{" + "".join(f"{t:.3f}%{{opacity:{o}}}" for t, o in steps.items()) + "}"
    )


def draw(output: str) -> str:
    """The SVG document for the demo's `output`."""
    parts = scenes(output)
    if len(parts) != len(SCENES):
        sys.exit(f"scripts/demo.py runs {len(parts)} commands; there are {len(SCENES)} captions")
    lines = [line for part in parts for line in part]
    width = round(2 * PAD + CHAR_WIDTH * max(len(x) for x in (*lines, *SCENES)))
    body_top = PAD + LINE_HEIGHT + 14
    height = body_top + LINE_HEIGHT * max(map(len, parts)) + PAD

    # A line waits for those above it; the whole scene ends at once.
    lengths = [LINE_SECONDS * len(part) + HOLD_SECONDS for part in parts]
    total = sum(lengths)
    style = ["text{white-space:pre}"]
    body: list[str] = []
    start = 0.0
    for s, (caption, part) in enumerate(zip(SCENES, parts, strict=True)):
        end = start + lengths[s]
        still = "1" if s == STILL else "0"

        for name, at in [
            (f"s{s}", 0.0),
            *((f"s{s}l{i}", LINE_SECONDS * i) for i in range(len(part))),
        ]:
            style.append(_keyframes(name, start + at, end, total))
            style.append(f".{name}{{animation:{name} {total:.2f}s step-end infinite}}")
        body.append(f'<g opacity="{still}" class="s{s}">')
        body.append(
            f'<text class="title" x="{PAD}" y="{PAD + LINE_HEIGHT - 6}" '
            f'fill="{COLOURS["title"]}">{escape(caption)}</text>'
        )
        for i, line in enumerate(part):
            y = body_top + LINE_HEIGHT * (i + 1) - 6
            text = f'<text class="out" x="{PAD}" y="{y}">{_spans(line)}</text>'
            body.append(f'<g class="s{s}l{i}">{text}</g>')
        body.append("</g>")
        start = end
    style.append("@media (prefers-reduced-motion:reduce){g{animation:none!important}}")
    rule_y = body_top - 8
    return "\n".join(
        [
            '<svg xmlns="http://www.w3.org/2000/svg" xml:space="preserve" '
            f'width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
            'role="img" aria-labelledby="t">',
            f'<title id="t">{escape(TITLE)}</title>',
            "<style>",
            *style,
            "</style>",
            f'<rect width="{width}" height="{height}" rx="8" fill="{BACKGROUND}"/>',
            f'<line x1="{PAD}" y1="{rule_y}" x2="{width - PAD}" y2="{rule_y}" '
            f'stroke="{COLOURS["title"]}" stroke-width="1"/>',
            f'<g font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" '
            f'font-size="{FONT_SIZE}" fill="{COLOURS["text"]}">',
            *body,
            "</g>",
            "</svg>",
            "",
        ]
    )


def run_demo(pdf: Path) -> str:
    """What `scripts/demo.py` prints, its finished resume saved to `pdf`; exits if the demo
    itself reports a mismatch."""
    out, said = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(said):
        code = demo.main([], pdf=pdf)
    if code != 0:
        sys.exit(f"scripts/demo.py exited {code}:\n{out.getvalue()}{said.getvalue()}")
    return out.getvalue()


def page_picture(pdf: Path, out: Path) -> None:
    """The first page of `pdf` as a picture, down to a margin below its last word."""
    with pdfplumber.open(str(pdf)) as document:
        page = document.pages[0]
        words = page.extract_words()
        margin = min(w["top"] for w in words)
        bottom = min(page.height, max(w["bottom"] for w in words) + margin)
        box = (0, 0, page.width, bottom)
        page.crop(box).to_image(resolution=144, antialias=True).original.convert("RGB").save(
            out, optimize=True
        )


def main() -> int:
    for name, colour in COLOURS.items():
        ratio = contrast(colour, BACKGROUND)
        if ratio < 4.5:
            sys.exit(f"colour {name} {colour} has contrast {ratio:.2f} against {BACKGROUND}")
    models = {x["model"] for x in json.loads(demo.ANSWERS.read_text(encoding="utf-8")).values()}
    if models != {READER}:
        sys.exit(f"the saved answers are from {sorted(models)}; the caption names {READER}")
    with tempfile.TemporaryDirectory() as folder:
        pdf = Path(folder) / "resume.pdf"
        output = run_demo(pdf)
        page_picture(pdf, IMAGES / "example-resume.png")
    (IMAGES / "demo.svg").write_text(draw(output), encoding="utf-8", newline="\n")
    (IMAGES / "demo.txt").write_text(output, encoding="utf-8", newline="\n")
    print("wrote docs/images/demo.svg, demo.txt and example-resume.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
