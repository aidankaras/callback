"""Handing the finished resume to the candidate, in the folder they started from.

A build writes under the data home, which is private and hidden, and that is
the right place for drafts. It is the wrong place to look for a finished
resume. `copy_out` puts the PDF, and a short report on it, beside the resume
that was imported.

This is the one place callback writes outside the data home, and it holds to
three rules. It writes only the exact bytes the gates judged, against the facts
as they stand now. It never replaces a file: a name that is taken gets a number.
And it never writes *into* the data home, where a sealed document lives.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from core.apply import ApplyError, judged_resume
from core.paths import callback_home, resolve_inside, write_private
from core.profile.models import Fact
from core.profile.store import load_facts
from core.resume.io import parse_doc
from core.resume.models import ResumeDoc
from core.review import header_fields

STARTED_FROM = "resume-folder.txt"
_JOB_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
# Refused in a file name by Windows, or by every system.
_NOT_IN_A_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_MAX_COPIES = 200

# A finding opens with the rule that made it; what the candidate can do about
# it is said here, in words that need no knowledge of the rule.
_LAYOUT_ADVICE = {
    "bullet_too_long": "Shorten it to two lines.",
    "too_many_bullets": "Drop the weakest.",
    "too_few_bullets": "Add a second line, or let the heading stand alone.",
    "current_role_omitted": "You still have this job. Leave it off only if you mean to.",
    "page_count": "Cut the entry this job has least use for.",
    "widow_line": "Trim a word or two.",
    "orphan_tail_page": "Cut enough to lose the last page, or fill it.",
    "heading_only_page": "Cut enough to lose the last page.",
}
# How a finding names a bullet (`ResumeDoc.bullets`).
_WHERE = re.compile(r"entry \d+ \((?P<heading>.+)\), bullet (?P<line>\d+)")
_NOTHING_SPECIFIC = re.compile(
    r"(?P<where>.+): no number and none of its cited facts' entities; .+"
)


class CopyError(ValueError):
    """The resume could not be handed over; no file was written."""


@dataclass(frozen=True)
class CopiedOut:
    """The files written, and the report's text as it stands in one of them."""

    pdf: Path
    report: Path
    text: str


def remember_folder(resume: Path) -> None:
    """Record the folder `resume` was imported from, for `copy_out` to use.

    One imported from inside the data home has no folder of the candidate's,
    and the last one's is forgotten: it belongs to another resume.
    """
    folder, record = resume.resolve().parent, resolve_inside(STARTED_FROM)
    if _in_home(folder):
        record.unlink(missing_ok=True)
    else:
        write_private(record, f"{folder}\n")


def _in_home(folder: Path) -> bool:
    # By identity, not spelling: a macOS volume opens `~/.CALLBACK` as `~/.callback`.
    home = callback_home()
    return home.exists() and any(p.samefile(home) for p in (folder, *folder.parents))


def _destination(to: Path | None) -> Path:
    if to is None:
        record = resolve_inside(STARTED_FROM)
        if not record.is_file():
            raise CopyError("no resume was imported, so say where to put it: --to <folder>")
        to = Path(record.read_text(encoding="utf-8").rstrip("\n"))
    # A person points at their resume as readily as at the folder it is in.
    folder = (to.parent if to.is_file() else to).expanduser().resolve()
    if not folder.is_dir():
        raise CopyError(f"{folder} is not a folder; say where to put it: --to <folder>")
    if _in_home(folder):
        raise CopyError(f"{folder} is inside callback's own data; choose a folder of yours")
    return folder


def _record(report: Path) -> tuple[list[dict[str, Any]], str, str]:
    """Each gate's outcome, and the hashes of the PDF and document they judged."""
    if not report.is_file():
        raise CopyError("no resume has been built for this job yet: run `callback build` first")
    try:
        record = cast("dict[str, Any]", json.loads(report.read_text(encoding="utf-8")))
        outcomes = [
            {"gate": o["gate"], "verdict": o["verdict"], "findings": o["findings"]}
            | {"notes": o.get("notes", [])}
            for o in record["outcomes"]
        ]
        return outcomes, str(record["pdf_sha256"]), str(record["doc_sha256"])
    except (ValueError, KeyError, TypeError) as exc:
        raise CopyError("the build's report cannot be read: run `callback build` again") from exc


def _advice(gate: str, finding: str) -> str:
    """`finding` as something to do, for someone who has never read a gate's name."""
    finding = _WHERE.sub(r"\g<heading>, line \g<line>", finding)
    rule, _, detail = finding.partition(": ")
    if gate == "lints" and rule in _LAYOUT_ADVICE:
        return f"{detail}. {_LAYOUT_ADVICE[rule]}"
    vague = _NOTHING_SPECIFIC.fullmatch(finding)
    if gate == "style" and vague:
        return (
            f"{vague['where']} could say more: name a tool, a size or a result if you have one. "
            "If you don't, leave it as it is."
        )
    return finding


