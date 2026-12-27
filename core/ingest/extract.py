"""Reading a document this project did not produce.

An imported resume may come from any tool, and a PDF can carry text that a
reader never sees. `extract_document` runs every file through
`core.checks.hidden` and reports what it finds; that module's docstring lists the
hidden channels it checks and those it doesn't. The text is returned in full,
hidden content included. A finding names the channel and the page, not which part
of `text` is affected, so a caller must take a non-empty `suspicious` list as a
reason not to trust `text` at all.

The file is parsed in a child process, so that one built to make the parser hang
or crash doesn't take the caller with it. The child is killed at a timeout. It has
no memory limit, so a file that exhausts memory is bounded only by the timeout and
the machine.

Only `.pdf` is supported. A `.docx` is a ZIP archive with XML inside, a second kind
of untrusted input with attacks of its own (entity expansion, decompression
bombs). It is refused like any other unknown extension.

`path` is where the person's own file lies, usually outside the data home, so it
doesn't go through `core.paths.resolve_inside`. This module only reads it.
"""

from __future__ import annotations

import json
import re
import signal
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from core.checks.hidden import CANNOT_JUDGE, HiddenFinding, HiddenKind
from core.errors import os_problem

REPO_ROOT = Path(__file__).resolve().parents[2]

MAGIC: dict[str, bytes] = {".pdf": b"%PDF"}

# A weak signal, for advice only: see `gap_audit`.
_ACTION = re.compile(r"\b\d|\b(?:reduced|cut|raised|grew|shipped|launched|saved|improved)\b", re.I)

# A bullet marker at the start of a line, followed by whitespace: a bullet, an
# asterisk, a hyphen, an en dash (U+2013) or an em dash (U+2014). Code points,
# because the dashes look alike in a diff.
_BULLET_PREFIX = re.compile(r"^[\u2022*\-\u2013\u2014]\s+")

MAX_GAPS = 20

# Run in the child process, as `python -c` with the path as an argument and never
# through a shell, so nothing in the path is read as a command.
_WORKER = """
import json
import sys
from pathlib import Path

import pdfplumber

from core.checks.hidden import check_hidden

path = Path(sys.argv[1])
try:
    with pdfplumber.open(str(path)) as pdf:
        text = "\\n".join(page.extract_text() or "" for page in pdf.pages)
        pages = len(pdf.pages)
except Exception as exc:
    if "Password" not in type(exc.__context__).__name__ + type(exc).__name__:
        raise
    print(json.dumps({"locked": True}))
    sys.exit(0)
_, findings = check_hidden(path)
found = [{"kind": str(f.kind), "detail": f.detail} for f in findings]
print(json.dumps({"text": text, "pages": pages, "findings": found}))
"""


def _worker_failure(completed: subprocess.CompletedProcess[str]) -> str:
    """Why the worker failed, in one line: how it exited, then the name of the
    exception it died of, from the last line of its stderr. The exception's
    message stays behind: a parser's can quote the file, and what a file hides
    must not reach a session through the error about it."""
    code = completed.returncode
    if code < 0:
        try:
            how = f"killed by {signal.Signals(-code).name}"
        except ValueError:
            how = f"killed by signal {-code}"
    else:
        how = f"exited with status {code}"
    lines = completed.stderr.strip().splitlines()
    name = re.match(r"[A-Za-z_][\w.]*(?=:|$)", lines[-1]) if lines else None
    return f"{how}: {name[0]}" if name else how


_SAVE_AS_PDF = (
    "open the resume in the program it was written in and save it as a PDF "
    "(Word: File, Save As, PDF; Google Docs: File, Download, PDF), then import that"
)
_SAVE_AGAIN = (
    "open it in a PDF viewer and print it to a new PDF, or export it again from the program it was "
    "written in, then import the new file"
)


class ExtractionError(ValueError):
    """Raised for every way `extract_document` refuses or fails to read a file,
    a timeout included, so that a caller can catch one type."""


@dataclass(frozen=True)
class ExtractResult:
    """What came out of an imported document.

    `findings` is what `core.checks.hidden.check_hidden` reported. An empty list
    does not prove the document free of hidden content: that check doesn't see
    zero opacity, clipping, a horizontal-only squash or an opaque box in the
    colour of the text on it, and its CMYK conversion is biased. A finding can also
    mean that a page could not be judged, such as `background_unknown` for a
    gradient or patterned page fill; `unscreened` holds those.
    """

    text: str
    findings: list[HiddenFinding]
    pages: int

    @property
    def suspicious(self) -> list[str]:
        """Every finding as `"kind: detail"` text."""
        return [f"{f.kind}: {f.detail}" for f in self.findings]

    @property
    def unscreened(self) -> list[HiddenFinding]:
        """The findings that mean part of the document could not be screened
        at all, as distinct from screened and found suspicious."""
        return [f for f in self.findings if f.kind in CANNOT_JUDGE]


