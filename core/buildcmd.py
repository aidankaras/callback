"""`callback build`: render a resume document and run every gate on the result.

The output goes to `outputs/<job>/draft/` and nowhere else. A clean build is
still a draft: promoting a document to a final, sealed copy is a separate step
this command never takes.

A document that failed no gate is also kept as `outputs/<job>/passed.yaml`, until a later one
fails none, and `put_back` returns to it when an edit went wrong. A build that replaces a
`resume.yaml` with something else keeps the replaced one beside it (`_keep_replaced`).

The report records the SHA-256 of the exact document file and PDF it judged,
so a report can always be tied to the bytes it describes -- a PDF edited or
re-rendered after the build no longer matches its report.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from core.briefs import BriefError, load_checked_brief
from core.copyout import standing
from core.draft import PASSED, REPLACED, RESUME_ARTIFACTS
from core.factscmd import none_usable
from core.gates import GateOutcome, GateReport, headline, run_gates
from core.paths import private_dir, resolve_inside, staging_dir, write_private, write_private_bytes
from core.profile.store import load_facts_judged
from core.render.typst import RenderError, render, stamp_draft
from core.resume.io import parse_doc
from core.triage import ProfileError, load_profile

_JOB_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
EXIT_CODES = {"pass": 0, "warn": 1, "fail": 2}

_MAX_ACTIONS = 3


class BuildError(ValueError):
    """A build that could not start: a bad job id, an unreadable document, or no confirmed fact."""


@dataclass(frozen=True)
class BuildResult:
    report: GateReport
    out_dir: Path
    # The verdict in the words the copied report opens with.
    standing: str
    # The file that holds the draft's document this build replaced, if it replaced one.
    replaced: Path | None = None

    @property
    def exit_code(self) -> int:
        return EXIT_CODES[self.report.verdict]


def _actions(outcomes: tuple[GateOutcome, ...]) -> list[str]:
    """The first findings to act on: failures before warnings, in gate order."""
    ranked = [o for o in outcomes if o.verdict == "fail"] + [
        o for o in outcomes if o.verdict == "warn"
    ]
    return [f"{o.gate}: {f}" for o in ranked for f in o.findings][:_MAX_ACTIONS]


def render_report(report: GateReport) -> str:
    """Markdown: the verdict, at most three things to fix, every gate in full, then
    each bullet grounding let through beside the facts it cites."""
    lines = [f"# {headline(report.verdict)}", ""]
    actions = _actions(report.outcomes)
    if actions:
        lines += ["## Fix first", "", *(f"- {a}" for a in actions), ""]
    lines += ["## Gates", ""]
    for o in report.outcomes:
        lines.append(f"### {o.gate}: {o.shown}")
        lines += [f"- {f}" for f in o.findings] or ["- no findings"]
        lines += [f"- note: {n}" for n in o.notes]
        lines.append("")
    unread = [u for o in report.outcomes for u in o.unread]
    if unread:
        lines += [
            "## Read these yourself",
            "",
            "No gate compares what a bullet means with what its facts mean. "
            "Does each bullet claim only what is under it?",
            "",
        ]
        for u in unread:
            lines.append(f"- {u.label}: {u.bullet}")
            lines += [f"  - fact: {text}" for text in u.facts]
        lines.append("")
    return "\n".join(lines)


def _check_job_id(job_id: str) -> None:
    if not _JOB_ID.fullmatch(job_id):
        raise BuildError(
            f"job id {job_id!r} must be 1-64 lowercase letters, digits or hyphens, "
            "starting with a letter or digit"
        )


def _keep(folder: Path, data: bytes) -> Path:
    """The file in `folder` that holds the replaced version `data`, written if there is none."""
    n = 1
    while True:
        path = folder / (f"{REPLACED}.yaml" if n == 1 else f"{REPLACED}-{n}.yaml")
        if path.is_file() and path.read_bytes() == data:
            return path
        if not path.exists() and not path.is_symlink():
            write_private_bytes(path, data)
            return path
        n += 1


def _last_build(report: Path) -> tuple[object, object]:
    """The file the draft was last built from, and the hash of what it held then."""
    try:
        saved = json.loads(report.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, None
    record = cast("dict[str, object]", saved) if isinstance(saved, dict) else {}
    return record.get("doc"), record.get("doc_sha256")


def _keep_replaced(
    document: Path, new: bytes, source: str, last: tuple[object, object]
) -> Path | None:
    """Keep what `document` holds before `new` replaces it, and return the copy.

    No copy when nothing would change, or when it is only the last build's copy of `source`, a
    file elsewhere: that one is the person's own to change."""
    if document.is_symlink() or not document.is_file():
        return None
    old = document.read_bytes()
    if old == new:
        return None
    if source != str(document.resolve()) and last == (source, hashlib.sha256(old).hexdigest()):
        return None
    return _keep(document.parent.parent, old)


