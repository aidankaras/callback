"""Lines to read again: what Claude is asked about the meaning of each line, and its answer.

No gate can see "helped build" turned into "built". Claude often can, so the
`tailor` skill has a fresh session read every line beside its facts. This module
calls no model. It writes the text that session gets and reads what came back.

- **What is asked is what was measured.** The prompt is
  `evals/meaning/prompt.md` itself, and the lines are laid out by the function the
  measurement uses. The rates in `evals/meaning/README.md` are about that text.
- **The answer is data, and only its exact form counts.** An entry must name a line
  there is and quote words that stand in that line and in one of its facts.
  Everything else is dropped and counted. Of what is taken, the candidate sees only
  their own words and this module's: the model's remark is never shown, so nothing
  it or a fact says can read as a verdict.
- **It advises.** No verdict or exit code depends on it. A line without an entry is
  one where nothing was noticed, never one that is right.

What is asked has an id, a part of its hash, and an answer is handed in with the id of
the text it was given to: its numbers may name other lines in another version. The
answer is kept beside the build it is about and read anew each time, and it counts
only while the same lines, facts and prompt would be asked about again.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from core.apply import ApplyError, judged_resume
from core.draft import READING
from core.paths import resolve_inside, write_private
from core.places import line_names
from core.profile.models import Fact
from core.profile.store import load_facts
from core.resume.io import parse_doc
from core.resume.models import ResumeDoc

PROMPT = Path(__file__).resolve().parents[1] / "evals" / "meaning" / "prompt.md"
# The prompt's kinds of change, in words for the candidate.
KINDS = {
    "who": "who did the work, or how large your part was",
    "direction": "which way something moved, or which came out ahead",
    "scope": "how much, how many, how often, how long or how widely",
    "not": 'a "not", "never", "only" or "except" that got lost or turned round',
    "link": "what belongs together, or what caused what",
    "other": "something else in what is claimed",
}
NOTHING = "no change seen"
TITLE = "LINES TO READ AGAIN"
_ID_LENGTH = 12
# The models a report may name. Asked about one line that took credit for others' work, Opus
# named it far more often than Sonnet did, so the report says which one read the lines.
BEST = "Opus"
_MODEL = re.compile(
    r"(?:claude[- ])?(opus|sonnet|haiku|fable)(?:[- ][0-9][0-9.-]*)?(?:\[1m\])?", re.IGNORECASE
)

_JOB_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
_ANSWERED = re.compile(r"([0-9]{1,4})\s*\|\s*(.+)")
_ENTRY = re.compile(
    r'`?(?P<kind>[a-z]+)`?\s*\|\s*fact:\s*"(?P<fact>.+?)"\s*\|\s*bullet:\s*"(?P<line>.+?)"'
    r"\s*\|\s*\S.*"
)
_STRAIGHT = str.maketrans("\u2019\u2018\u201c\u201d", "''\"\"")


class MeaningError(ValueError):
    """The lines could not be asked about, or an answer does not belong to them."""


@dataclass(frozen=True)
class Asked:
    """The text for the session that reads the lines, and the id its answer comes back with."""

    text: str
    id: str


@dataclass(frozen=True)
class Line:
    """One line of the resume and the text of each fact it cites."""

    where: str
    text: str
    facts: tuple[str, ...]


@dataclass(frozen=True)
class ReadAgain:
    """A line whose meaning may have changed, with the words that show it."""

    where: str
    line: str
    kind: str
    fact_words: str
    line_words: str

    @property
    def what(self) -> str:
        return KINDS[self.kind]


@dataclass(frozen=True)
class Reading:
    """What one answer says of the lines. `unanswered` names those it says nothing usable
    about, and `left_out` counts the parts of it that were not taken. `model` is the one
    that answered, as far as the session said."""

    lines: int
    entries: tuple[ReadAgain, ...] = ()
    unanswered: tuple[str, ...] = ()
    left_out: int = 0
    model: str | None = None


def model_name(given: str) -> str:
    """The model `given` names, as the report writes it: "claude-opus-5-6" is "Opus"."""
    found = _MODEL.fullmatch(given.strip())
    if found is None:
        raise MeaningError(
            f"{given!r} is not a model the report can name: give opus, sonnet, haiku or fable, "
            "or leave the model out if you don't know it"
        )
    return found[1].capitalize()


def _flat(text: str) -> str:
    # One line, whatever the text holds: a line break in a fact could otherwise start what
    # reads as another numbered line.
    return " ".join(text.split())


def numbered(lines: Sequence[tuple[str, Sequence[str]]]) -> str:
    """The lines as Claude gets them: numbered, each with its facts under it."""
    return "\n".join(
        f"{number}. {_flat(text)}\n" + "".join(f"   - Fact: {_flat(f)}\n" for f in facts)
        for number, (text, facts) in enumerate(lines, 1)
    )


def asked(lines: Sequence[tuple[str, Sequence[str]]]) -> str:
    """The whole text for the session that reads them: the measured prompt, then the lines."""
    try:
        prompt = PROMPT.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise MeaningError(
            "the prompt for this step comes only with the callback plugin or a copy of its "
            "repository, not with the Python package alone"
        ) from exc
    return f"{prompt}\n{numbered(lines)}"


def lines_of(doc: ResumeDoc, facts: Mapping[str, Fact]) -> list[Line]:
    """Every line the resume prints in prose, the summary's sentences first."""
    return [
        Line(where, bullet.text, tuple(facts[s].text for s in bullet.sources if s in facts))
        for where, (_, bullet) in zip(line_names(doc), doc.statements(), strict=True)
    ]


