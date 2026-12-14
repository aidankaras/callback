"""Draw `docs/images/demo.svg`, the terminal picture at the top of the README.

    uv run python scripts/demo_svg.py

It runs `scripts/demo.py`, takes what it prints line by line, and writes each
line into the picture as one `<text class="out">` element, coloured but
otherwise unchanged. Nothing in the picture is typed by hand: `tests/test_demo.py`
runs the demo again and fails if the picture's lines differ from its output.
The two lines above the output (`class="title"`) say what the reader is
looking at and are not part of the comparison.

The colours are checked against the background for WCAG AA contrast (4.5:1)
before anything is written.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "images" / "demo.svg"

TITLE = (
    "Output of scripts/demo.py on a synthetic candidate's resume draft.",
    "First build: the draft with one invented bullet. "
    "Second build: the same draft with the lines naming Kubernetes removed.",
)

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


def _luminance(colour: str) -> float:
    channels = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(fg: str, bg: str) -> float:
    """WCAG 2 contrast ratio between two `#rrggbb` colours."""
    hi, lo = sorted((_luminance(fg), _luminance(bg)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _spans(line: str) -> str:
    """One output line as escaped SVG text, with the verdict words coloured."""
    words = line.split(" ")
    if line.startswith("$ "):
        return f'<tspan fill="{COLOURS["prompt"]}">{escape(line)}</tspan>'
    if words[0] in ("PASS", "FAIL"):
        head = f'<tspan fill="{COLOURS[words[0].lower()]}" font-weight="bold">{words[0]}</tspan>'
        return head + escape(line[len(words[0]) :])
    stripped = line.rstrip()
    last = stripped.rsplit(" ", 1)[-1]
    if line.startswith("  ") and last in ("pass", "warn", "fail"):
        start = escape(stripped[: -len(last)])
        return f'{start}<tspan fill="{COLOURS[last]}">{last}</tspan>'
    return escape(line)


def draw(output: str) -> str:
    """The SVG document for the demo's `output`."""
    lines = output.splitlines()
    width = round(2 * PAD + CHAR_WIDTH * max(len(x) for x in (*lines, *TITLE)))
    body_top = PAD + LINE_HEIGHT * len(TITLE) + 14
    height = body_top + LINE_HEIGHT * len(lines) + PAD
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" xml:space="preserve" '
        f'width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        'role="img" aria-labelledby="t">',
        f'<title id="t">{escape(" ".join(TITLE))}</title>',
        f'<rect width="{width}" height="{height}" rx="8" fill="{BACKGROUND}"/>',
        f'<g font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" '
        f'font-size="{FONT_SIZE}" fill="{COLOURS["text"]}">',
    ]
    for i, line in enumerate(TITLE):
        y = PAD + LINE_HEIGHT * (i + 1) - 6
        parts.append(
            f'<text class="title" x="{PAD}" y="{y}" fill="{COLOURS["title"]}">{escape(line)}</text>'
        )
    rule_y = body_top - 8
    parts.append(
        f'<line x1="{PAD}" y1="{rule_y}" x2="{width - PAD}" y2="{rule_y}" '
        f'stroke="{COLOURS["title"]}" stroke-width="1"/>'
    )
    for i, line in enumerate(lines):
        y = body_top + LINE_HEIGHT * (i + 1) - 6
        parts.append(f'<text class="out" x="{PAD}" y="{y}">{_spans(line)}</text>')
    parts.append("</g>")
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def demo_output() -> str:
    """What `scripts/demo.py` prints; exits if the demo itself reports a mismatch."""
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "demo.py")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if result.returncode != 0:
        sys.exit(f"scripts/demo.py exited {result.returncode}:\n{result.stdout}{result.stderr}")
    return result.stdout


def main() -> int:
    for name, colour in COLOURS.items():
        ratio = contrast(colour, BACKGROUND)
        if ratio < 4.5:
            sys.exit(f"colour {name} {colour} has contrast {ratio:.2f} against {BACKGROUND}")
    OUT.write_text(draw(demo_output()), encoding="utf-8", newline="\n")
    print(f"wrote {OUT.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
