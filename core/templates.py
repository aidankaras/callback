"""Keeping a tailored document to start the next similar one from.

Applying at any volume means writing the same resume repeatedly with small
differences, and starting each one from nothing invites a different mistake
every time. A template is simply a document that already passed its gates,
saved under a name, and copied into a new job's draft to be edited down.

It is a starting point and nothing more: the copy is a draft like any other,
every gate runs against it again, and its bullets still cite fact ids that
must still exist and still be confirmed. A template cannot smuggle anything
past a check, because nothing about being a template is trusted --
`callback build` does not know the draft came from one.

Only a document whose own build passed (or whose warnings the candidate
accepted) can be saved, so a template is never a shape that failed.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from core.draft import GATE_RECORDS, ORIGIN, PASSED, keep_version, remove
from core.paths import job_lock, private_dir, resolve_inside, write_private

TEMPLATE_DIR = "templates"
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")


class TemplateError(RuntimeError):
    """A template that cannot be saved or used; nothing was written."""


@dataclass(frozen=True)
class Template:
    name: str
    path: Path
    bytes_: int


@dataclass(frozen=True)
class Used:
    """The draft a template was copied to, and where what stood there before is kept."""

    path: Path
    # The document the draft held, and the last version that failed nothing; None where there
    # was none, or it was the template's own text.
    replaced: Path | None = None
    passed: Path | None = None


def _named(name: str) -> str:
    if not NAME.fullmatch(name):
        raise TemplateError(f"template name {name!r} must be lowercase letters, digits and hyphens")
    return name


def save(job_id: str, name: str) -> Path:
    """Save the job's gated draft document as the template `name`."""
    draft = resolve_inside(f"outputs/{_named(job_id)}/draft")
    try:
        report = json.loads((draft / "report.json").read_text(encoding="utf-8"))
        document = (draft / "resume.yaml").read_bytes()
    except (OSError, json.JSONDecodeError) as exc:
        raise TemplateError(f"no gated draft for {job_id!r}: {exc}") from exc
    if not isinstance(report, dict):
        raise TemplateError(f"the report for {job_id!r} is not readable: rebuild the draft")
    record = cast("dict[str, object]", report)
    if record.get("verdict") not in {"pass", "warn"}:
        raise TemplateError(
            f"the draft for {job_id!r} did not pass its gates, so it is not a shape to reuse"
        )
    # The verdict describes the bytes the build judged. A document edited since
    # then has not passed anything, whatever the report beside it says.
    recorded = record.get("doc_sha256")
    if not isinstance(recorded, str):
        raise TemplateError(
            f"the report for {job_id!r} records no document hash, so its verdict cannot be tied "
            "to these bytes: build the draft again"
        )
    if hashlib.sha256(document).hexdigest() != recorded:
        raise TemplateError(
            f"the document for {job_id!r} has changed since it was gated: build it again first"
        )
    out = private_dir(TEMPLATE_DIR) / f"{_named(name)}.yaml"
    write_private(out, document.decode("utf-8"))
    return out


def listing() -> list[Template]:
    """Every saved template, by name."""
    directory = resolve_inside(TEMPLATE_DIR)
    if not directory.is_dir():
        return []
    return [
        Template(path.stem, path, path.stat().st_size) for path in sorted(directory.glob("*.yaml"))
    ]


def use(name: str, job_id: str, *, overwrite: bool = False) -> Used:
    """Copy the template into the job's draft, ready to edit.

    The copy is a draft, not a result: `callback build` must still be run, and
    every gate judges it as though it had been written by hand.

    With `overwrite`, the draft it replaces is kept as `replaced.yaml` beside the draft
    folder, as a build keeps one, and so is the last version that passed.
    """
    source = resolve_inside(f"{TEMPLATE_DIR}/{_named(name)}.yaml")
    if not source.is_file():
        raise TemplateError(f"no template {name!r}: run `callback template list`")
    with job_lock(_named(job_id)):
        return _use(name, source.read_text(encoding="utf-8"), job_id, overwrite=overwrite)


def _use(name: str, document: str, job_id: str, *, overwrite: bool) -> Used:
    target = private_dir(f"outputs/{job_id}/draft") / "resume.yaml"
    passed = target.parent.parent / PASSED
    if target.exists() and not overwrite:
        raise TemplateError(
            f"{job_id!r} already has a draft document; pass --overwrite to replace it"
        )

    def kept(old: Path) -> Path | None:
        if old.is_symlink() or not old.is_file() or old.read_bytes() == document.encode():
            return None
        return keep_version(passed.parent, old.read_bytes())

    used = Used(target, replaced=kept(target), passed=kept(passed))
    # Every record in the draft judged a different document -- the letter and
    # the form answers are checked against `resume.yaml` too -- and left here
    # they would read as this document's, which `apply` believes. So they go first: one
    # that is open in another program then leaves the draft with its own document.
    for record in GATE_RECORDS:
        remove(target.parent / record)
    # The version kept to go back to was the replaced document's.
    remove(passed)
    write_private(target, document)
    # So an application from this draft can say which template it began as.
    write_private(target.parent / ORIGIN, json.dumps({"template": name}) + "\n")
    return used
