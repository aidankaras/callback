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
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from core.apply import ApplyError, judged_resume
from core.meaning import Reading, reading_of, section
from core.paths import (
    callback_home,
    expanded,
    job_lock,
    new_beside,
    resolve_inside,
    write_private,
)
from core.places import entry_names
from core.profile.models import HEADER_KINDS, Fact, FactKind
from core.profile.store import load_facts
from core.resume.io import parse_doc
from core.resume.models import SUMMARY_TITLE, Bullet, ResumeDoc
from core.review import header_fields

STARTED_FROM = "resume-folder.txt"
READY = "READY TO READ"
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
    "summary_too_long": "Keep only what this job asks for.",
    "current_role_omitted": "You still have this job. Leave it off only if you mean to.",
    "page_count": "Cut the entry this job has least use for.",
    "widow_line": "Trim a word or two.",
    "orphan_tail_page": "Cut enough to lose the last page, or fill it.",
    "heading_only_page": "Cut enough to lose the last page.",
}
# How a finding names a bullet (`ResumeDoc.bullets`). A heading may hold a line break, so
# these patterns let `.` match one.
_WHERE = re.compile(r"entry (?P<entry>\d+) \((?P<heading>.+)\), bullet (?P<line>\d+)", re.DOTALL)
# The style gate's word that a line holds nothing a reader could check. It is advice
# about writing, repeated for every line it fits, so the report folds it into one.
_NOTHING_SPECIFIC = re.compile(
    r"(?P<where>.+): no number and none of its cited facts' entities; .+", re.DOTALL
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
    folder = expanded(to.parent if to.is_file() else to).resolve()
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


def _advice(gate: str, finding: str, names: Sequence[str] = ()) -> str:
    """`finding` as something to do, for someone who has never read a gate's name.

    `names` are the document's `entry_names`; without them a heading stands alone."""

    def named(found: re.Match[str]) -> str:
        at = int(found["entry"]) - 1
        return f"{names[at] if at < len(names) else found['heading']}, line {found['line']}"

    finding = " ".join(_WHERE.sub(named, finding).split())
    rule, _, detail = finding.partition(": ")
    if gate == "lints" and rule in _LAYOUT_ADVICE:
        return f"{detail}. {_LAYOUT_ADVICE[rule]}"
    return finding


def _is_vague(gate: str, finding: str) -> bool:
    return gate == "style" and _NOTHING_SPECIFIC.fullmatch(finding) is not None


def _could_say_more(
    doc: ResumeDoc, facts: Mapping[str, Fact], outcomes: Sequence[Mapping[str, Any]]
) -> list[str]:
    """One line naming every line under a job or project that says nothing specific, or none.

    A sentence of the summary says who the person is, and a line under a degree what
    they studied: neither owes a figure, so neither is named.
    """
    entries = [entry for _, entry in doc.entries()]
    names = entry_names(doc)
    numbers: dict[int, list[str]] = {}
    for o in outcomes:
        for finding in o["findings"]:
            vague = _NOTHING_SPECIFIC.fullmatch(finding) if o["gate"] == "style" else None
            bullet = _WHERE.fullmatch(vague["where"]) if vague else None
            if bullet is None:
                continue
            at = int(bullet["entry"]) - 1
            kinds = {facts[s].kind for s in entries[at].sources if s in facts} & HEADER_KINDS
            if kinds != {FactKind.EDUCATION}:
                numbers.setdefault(at, []).append(bullet["line"])
    if not numbers:
        return []
    named: list[str] = []
    for at, lines in numbers.items():
        said = f"{', '.join(lines[:-1])} and {lines[-1]}" if len(lines) > 1 else lines[0]
        named.append(f"{names[at]}, line{'s' if len(lines) > 1 else ''} {said}")
    return [
        f"Could say more: {'; '.join(named)}. Name a tool, a size or a result where you have "
        "one, and leave the rest."
    ]


def to_look_at(
    doc: ResumeDoc, facts: Mapping[str, Fact], outcomes: Sequence[Mapping[str, Any]]
) -> list[str]:
    """What the candidate is asked to look at in a resume that failed nothing. The gates'
    own findings stay in the build's report, whether or not they are repeated here."""
    names = entry_names(doc)
    advice = [
        _advice(o["gate"], f, names)
        for o in outcomes
        for f in o["findings"]
        if not _is_vague(o["gate"], f)
    ]
    return advice + _could_say_more(doc, facts, outcomes)


def standing(
    doc: ResumeDoc, facts: Mapping[str, Fact], outcomes: Sequence[Mapping[str, Any]]
) -> str:
    """Where the resume stands, in the words the build, the report and the skill share."""
    verdicts = {o["verdict"] for o in outcomes}
    if not verdicts or not verdicts <= {"pass", "warn"}:
        return "NOT READY"
    if to_look_at(doc, facts, outcomes):
        return f"{READY}, with a few things to look at"
    # A gate may have warned about a line that needs nothing from anyone. The build shows
    # that warning, so this does not say that nothing was flagged.
    return f"{READY}. Nothing {'needs a change' if 'warn' in verdicts else 'was flagged'}"


def _beside(claims: list[Bullet], facts: dict[str, Fact]) -> list[str]:
    """Each line the resume prints, with the facts it cites under it."""
    lines: list[str] = []
    for claim in claims:
        lines.append(f"  - {claim.text}")
        lines += [
            f"      fact: {facts[s].text}" if s in facts else f"      no such fact: {s}"
            for s in claim.sources
        ]
    return lines


def report_text(
    doc: ResumeDoc,
    facts: dict[str, Fact],
    outcomes: list[dict[str, Any]],
    job_id: str,
    reading: Reading | None = None,
) -> str:
    """The short report on a resume that failed nothing: what to look at first, the lines
    Claude would read again, then each heading and line beside its fact.

    `reading` stands apart from what the program checked and changes no verdict; when it names
    lines, the opening says so."""
    fixes = to_look_at(doc, facts, outcomes)
    notes = [n for o in outcomes for n in o["notes"]]
    lines = [f"{doc.identity.name}: resume for {job_id}", ""]
    opens = f"{standing(doc, facts, outcomes)}."
    if reading and reading.entries:
        # In the first sentence: "Nothing was flagged" before it tells a person to stop there.
        n = len({e.where for e in reading.entries})
        also = "a few things to look at and " if fixes else ""
        opens = f"{READY}, with {also}{n} line{'s' if n > 1 else ''} to read again, below."
    if fixes:
        stops = "None of these" if reading and reading.entries else "None of them"
        lines += [f"{opens} {stops} stops you using it:", *(f"  - {f}" for f in fixes)]
    else:
        lines += [opens]
    lines += [
        "",
        "What was checked: numbers, dates, tools and names against the facts you confirmed,",
        "and whether the PDF reads back as text. What was not: whether a line means the same",
        "as its fact. That part is yours, and it takes a minute.",
        "",
        *section(reading),
        "",
        "EACH LINE, BESIDE ITS FACT",
    ]
    if doc.summary:
        lines += ["", SUMMARY_TITLE, *_beside(doc.summary, facts)]
    for _, entry in doc.entries():
        dates = " - ".join(d for d in (entry.start, entry.end) if d)
        header = (entry.heading, entry.subheading, entry.location, dates)
        lines += ["", ", ".join(part for part in header if part)]
        lines += [
            f"      fact: {header_fields(facts[s]) or facts[s].text}"
            for s in entry.sources
            if s in facts
        ]
        lines += _beside(entry.bullets, facts)
    if notes:
        lines += ["", "GOOD TO KNOW", *(f"  - {n}" for n in notes)]
    return "\n".join(lines) + "\n"


def _create(path: Path, data: bytes) -> None:
    """Write `data` to a new file at `path`; `FileExistsError` if the name is taken.

    A link is a taken name even when what it points at is gone. There is no
    look before the write that something could slip in behind: POSIX refuses to
    create through a link, and Windows, which would follow one, refuses to
    rename onto one, so there the file is written under a name nobody can
    have guessed and then renamed.
    """
    if os.name != "nt":
        with path.open("xb") as handle:
            try:
                handle.write(data)
            except BaseException:
                path.unlink(missing_ok=True)
                raise
        return
    fd, name = new_beside(path)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.rename(name, path)  # noqa: PTH104 -- `Path.rename` replaces on POSIX; this refuses here
    except BaseException:
        name.unlink()
        raise


def _write_new(folder: Path, stem: str, files: dict[str, bytes]) -> list[Path]:
    """Write `files` (suffix to bytes) under one free name in `folder`.

    A name already taken, by a file or by a link, is the file system's to
    refuse (`_create`). The files share a number, so a report always stands
    beside its own PDF.
    """
    for n in range(1, _MAX_COPIES + 1):
        name = stem if n == 1 else f"{stem} {n}"
        written: list[Path] = []
        try:
            for suffix, data in files.items():
                path = folder / f"{name}{suffix}"
                _create(path, data)
                written.append(path)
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
    document or facts have changed since it was judged, is not copied. A build of
    the job that is running is waited for, except in a data home this process may
    only read.
    """
    if not _JOB_ID.fullmatch(job_id):
        raise CopyError(f"no job is called {job_id!r}")
    with job_lock(job_id, optional=True):
        return _copy_out(job_id, to)


def _copy_out(job_id: str, to: Path | None) -> CopiedOut:
    draft = resolve_inside(f"outputs/{job_id}/draft")
    outcomes, pdf_sha256, doc_sha256 = _record(draft / "report.json")
    to_fix = [
        _advice(o["gate"], f)
        for o in outcomes
        if o["verdict"] == "fail"
        for f in o["findings"]
        if not _is_vague(o["gate"], f)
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
    facts = load_facts()
    text = report_text(doc, facts, outcomes, job_id, reading_of(draft, doc, facts))
    name = _NOT_IN_A_NAME.sub(" ", doc.identity.name)
    stem = " ".join(f"{name} resume {job_id}".split())
    pdf, report = _write_new(folder, stem, {".pdf": pdf_bytes, " report.txt": text.encode("utf-8")})
    return CopiedOut(pdf=pdf, report=report, text=text)