def put_back(job_id: str) -> BuildResult:
    """Build the last version that failed no gate again, which makes it the job's `resume.yaml`.

    Its verdict may differ if the facts have changed since. A build that can't run leaves
    `resume.yaml` as it is."""
    _check_job_id(job_id)
    kept = resolve_inside(f"outputs/{job_id}/{PASSED}")
    if not kept.is_file():
        raise BuildError(f"no version of {job_id!r} has passed yet, so there is none to put back")
    return build(kept, job_id)


def build(doc_path: Path, job_id: str) -> BuildResult:
    """Render `doc_path`, run every gate, and write the PDF and reports to the job's draft."""
    _check_job_id(job_id)
    doc_bytes = doc_path.read_bytes()
    doc = parse_doc(doc_bytes, origin=doc_path)
    facts, judged = load_facts_judged()
    if missing := none_usable(facts):
        raise BuildError(missing)
    # The page limit is the candidate's, not the document's: a draft cannot
    # grant itself a second page.
    try:
        max_pages = load_profile().resume_pages
    except ProfileError as exc:
        raise BuildError(str(exc)) from exc

    out_dir = private_dir(f"outputs/{job_id}/draft")
    # A previous build's report must never sit beside a PDF it did not judge,
    # so the draft is cleared before any brief is loaded and the document
    # rendered: a build refused from here on leaves no draft behind. One
    # refused above (a bad job id, an unreadable document, facts or profile)
    # leaves the previous draft as it was. Unlinking removes a planted symlink
    # itself, never its target.
    last = _last_build(out_dir / "report.json")
    for name in RESUME_ARTIFACTS:
        (out_dir / name).unlink(missing_ok=True)

    try:
        brief = load_checked_brief(doc.brief, now=datetime.now(tz=UTC)) if doc.brief else None
    except BriefError as exc:
        raise BuildError(str(exc)) from exc

    # Render and gate inside a fresh, unpredictably named directory, then
    # publish the exact bytes that were gated.
    staging = staging_dir(out_dir)
    try:
        staged = staging / "resume.pdf"
        try:
            render(doc, staged)
        except RenderError as exc:
            raise BuildError(f"could not render {doc_path.name}: {exc}") from exc
        report = run_gates(doc, facts, staged, max_pages=max_pages, brief=brief)
        # A failed draft is still delivered, stamped so it cannot pass for a
        # finished one. The stamp goes on after the gates have judged the
        # unstamped bytes.
        pdf_bytes = stamp_draft(staged) if report.verdict == "fail" else staged.read_bytes()
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    write_private_bytes(out_dir / "resume.pdf", pdf_bytes)
    # The draft holds the document the gates judged, whatever path it was built
    # from: `apply` and `interview` read it from here and check it against the
    # hash below, so a draft built from a file elsewhere is still complete.
    document, source = out_dir / "resume.yaml", str(doc_path.resolve())

    outcomes = [
        {
            "gate": o.gate,
            "verdict": o.verdict,
            "findings": list(o.findings),
            "notes": list(o.notes),
        }
        for o in report.outcomes
    ]
    record = {
        "verdict": report.verdict,
        "doc": source,
        "doc_sha256": hashlib.sha256(doc_bytes).hexdigest(),
        "pdf_sha256": hashlib.sha256(pdf_bytes).hexdigest(),
        # The facts the gates judged against, so a later seal can refuse if
        # they have changed since.
        "facts_sha256": judged,
        "outcomes": outcomes,
        # Per-fact grounding failures, which `core.recurring` reads across jobs.
        "fact_findings": [
            {"kind": f.kind, "facts": list(f.facts), "detail": f.detail}
            for o in report.outcomes
            for f in o.fact_findings
        ],
    }
    # What stands there is read at the last moment, so an edit saved meanwhile is kept too.
    replaced = _keep_replaced(document, doc_bytes, source, last)
    try:
        write_private_bytes(document, doc_bytes)
        if report.verdict != "fail":
            write_private_bytes(out_dir.parent / PASSED, doc_bytes)
        write_private(out_dir / "report.json", json.dumps(record, indent=2) + "\n")
        write_private(out_dir / "report.md", render_report(report))
    except OSError as exc:
        if replaced:
            raise BuildError(f"{exc}; the version being replaced is kept in {replaced}") from exc
        raise
    return BuildResult(report, out_dir, standing(doc, facts, outcomes), replaced)
