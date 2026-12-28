"""Ask the repository's check about one line. The same file runs in the page and in Python here.

`Page` is what the browser demo needs: one made-up person's built resume, and `check`, which is
`core.receipts.view.check` as the receipts server calls it. Its sentences speak to the person whose
resume it is; `theirs` has them speak of the made-up one, and changes nothing else.

`answer` takes any case, to compare the browser with Python here (`record_pairs.py`,
`measure.mjs`). A case is JSON: `text`, `facts`, and, when it was a question to the receipts page,
the `built` resume and the `line` in it. The answer holds the verdict and findings of
`check_bullet` and what `check` sends the receipts page: the line's state and why.
"""

from __future__ import annotations

import dataclasses
import json
import re
import sys
import time
from pathlib import Path
from types import ModuleType
from typing import Any

# `core.receipts.view` imports the PDF gates, for their names. Pyodide has no build of these three
# libraries, and checking a line calls none of them.
PDF_ONLY = ("pdfplumber", "pypdf", "pypdf.generic", "typst")


class NotHere:
    def __init__(self, *_: object, **__: object) -> None:
        raise RuntimeError("the page has no PDF library")


def without_pdf() -> None:
    """Let the PDF libraries be imported, and fail when one is used."""
    for name in PDF_ONLY:
        module = ModuleType(name)
        module.__getattr__ = lambda _name: NotHere  # type: ignore[method-assign]
        module.__path__ = []
        sys.modules[name] = module


def packed(built: Any) -> dict[str, Any]:
    """A build, as far as checking a line needs it, as JSON can hold it."""
    return {
        "doc": built.doc.model_dump(mode="json"),
        "facts": [f.model_dump(mode="json", by_alias=True) for f in built.facts.values()],
        "outcomes": [dict(o) for o in built.outcomes],
        "reading": dataclasses.asdict(built.reading) if built.reading else None,
    }


def unpacked(built: dict[str, Any]) -> Any:
    """The build that `packed` wrote down. It has no draft on disk, and checking a line looks
    for none."""
    from core.meaning import ReadAgain, Reading
    from core.profile.models import Fact
    from core.receipts.view import Built
    from core.resume.models import ResumeDoc

    reading = built["reading"]
    if reading:
        entries = tuple(ReadAgain(**e) for e in reading["entries"])
        reading = Reading(**{**reading, "entries": entries})
    return Built(
        job_id="made-up",
        doc=ResumeDoc.model_validate(built["doc"]),
        facts={f["id"]: Fact.model_validate(f) for f in built["facts"]},
        outcomes=tuple(built["outcomes"]),
        reading=reading,
        draft=Path("nowhere"),
        doc_sha256="",
        facts_sha256=None,
    )


# What the receipts page says to the person whose resume it is.
_YOUR = re.compile(r"\byour (?=(?:contact |confirmed )?facts?\b|part was\b)")


# The end of a heading's note, for someone who has the document (`view.HEADING_GLOSS`).
REBUILD = " To change one, change the document and build again."


def theirs(view: dict[str, Any], whose: str) -> dict[str, Any]:
    """A line, heading or part as the receipts page shows it, told of someone else: "your fact"
    becomes "Dana's fact", and the hint to have Claude record a number is left out, since nobody
    here has a Claude to tell. So is what to do to a document. The state, the words and the marks on
    them stay as they are."""

    def said(text: str) -> str:
        return _YOUR.sub(f"{whose} ", text)

    gloss = said(view["gloss"]).replace(REBUILD, "")
    told = {**view, "why": [said(x) for x in view["why"]], "gloss": gloss}
    if "hint" in view:
        told["hint"] = ""
        told["notes"] = [said(x) for x in view["notes"]]
        told["unread"] = said(view["unread"])
        told["named"] = [{**n, "said": said(n["said"])} for n in view["named"]]
    return told


def whose(name: str) -> str:
    """ "Dana's", of "Dana Vex"."""
    return f"{name.split()[0]}'s"


class Page:
    """The person the page shows."""

    def __init__(self, person: str) -> None:
        self._built = unpacked(json.loads(person))

    def check(self, line: int, text: str) -> str:
        """What the receipts server answers when it is asked the same, told of this person."""
        from core.receipts.view import check

        got, name = check(self._built, line, text), whose(self._built.doc.identity.name)
        changed = _YOUR.sub(f"{name} ", got["changed"])
        return json.dumps({"line": theirs(got["line"], name), "changed": changed})


def answer(case: dict[str, Any]) -> dict[str, Any]:
    from core.checks.grounding import check_bullet
    from core.profile.models import Fact
    from core.receipts.view import check

    facts = [Fact.model_validate(f) for f in case["facts"]]
    verdict, findings = check_bullet(case["text"], facts)
    built = case.get("built") or {
        "doc": {
            "identity": {"name": "Maya Okafor", "email": "maya.okafor@example.com"},
            "sections": [
                {
                    "title": "Experience",
                    "entries": [
                        {
                            "heading": "Tallgrass Logistics",
                            "sources": [],
                            "bullets": [{"text": "Did it", "sources": [f.id for f in facts]}],
                        }
                    ],
                }
            ],
        },
        "facts": case["facts"],
        "outcomes": [],
        "reading": None,
    }
    return {
        "verdict": str(verdict),
        "findings": [[str(f.kind), f.detail] for f in findings],
        "page": check(unpacked(built), case.get("line", 0), case["text"]),
    }


def answer_json(case: str) -> str:
    """The answer, and how long it took in milliseconds."""
    asked = json.loads(case)
    started = time.perf_counter()
    said = answer(asked)
    return json.dumps({"ms": (time.perf_counter() - started) * 1000, "answer": said})
