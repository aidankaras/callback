"""`callback import`: read the candidate's existing resume, and say what was found.

The command line and the MCP tool both call `import_resume`, so the screening
is one thing however it is reached, and a result that carries findings carries
them to both.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from core.copyout import remember_folder
from core.ingest.extract import ExtractResult, extract_document, gap_audit
from core.paths import ensure_home, resolve_inside, write_private

_SAFE_STEM = re.compile(r"[^a-z0-9-]+")


@dataclass(frozen=True)
class Imported:
    """What was read, where its text went, and what the screen found.

    `hidden` is text a reader of the page would not see; `unscreened` names the
    parts nobody could check. Either makes `result.text` something to show the
    candidate before relying on it. `advice` is never a verdict.
    """

    result: ExtractResult
    text_file: Path
    hidden: tuple[str, ...]
    unscreened: tuple[str, ...]
    advice: tuple[str, ...]


def import_resume(path: Path) -> Imported:
    """Extract and screen the PDF at `path`, keep its text in `inbox/`, and
    remember its folder as the place a finished resume goes."""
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
        hidden=tuple(f"{f.kind}: {f.detail}" for f in result.findings if f not in unscreened),
        unscreened=tuple(f"{f.kind}: {f.detail}" for f in unscreened),
        advice=tuple(gap_audit(result.text)),
    )