def extract_document(path: Path, *, timeout_s: float = 20.0) -> ExtractResult:
    """The text of `path`, with what the hidden-content check found in the file.

    Raises `ExtractionError` (a `ValueError`) if `path`'s extension is not
    supported, if its first bytes do not match that extension, if the file is
    locked with a password or holds no text at all, or if the worker process
    times out or fails. Never falls back to parsing in this process.
    """
    suffix = path.suffix.lower()
    if suffix not in MAGIC:
        raise ExtractionError(
            f"unsupported file type {suffix!r}; only .pdf is supported: {_SAVE_AS_PDF}"
        )

    # Four bytes, not the whole file: it is unchecked so far and may be huge.
    try:
        with path.open("rb") as handle:
            header = handle.read(len(MAGIC[suffix]))
    except OSError as exc:
        why = f"{path} is a folder: give the path of the PDF in it" if path.is_dir() else None
        raise ExtractionError(f"could not read {path.name}: {why or os_problem(exc)}") from exc
    if not header.startswith(MAGIC[suffix]):
        raise ExtractionError(
            f"the contents of {path.name} do not match the {suffix} extension, so it is not a PDF: "
            f"{_SAVE_AS_PDF}"
        )

    try:
        # `cwd` is set so that the child can import `core` however the package is
        # installed. The file is therefore named in full: a relative path means
        # the caller's directory, not this one.
        completed = subprocess.run(
            [sys.executable, "-c", _WORKER, str(path.absolute())],
            capture_output=True,
            text=True,
            timeout=timeout_s,
            cwd=REPO_ROOT,
            check=False,
        )
    except subprocess.TimeoutExpired as err:
        raise ExtractionError(
            f"reading {path.name} timed out after {timeout_s}s: {_SAVE_AGAIN}"
        ) from err

    if completed.returncode != 0:
        raise ExtractionError(
            f"could not read {path.name} ({_worker_failure(completed)}). It may be damaged: "
            f"{_SAVE_AGAIN}"
        )

    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as err:
        raise ExtractionError(f"could not read {path.name}: malformed worker output") from err

    if payload == {"locked": True}:
        raise ExtractionError(
            f"{path.name} is locked with a password, so its text cannot be read. Open it with the "
            "password, print it to a new PDF, then import that one"
        )
    try:
        findings = [
            HiddenFinding(HiddenKind(f["kind"]), str(f["detail"])) for f in payload["findings"]
        ]
        # Every field is read inside the `try`, so that a malformed payload
        # raises `ExtractionError` too.
        result = ExtractResult(
            text=str(payload["text"]), findings=findings, pages=int(payload["pages"])
        )
    except (KeyError, TypeError, ValueError) as err:
        # An unknown kind of finding is refused, not dropped.
        raise ExtractionError(
            f"could not read {path.name}: unexpected worker output {err}"
        ) from err
    if not result.text.strip():
        raise ExtractionError(
            f"{path.name} holds no text, only a picture of it, as a scan does. If you have the "
            f"file it was made from, {_SAVE_AS_PDF}. If not, paste the resume's text into the chat"
        )
    return result


def gap_audit(text: str) -> list[str]:
    """Flag bullet lines that read like a duty rather than an outcome.

    This is advice, and nothing may gate on it. A bullet passes if it holds a
    digit or one of a few outcome verbs, which is no evidence that the candidate
    did the thing.

    A line without a bullet marker (`_BULLET_PREFIX`) is skipped: the extracted
    text also holds headings, dates, contact details and the person's name.

    At most `MAX_GAPS` lines are returned, then one line that says how many more
    there were.
    """
    flagged: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        marker = _BULLET_PREFIX.match(stripped)
        if marker is None:
            continue
        body = stripped[marker.end() :].strip()
        if body and not _ACTION.search(body):
            flagged.append(f"no outcome or figure: {body[:70]!r}")

    if len(flagged) <= MAX_GAPS:
        return flagged
    shown = flagged[:MAX_GAPS]
    shown.append(f"...{len(flagged) - MAX_GAPS} more bullet(s) flagged, not shown")
    return shown