def _stands(quote: str, text: str) -> bool:
    """Whether `quote` stands in `text` as whole words, letter for letter."""
    whole = rf"(?<!\w){re.escape(quote)}(?!\w)"
    return any(c.isalnum() for c in quote) and re.search(whole, text) is not None


def _plain(text: str) -> str:
    return _flat(text.translate(_STRAIGHT))


def _entry(rest: str, line: Line) -> ReadAgain | None:
    """The entry in `rest` about `line`, if it has the form and its quotes stand."""
    found = _ENTRY.fullmatch(rest)
    if found is None or found["kind"] not in KINDS:
        return None
    fact_words, line_words = _plain(found["fact"]), _plain(found["line"])
    if not _stands(line_words, _plain(line.text)):
        return None
    if not any(_stands(fact_words, _plain(f)) for f in line.facts):
        return None
    return ReadAgain(line.where, _flat(line.text), found["kind"], fact_words, line_words)


def read(answer: str, lines: Sequence[Line], model: str | None = None) -> Reading:
    """What `answer` says of `lines`, taking only what is in the form the prompt asks for."""
    entries: dict[int, list[ReadAgain]] = {}
    clear: set[int] = set()
    refused: set[int] = set()
    left_out = 0
    # Some editors and shells open a file with a byte-order mark, which would cost line 1.
    for raw in answer.removeprefix("\ufeff").split("\n"):
        said = raw.strip()
        if not said or said.startswith("```"):
            continue
        found = _ANSWERED.fullmatch(said)
        number = int(found[1]) if found else 0
        if found is None or not 1 <= number <= len(lines):
            left_out += 1
            continue
        if found[2].casefold().rstrip(".") == NOTHING:
            clear.add(number)
            continue
        entry = _entry(found[2], lines[number - 1])
        if entry is None:
            refused.add(number)
            left_out += 1
        elif entry not in entries.setdefault(number, []):
            entries[number].append(entry)
    # A line with an entry that had to be dropped is not one where nothing was noticed.
    told = set(entries) | (clear - refused)
    return Reading(
        lines=len(lines),
        entries=tuple(e for n in sorted(entries) for e in entries[n]),
        unanswered=tuple(x.where for n, x in enumerate(lines, 1) if n not in told),
        left_out=left_out,
        model=model,
    )


