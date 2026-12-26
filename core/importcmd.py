"""`callback import`: read the candidate's existing resume, and say what was found.

The command line and the MCP tool both call `import_resume`, so the screening
is one thing however it is reached, and a result that carries findings carries
them to both.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from core.checks.hidden import HiddenFinding, HiddenKind
from core.copyout import remember_folder
from core.ingest.extract import ExtractResult, extract_document, gap_audit
from core.paths import ensure_home, expanded, resolve_inside, write_private

_SAFE_STEM = re.compile(r"[^a-z0-9-]+")


@dataclass(frozen=True)
class Imported:
    """What was read, where its text went, and what the screen found.

    `hidden` says where there is text a reader of the page would not see;
    `unscreened` names the parts nobody could check. Neither quotes the file,
    and when either holds anything `advice` is empty: hidden text is a way to
    talk to whoever reads the extraction, so none of it may ride along in the
    report about it. `result.text` still holds it and is for the text file
    only. `advice` is never a verdict.
    """

    result: ExtractResult
    text_file: Path
    hidden: tuple[str, ...]
    unscreened: tuple[str, ...]
    advice: tuple[str, ...]


# What each finding means, in words that hold nothing taken from the file. A
# finding's own `detail` quotes the glyph, the colour or the metadata key.
_MEANS = {
    HiddenKind.INVISIBLE_TEXT: "text in a colour that does not show against the page",
    HiddenKind.TINY_TEXT: "text too small to read",
    HiddenKind.OFFPAGE_TEXT: "text placed outside the page",
    HiddenKind.METADATA_LEAK: "extra entries in the file's own description of itself",
    HiddenKind.UNICODE_CHANNEL: "characters that show as nothing",
    HiddenKind.BIDI_OVERRIDE: "a character that makes the text read in another order than it shows",
    HiddenKind.UNPAINTED_TEXT: "text that is never painted, as a scanner's text layer is",
    HiddenKind.BACKGROUND_UNKNOWN: "the page's background could not be worked out",
    HiddenKind.FILL_UNKNOWN: "text in a pattern or gradient whose colour could not be worked out",
    HiddenKind.NO_TEXT_LAYER: "a page with no text, only a picture",
    HiddenKind.NO_PAGES: "the file has no pages",
    HiddenKind.FORM_TOO_DEEP: "drawings nested too deep to follow",
}
_PAGE = re.compile(r"page (\d+):")


def _unquoted(finding: HiddenFinding) -> str:
    kind = HiddenKind(finding.kind)
    page = _PAGE.match(finding.detail)
    # The screen counts pages from 0, a reader from 1.
    where = f"page {int(page[1]) + 1}: " if page else ""
    return f"{kind}: {where}{_MEANS[kind]}"


def import_resume(path: Path) -> Imported:
    """Extract and screen the PDF at `path`, keep its text in `inbox/`, and
    remember its folder as the place a finished resume goes."""
    path = expanded(path)
    result = extract_document(path)
    ensure_home()
    stem = _SAFE_STEM.sub("-", path.stem.casefold()).strip("-") or "resume"
    out = resolve_inside(f"inbox/{stem}.txt")
    write_private(out, result.text)
    remember_folder(path)
    unscreened = result.unscreened
    return Imported(
        result=result,
        text_file=out,
        hidden=tuple(_unquoted(f) for f in result.findings if f not in unscreened),
        unscreened=tuple(_unquoted(f) for f in unscreened),
        advice=() if result.findings else tuple(gap_audit(result.text)),
    )