def report_text(
    doc: ResumeDoc, facts: dict[str, Fact], outcomes: list[dict[str, Any]], job_id: str
) -> str:
    """The short report on a resume that failed nothing: what to look at first,
    then each heading and line beside its fact."""
    fixes = [_advice(o["gate"], f) for o in outcomes for f in o["findings"]]
    notes = [n for o in outcomes for n in o["notes"]]
    lines = [f"{doc.identity.name}: resume for {job_id}", ""]
    if fixes:
        lines += [
            "READY TO READ, with a few things to look at. None of them stops you using it:",
            *(f"  - {f}" for f in fixes),
        ]
    else:
        lines += ["READY TO READ. Nothing was flagged."]
    lines += [
        "",
        "What was checked: numbers, dates, tools and names against the facts you confirmed,",
        "and whether the PDF reads back as text. What was not: whether a line means the same",
        "as its fact. That part is yours, and it takes a minute:",
        "",
        "EACH LINE, BESIDE ITS FACT",
    ]
    for _, entry in doc.entries():
        dates = " - ".join(d for d in (entry.start, entry.end) if d)
        header = (entry.heading, entry.subheading, entry.location, dates)
        lines += ["", ", ".join(part for part in header if part)]
        lines += [
            f"      fact: {header_fields(facts[s]) or facts[s].text}"
            for s in entry.sources
            if s in facts
        ]
        for bullet in entry.bullets:
            lines.append(f"  - {bullet.text}")
            lines += [
                f"      fact: {facts[s].text}" if s in facts else f"      no such fact: {s}"
                for s in bullet.sources
            ]
    if notes:
        lines += ["", "GOOD TO KNOW", *(f"  - {n}" for n in notes)]
    return "\n".join(lines) + "\n"


def _write_new(folder: Path, stem: str, files: dict[str, bytes]) -> list[Path]:
    """Write `files` (suffix to bytes) under one free name in `folder`.

    Every file is opened for creation only, so one that appears between the
    look and the write is refused by the file system, not replaced. A link is
    never written through, whether or not it leads anywhere. The files share a
    number, so a report always stands beside its own PDF.
    """
    for n in range(1, _MAX_COPIES + 1):
        name = stem if n == 1 else f"{stem} {n}"
        written: list[Path] = []
        try:
            for suffix, data in files.items():
                path = folder / f"{name}{suffix}"
                # A link is a taken name even when what it points at is gone.
                # Windows would follow it on "xb" and create that file, in
                # whatever folder the link names.
                if os.path.lexists(path):
                    raise FileExistsError(path)
                with path.open("xb") as handle:
                    written.append(path)
                    handle.write(data)
        except FileExistsError:
            # Only what this attempt created is taken back.
            for path in written:
                path.unlink()
            continue
        except OSError:
            for path in written:
                path.unlink(missing_ok=True)
            raise
        return written
    raise CopyError(f"{folder} already holds {_MAX_COPIES} copies named {stem!r}")


def copy_out(job_id: str, to: Path | None = None) -> CopiedOut:
    """Copy the job's built resume, with a short report, to the candidate's folder.

    `to` is a folder, or a file whose folder is meant; by default, the folder
    the resume was imported from. A draft that failed a gate, or whose PDF,
    document or facts have changed since it was judged, is not copied.
    """
    if not _JOB_ID.fullmatch(job_id):
        raise CopyError(f"no job is called {job_id!r}")
    draft = resolve_inside(f"outputs/{job_id}/draft")
    outcomes, pdf_sha256, doc_sha256 = _record(draft / "report.json")
    to_fix = [
        _advice(o["gate"], f) for o in outcomes if o["verdict"] == "fail" for f in o["findings"]
    ]
    if to_fix:
        listed = "\n".join(f"  - {f}" for f in to_fix)
        raise CopyError(f"NOT READY, so nothing was copied. Fix these first:\n{listed}")
    try:
        resume = judged_resume(draft, accept_warnings=True)
    except ApplyError as exc:
        raise CopyError(str(exc)) from exc
    folder = _destination(to)
    # Read once and hashed as read, so a build finishing now cannot slip in
    # bytes the report above is not about.
    document = draft / "resume.yaml"
    pdf_bytes, doc_bytes = resume.read_bytes(), document.read_bytes()
    read = (hashlib.sha256(pdf_bytes).hexdigest(), hashlib.sha256(doc_bytes).hexdigest())
    if read != (pdf_sha256, doc_sha256):
        raise CopyError("the draft was built again just now: run `callback copy` again")
    doc = parse_doc(doc_bytes, origin=document)
    text = report_text(doc, load_facts(), outcomes, job_id)
    name = _NOT_IN_A_NAME.sub(" ", doc.identity.name)
    stem = " ".join(f"{name} resume {job_id}".split())
    pdf, report = _write_new(folder, stem, {".pdf": pdf_bytes, " report.txt": text.encode("utf-8")})
    return CopiedOut(pdf=pdf, report=report, text=text)
