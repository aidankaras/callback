"""What a job's draft directory holds, and which of it records a judgement.

A draft holds the documents the candidate is working on and, beside each, the
record of the gates that judged it: a rendered PDF, a verdict, the hashes of
the bytes that were judged. Those records are about *those* bytes. Left beside
a different document they read as its own, and `core.apply` believes them.

The lists live here rather than in the modules that write them so that a
reader replacing a document -- `core.templates` -- clears every record rather
than the one list it happened to import, and so the next gate's artifacts are
cleared by adding them in one place.
"""

from __future__ import annotations

from pathlib import Path

from core.paths import patient, write_private_bytes

# `callback build`
# (`READING` is `callback read-again`'s: what Claude noticed in that build's lines)
READING = "reading.json"
RESUME_ARTIFACTS = ("resume.pdf", "report.md", "report.json", READING)
# `callback letter`
LETTER_ARTIFACTS = ("cover-letter.pdf", "letter-report.md", "letter-report.json")
# `callback answers`
ANSWERS_ARTIFACTS = ("answers.md", "answers-report.json")

# Which template `callback template use` seeded the draft from, if any. Not a
# judgement of the document, so not among the records below: editing the
# draft is the point of a template, and the origin survives it.
ORIGIN = "origin.json"

# The last document whose build failed nothing, kept by `callback build` so it can be put
# back. It stands beside the draft directory, not in it: a build that fails clears the draft
# of every judgement and must leave this.
PASSED = "passed.yaml"
# What another version took the place of; later ones are numbered from 2.
REPLACED = "replaced"

# Everything in a draft that records a judgement of a particular document.
GATE_RECORDS = (*RESUME_ARTIFACTS, *LETTER_ARTIFACTS, *ANSWERS_ARTIFACTS)


def keep_version(job: Path, data: bytes) -> Path:
    """The file in the job's folder that holds the replaced document `data`, written if there
    is none yet."""
    n = 1
    while True:
        path = job / (f"{REPLACED}.yaml" if n == 1 else f"{REPLACED}-{n}.yaml")
        if path.is_file() and path.read_bytes() == data:
            return path
        if not path.exists() and not path.is_symlink():
            write_private_bytes(path, data)
            return path
        n += 1


def remove(path: Path) -> None:
    """Delete one file of a draft, if it is there."""
    patient(lambda: path.unlink(missing_ok=True))
