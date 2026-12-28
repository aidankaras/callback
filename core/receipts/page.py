"""The receipts page as HTML: the resume set as the PDF sets it, with a mark beside each line.

The page is one document. Its style and script are in it, its typeface is the resume's own,
served from the same place, and it names no other address. Every word that comes from the
resume or a fact is escaped here, and the data the script draws from is JSON with its angle
brackets and ampersands written as escapes, so none of it can end the script it sits in.
The script (`page.js`) draws what it is given and asks the server to check a wording; it
holds no rule of its own.

The same page is also built as a folder of files, with a made-up person, for anyone to try in a
browser (`browser-demo/`). What differs there is a `Place`: a few sentences and addresses, and
who answers a check.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from html import escape
from pathlib import Path
from typing import Any

from core.render.typst import FONT_DIR
from core.resume.models import SUMMARY_TITLE, Entry, ResumeDoc, Section
from core.review import plain

_HERE = Path(__file__).resolve().parent
# The typeface of `templates/resume.typ`, under the names the page asks for.
FONTS = {
    "regular.otf": FONT_DIR / "LibertinusSerif-Regular.otf",
    "bold.otf": FONT_DIR / "LibertinusSerif-Bold.otf",
    "italic.otf": FONT_DIR / "LibertinusSerif-Italic.otf",
}

# One drawing holds every shape; the style sheet shows the one for the line's state.
# A disc, as the resume's own bullet; a ring; a cross; and a dash, for a wording the page
# could not have checked.
_SHAPE = (
    '<svg class="shape" viewBox="0 0 14 14" aria-hidden="true" focusable="false">'
    '<circle class="s-backed" cx="7" cy="7" r="2.6"/>'
    '<circle class="s-look" cx="7" cy="7" r="4.6" fill="none" stroke-width="1.9"/>'
    '<path class="s-refused" d="M2.6 2.6l8.8 8.8M11.4 2.6l-8.8 8.8" fill="none" '
    'stroke-width="2.1" stroke-linecap="round"/>'
    '<path class="s-unchecked" d="M2.6 7h8.8" fill="none" stroke-width="2.1" '
    'stroke-linecap="round"/></svg>'
)
KEY = (
    (
        "backed",
        "The check accepts its numbers, dates, tools and names. Its meaning is not checked.",
    ),
    ("look", "Claude questioned its meaning, or the build left a note."),
    (
        "refused",
        "The check could not match something in it to your fact, or the build refused its wording.",
    ),
)
_WORDS = {"backed": "backed", "look": "look at this", "refused": "refused"}
# What a build checks, as its report says it (`core.copyout.report_text`); only the last
# sentence differs, since this page is also shown to people whose resume it is not.
_CHECKED = (
    "What was checked: numbers, dates, tools and names against the facts you confirmed, and "
    "whether the PDF reads back as text. What was not: whether a line means the same as its "
    "fact. That part is for a person to judge."
)


@dataclass(frozen=True)
class Place:
    """What the page says and loads that depends on where it is served from. All of it is HTML
    written in this repository: nothing from a resume or a fact belongs here, except through
    the `{name}`, `{job}` and `{standing}` that `render` fills in, escaped."""

    lede: str
    foot: str
    title: str = "Receipts: {name}, {job}"
    # Where the typeface is, as the style sheet should ask for it.
    fonts: str = "/font/"
    # More for the head, for under the lede, for the end of the style sheet, and a script that
    # runs before the page's own.
    head: str = ""
    under: str = ""
    style: str = ""
    script: str = ""


SERVED = Place(
    lede=(
        "Your resume for <b>{job}</b>. {standing} Choose a line to see its fact, or try other "
        "words. Your draft stays as it is."
    ),
    foot=(
        "Served by callback from this computer only. If Claude opened it, it stops when you quit "
        "Claude Code; if you ran the command yourself, with Ctrl-C in that terminal. Left alone, "
        "it stops after an hour without use."
    ),
)


def contact_line(doc: ResumeDoc) -> list[str]:
    """The parts of the line under the name, in the order the PDF prints them."""
    identity = doc.identity
    parts = [identity.location, identity.email, identity.phone, *identity.links]
    return [p for p in parts if p]


def _dates(entry: Entry) -> str:
    return " \u2013 ".join(d for d in (entry.start, entry.end) if d)


def _row(kind: str, view: Mapping[str, Any], inner: str, also: str = "") -> str:
    """One line that can be chosen: a button holding its text, its state in a word, its shape."""
    return (
        f'<div class="row"><button type="button" class="line {kind}{also}" '
        f'id="{kind[0]}{view["id"]}" data-{kind}="{view["id"]}" '
        f'data-state="{escape(view["state"])}" aria-expanded="false">'
        f'<span class="text">{inner}</span><span class="vh">, </span>'
        f'<span class="word">{escape(view["word"])}</span>{_SHAPE}</button></div>'
    )


def _entry(entry: Entry, head: Mapping[str, Any]) -> str:
    when, place = _dates(entry), entry.location or ""
    if not (entry.subheading and place and when):
        # As the template does: whatever stands on the right goes on the heading's row.
        when, place = "  ".join(p for p in (place, when) if p), ""
    parts = [f'<span class="org">{escape(plain(entry.heading))}</span>']
    parts.append(f'<span class="when">{escape(plain(when))}</span>')
    if entry.subheading:
        parts.append(f'<span class="sub">{escape(plain(entry.subheading))}</span>')
        parts.append(f'<span class="place">{escape(plain(place))}</span>')
    return _row("head", head, "".join(parts))


def _skills(section: Section) -> str:
    rows = [escape(plain(", ".join(section.skills)))] if section.skills else []
    rows += [
        f"<b>{escape(plain(group.label))}:</b> {escape(plain(', '.join(group.skills)))}"
        for group in section.skill_groups
    ]
    return "".join(f'<span class="grp">{row}</span>' for row in rows)


def _sheet(doc: ResumeDoc, data: Mapping[str, Any]) -> str:
    lines: Sequence[Mapping[str, Any]] = data["lines"]
    heads: Sequence[Mapping[str, Any]] = data["heads"]
    parts: Sequence[Mapping[str, Any]] = data["parts"]
    contact = '<span class="bar"> | </span>'.join(
        f"<span>{escape(plain(p))}</span>" for p in contact_line(doc)
    )
    out = [f'<p class="name">{escape(plain(doc.identity.name))}</p>']
    out.append(_row("part", parts[0], contact, " contact"))
    at = 0
    if doc.summary:
        out.append(f"<section><h2>{escape(SUMMARY_TITLE)}</h2>")
        for _ in doc.summary:
            out.append(_row("line", lines[at], escape(lines[at]["text"])))
            at += 1
        out.append("</section>")
    entry_at, part_at = 0, 1
    for section in doc.sections:
        out.append(f"<section><h2>{escape(plain(section.title))}</h2>")
        if section.all_skills:
            out.append(_row("part", parts[part_at], _skills(section)))
            part_at += 1
        for entry in section.entries:
            out.append(f'<div class="entry">{_entry(entry, heads[entry_at])}')
            entry_at += 1
            for _ in entry.bullets:
                out.append(_row("line", lines[at], escape(lines[at]["text"])))
                at += 1
            out.append("</div>")
        out.append("</section>")
    return "".join(out)


def _failed(data: Mapping[str, Any]) -> str:
    """What the build failed on that is no line of the resume, said openly. "Failed on" and
    not "refused": a check that could not run is here too."""
    failed = "".join(f"<li>{escape(said)}</li>" for said in data["failed"])
    if not failed:
        return ""
    refused = any(
        view["state"] == "refused" for kind in ("lines", "heads", "parts") for view in data[kind]
    )
    opens = "The build also failed on this:" if refused else "The build failed on this:"
    return (
        f'<div class="failed" data-state="refused"><p>{_SHAPE}<span>{opens}</span></p>'
        f"<ul>{failed}</ul></div>"
    )


def _first(data: Mapping[str, Any]) -> str:
    """Where to look first: every line that is not simply backed, by name, as a link to it,
    the refused ones first."""
    marked = [
        (f"{kind[0]}{view['id']}", view)
        for kind in ("part", "head", "line")
        for view in data[f"{kind}s"]
        if view["state"] != "backed"
    ]
    marked.sort(key=lambda found: found[1]["state"] != "refused")
    if not marked:
        return ""
    links = "".join(
        f'<li><a href="#{target}" data-state="{escape(view["state"])}">{escape(view["where"])}'
        f"</a> ({escape(view['word'])})</li>"
        for target, view in marked
    )
    return f'<div class="first"><p>Look first at:</p> <ul>{links}</ul></div>'


def _embedded(data: Mapping[str, Any]) -> str:
    """`data` as JSON that is safe inside a script element, whatever text it holds."""
    text = json.dumps(data, ensure_ascii=False)
    for raw, safe in (("<", "\\u003c"), (">", "\\u003e"), ("&", "\\u0026")):
        text = text.replace(raw, safe)
    return text.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def render(doc: ResumeDoc, data: Mapping[str, Any], nonce: str, place: Place = SERVED) -> str:
    """The whole page. `nonce` is the one the response's content policy allows."""
    style = (_HERE / "page.css").read_text(encoding="utf-8")
    style = style.replace('url("/font/', f'url("{place.fonts}') + place.style
    script = (_HERE / "page.js").read_text(encoding="utf-8")
    key = "".join(
        f'<div data-state="{state}"><dt>{_SHAPE}{_WORDS[state]}</dt><dd>{said}</dd></div>'
        for state, said in KEY
    )
    notes = "".join(f"<li>{escape(n)}</li>" for n in data["notes"])
    more = (
        f"<details><summary>What was checked, and what was not</summary><p>{_CHECKED}</p>"
        f"<p>{escape(data['reading'])}</p>" + (f"<ul>{notes}</ul>" if notes else "") + "</details>"
    )
    stale = f'<p class="stale" role="alert">{escape(data["stale"])}</p>' if data["stale"] else ""
    reader = f'<p class="reader">{escape(data["reader"])}</p>' if data["reader"] else ""
    said = {
        "name": escape(plain(doc.identity.name)),
        "job": escape(data["job"]),
        "standing": escape(data["standing"]),
    }
    before = f'<script nonce="{nonce}">{place.script}</script>' if place.script else ""
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="referrer" content="no-referrer">'
        f"<title>{place.title.format(**said)}</title>{place.head}"
        f'<style nonce="{nonce}">{style}</style></head><body>'
        '<header class="top"><p class="brand">callback receipts</p>'
        f"<h1>Each line of this resume, beside the fact it rests on</h1>{stale}"
        f'<p class="lede">{place.lede.format(**said)}</p>{place.under}'
        f'<dl class="key">{key}</dl>{reader}{_failed(data)}'
        f'<div class="after">{_first(data)}{more}</div>'
        "<noscript><p>Choosing a line needs this page's own script, which your browser has "
        "turned off. It runs here and asks nothing of any other address.</p></noscript></header>"
        f'<main class="spread"><article class="sheet" aria-label="Resume">{_sheet(doc, data)}'
        '</article><section class="slip" id="slip" hidden></section>'
        '<section class="changes" id="changes" aria-labelledby="changes-title" hidden></section>'
        f'</main><footer class="foot"><p>{place.foot}</p></footer>'
        f'<script type="application/json" id="data">{_embedded(data)}</script>'
        f'{before}<script nonce="{nonce}">{script}</script></body></html>'
    )