def section(reading: Reading | None) -> list[str]:
    """The report's part about the reading; `None` when there was none of this version."""
    if reading is None:
        return [
            TITLE,
            "Claude has not read this version line by line beside your facts, so there is no",
            "list. Read the lines yourself.",
        ]
    who = f"Claude {reading.model}" if reading.model else "Claude"
    if reading.model is None:
        which = " It isn't known which model did."
    elif reading.model == BEST:
        which = ""
    else:
        which = f" A smaller model than {BEST} misses more of these."
    was = "read" if len(reading.unanswered) < reading.lines else "was asked to read"
    said = [f"{who} {was} each line beside its fact.{which}"]
    if len(reading.unanswered) == reading.lines:
        said += [
            "It gave no answer that could be used, so there is no list. Read the lines yourself."
        ]
    elif reading.entries:
        said += [
            "These may say something else than the fact does. The list can be wrong, and it can",
            "miss changes:",
        ]
        for e in reading.entries:
            said += [
                f"  - {e.where}: {e.what}",
                f'      your fact: "{e.fact_words}"',
                f'      the line:  "{e.line_words}"',
            ]
    elif reading.unanswered:
        said += [
            "On some it gave no usable answer. On the others: nothing noticed; this can miss",
            "changes, so read the lines yourself.",
        ]
    else:
        said += ["Nothing noticed; this can miss changes, so read the lines yourself."]
    if reading.unanswered and len(reading.unanswered) < reading.lines:
        said.append(f"No usable answer on: {'; '.join(reading.unanswered)}.")
    if reading.left_out:
        parts = "1 part" if reading.left_out == 1 else f"{reading.left_out} parts"
        said.append(
            f"Left out: {parts} of the answer, not in the form asked for or quoting words that "
            "aren't there."
        )
    return [TITLE, *said]


def _built(job_id: str) -> tuple[Path, list[Line]]:
    """The job's draft folder and its lines, once the draft is one that may be copied."""
    if not _JOB_ID.fullmatch(job_id):
        raise MeaningError(f"no job is called {job_id!r}")
    draft = resolve_inside(f"outputs/{job_id}/draft")
    try:
        judged_resume(draft, accept_warnings=True)
    except ApplyError as exc:
        raise MeaningError(str(exc)) from exc
    document = draft / "resume.yaml"
    return draft, lines_of(parse_doc(document.read_bytes(), origin=document), load_facts())


def _asked_of(lines: Sequence[Line]) -> tuple[str, str]:
    """The text to ask, and its hash, which an answer is held to."""
    text = asked([(line.text, line.facts) for line in lines])
    return text, hashlib.sha256(text.encode("utf-8")).hexdigest()


def _record(draft: Path) -> dict[str, Any]:
    """What was asked and answered about this draft; empty if nothing usable is there."""
    try:
        saved = json.loads((draft / READING).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}
    return cast("dict[str, Any]", saved) if isinstance(saved, dict) else {}


def ask(job_id: str) -> Asked:
    """What a fresh Claude session is to answer about the job's built resume."""
    draft, lines = _built(job_id)
    text, digest = _asked_of(lines)
    write_private(draft / READING, json.dumps({"asked_sha256": digest}) + "\n")
    return Asked(text, digest[:_ID_LENGTH])


def take(job_id: str, answer: str, asked_id: str | None, model: str | None = None) -> Reading:
    """Keep `answer`, and the model that gave it, for the job's report; return what it says.

    `asked_id` is the id `ask` gave with the text that was answered. An answer about an
    earlier version is refused, whatever has been asked since: its numbers may name other
    lines now."""
    draft, lines = _built(job_id)
    _, digest = _asked_of(lines)
    if asked_id is None:
        raise MeaningError(
            "an answer is handed in with the id that came with the text it answers (`asked_id`, "
            "or --asked-id)"
        )
    if asked_id.strip() != digest[:_ID_LENGTH]:
        raise MeaningError(
            "this answer is not about this version of the resume: run `callback read-again "
            f"{job_id}` again, and have what it prints answered"
        )
    name = model_name(model) if model else None
    record = {"asked_sha256": digest, "answer": answer, "model": name}
    write_private(draft / READING, json.dumps(record, indent=2) + "\n")
    return read(answer, lines, name)


def reading_of(draft: Path, doc: ResumeDoc, facts: Mapping[str, Fact]) -> Reading | None:
    """What was answered about exactly these lines and facts, or `None`."""
    saved = _record(draft)
    answer = saved.get("answer")
    lines = lines_of(doc, facts)
    try:
        digest = _asked_of(lines)[1]
    except MeaningError:
        # No prompt here, so nothing says what the answer was about: it counts as no reading.
        return None
    if not isinstance(answer, str) or saved.get("asked_sha256") != digest:
        return None
    model = saved.get("model")
    # An older record names none, and one edited since may hold anything.
    found = _MODEL.fullmatch(model) if isinstance(model, str) else None
    return read(answer, lines, found[1].capitalize() if found else None)
