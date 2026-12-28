"""The guided path: from a resume PDF to a checked one beside it, with one review.

The first test walks three made-up people through the commands a session runs --
import, add, the review, build, copy -- by way of the command line's own
functions, with a scripted terminal in the person's place. The rest pin what
that walk relies on: that nothing is confirmed unseen, that a drafted fact's
faults come out before anyone is asked, that the skill's own examples build,
and that the copy replaces nothing.
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Any, cast

import pdfplumber
import pytest
import yaml

from core.checks.claims import check_claims
from core.checks.style import resume_findings
from core.cli import main
from core.copyout import (
    CopyError,
    _create,  # pyright: ignore[reportPrivateUsage]
    copy_out,
    remember_folder,
    standing,
    to_look_at,
)
from core.draftcheck import CONTACT, left_out, refusals
from core.factscmd import add_from_file, confirm
from core.gates import run_gates
from core.paths import ensure_home, write_private_bytes
from core.profile.models import Fact, FactKind, Provenance, Trust
from core.profile.store import load_facts
from core.render.typst import render
from core.resume.io import parse_doc
from core.resume.models import ResumeDoc
from core.terminal import review_line
from tests.guided_people import PEOPLE, STUDENT, Part, Person, drafted_facts, old_resume, tailored

ROOT = Path(__file__).resolve().parent.parent
JOB = "acme-support"
FORMATS = ROOT / "skills/tailor/references/formats.md"


class Typed:
    """A terminal that types from a script and keeps what it was shown."""

    def __init__(self, *answers: str) -> None:
        self.waiting = list(answers)
        self.typed = 0
        self.shown = io.StringIO()

    def __call__(self) -> Typed:
        return self

    def readline(self, size: int = -1, /) -> str:
        if not self.waiting:
            return ""
        self.typed += 1
        return self.waiting.pop(0) + "\n"

    def write(self, s: str, /) -> int:
        return self.shown.write(s)

    def flush(self) -> None: ...

    def close(self) -> None: ...

    @property
    def screen(self) -> str:
        return self.shown.getvalue()


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("CALLBACK_HOME", str(tmp_path / "cb"))
    return ensure_home()


def _text(pdf: Path) -> str:
    with pdfplumber.open(str(pdf)) as pages:
        return "\n".join(page.extract_text() for page in pages.pages)


def _flat(text: str) -> str:
    return " ".join(text.replace("\u2013", "-").split())


def _store(home: Path, facts: list[dict[str, Any]]) -> Path:
    path = home / "inbox" / "drafted-facts.yaml"
    path.write_text(yaml.safe_dump(facts, sort_keys=False), encoding="utf-8")
    return path


def _document(home: Path, doc: dict[str, Any]) -> Path:
    path = home / "outputs" / JOB / "draft" / "resume.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    return path


def _draft(fid: str, **fields: Any) -> dict[str, Any]:
    provenance = {"source": "import:x.pdf", "trust": "import_unconfirmed"}
    return {"id": fid, "kind": "experience_detail", "provenance": provenance, **fields}


# --- the whole path -------------------------------------------------------------


@pytest.mark.slow
@pytest.mark.parametrize("person", PEOPLE, ids=lambda p: p.name)
def test_a_resume_becomes_a_checked_one_beside_it_with_one_review(
    person: Person,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    folder = tmp_path / "My Documents"
    folder.mkdir()
    old = folder / "My Resume.pdf"
    old_resume(person, old)
    before = old.read_bytes()

    # Import reads it, clean, with the two things a stranger's resume lost.
    assert main(["import", str(old)]) == 0
    imported = _flat((home / "inbox" / "my-resume.txt").read_text(encoding="utf-8"))
    assert person.city in imported
    if person.pages > 1:
        assert main(["profile", "--pages", str(person.pages)]) == 0

    # The draft has nothing wrong with it, and the line to paste comes last.
    capsys.readouterr()
    assert main(["facts", "add", str(_store(home, drafted_facts(person)))]) == 0
    added = capsys.readouterr()
    assert added.err == "", "a fault here would mean a second review"
    assert added.out.rstrip().endswith(review_line())

    # One sitting: a part of the resume at a time, in the resume's order.
    terminal = Typed(*person.answers)
    monkeypatch.setattr("core.terminal._open_tty", terminal)
    assert main(["facts", "confirm"]) == 0
    assert terminal.typed == len(person.answers)
    assert len(person.answers) == len(person.groups()) + bool(person.not_theirs)
    assert terminal.waiting == []
    headings = re.findall(r"^--- \d+ of \d+: (.+) ---$", terminal.screen, re.MULTILINE)
    assert headings == person.groups()
    for drafted in drafted_facts(person):
        assert drafted["text"] in terminal.screen
    assert f"city: {person.city}" in terminal.screen
    for raw in ("{", "}", "None", "'value'", "experience_detail", "import_unconfirmed"):
        assert raw not in terminal.screen, raw

    stored = load_facts()
    declined = sorted(f.text for f in stored.values() if not f.selectable())
    assert declined == sorted(person.not_theirs)
    capsys.readouterr()
    assert main(["facts", "list", "--unconfirmed"]) == 0
    assert capsys.readouterr().out == "", "nothing may be left for a second review"

    # The build: no gate refuses it, with every line and skill on the page.
    document = _document(home, tailored(person))
    code = main(["build", str(document), "--job", JOB])
    said = capsys.readouterr().out
    assert said.startswith(person.verdict), (home / "outputs" / JOB / "draft/report.md").read_text(
        encoding="utf-8"
    )
    assert code == {"NOTHING FLAGGED": 0, "WARN": 1}[person.verdict]

    # The copy: beside the resume, the bytes that were judged, and a report.
    assert main(["copy", JOB]) == 0
    stem = f"{person.name} resume {JOB}"
    pdf, report = folder / f"{stem}.pdf", folder / f"{stem} report.txt"
    assert sorted(folder.iterdir()) == sorted([old, pdf, report])
    assert old.read_bytes() == before
    assert pdf.read_bytes() == (home / "outputs" / JOB / "draft" / "resume.pdf").read_bytes()

    page = _flat(_text(pdf))
    assert person.city in page.split(person.contacts[0])[0], "the city, in the contact line"
    for part in person.parts:
        assert part.printed_end() in page
        for line in part.lines:
            assert _flat(line.text) in page
    with pdfplumber.open(str(pdf)) as pages:
        assert len(pages.pages) == person.pages

    lines = report.read_text(encoding="utf-8").splitlines()
    assert lines[2].startswith("READY TO READ")
    for part in person.parts:
        header = lines.index(", ".join(p for p in _printed_header(part) if p))
        said = lines[header + 1]
        assert said.startswith("      fact: ") and part.organization in said
        assert "(expected)" in said if part.expected else "(expected)" not in said
        for line in part.lines:
            at = lines.index(f"  - {line.text}")
            assert lines[at + 1] == f"      fact: {line.text}"


def _printed_header(part: Part) -> list[str | None]:
    dates = f"{part.printed_start()} - {part.printed_end()}"
    return [part.organization, part.title, part.place, dates]


def test_the_student_resume_says_expected_before_and_after() -> None:
    """The premise of the walk above: the made-up student has what a real run lost."""
    assert "Expected May 2027" in [p.printed_end() for p in STUDENT.parts]
    assert STUDENT.city == "Columbus, OH"


# --- the review -----------------------------------------------------------------

EVERYTHING = [
    _draft(
        "job",
        kind="experience",
        text="Analyst at Harbor Lab",
        organization="Harbor Lab",
        title="Analyst",
        location="Boston, MA",
        dates={"start": "2024-06", "end": "2025-08"},
        entities=["Harbor Lab", "Tableau"],
    ),
    _draft(
        "cut",
        parent="job",
        text="Cut query time",
        numbers={"seconds_before": {"value": 90}, "seconds_after": {"value": 1200.5, "unit": "ms"}},
        derived=[
            {"label": "drop", "op": "pct_change", "from": ["seconds_before", "seconds_after"]}
        ],
        entities=["SQL"],
        dates={"start": "2024-07", "end": "2024-09"},
    ),
    _draft("nested", parent="cut", text="Wrote the index"),
    _draft("skill", kind="skill", text="Statistics, mostly Regression", entities=["R"]),
]


def test_everything_a_fact_could_back_is_on_the_screen(home: Path) -> None:
    """One answer covers a group, so a field left off the screen would be
    confirmed unseen. Mutation: drop any one line from `fact_lines` -- fails."""
    add_from_file(_store(home, EVERYTHING))
    terminal = Typed("q")
    assert confirm([], open_tty=terminal) == []
    terminal = Typed("y", "y")
    assert confirm([], open_tty=terminal) == ["job", "cut", "nested", "skill"]
    for said in (
        "1. The job: Analyst at Harbor Lab",
        "employer: Harbor Lab | title: Analyst | place: Boston, MA | dates: Jun 2024 to Aug 2025",
        "names as used: Harbor Lab, Tableau",
        "2. Cut query time",
        "dates: Jul 2024 to Sep 2024",
        "figures: seconds before: 90; seconds after: 1,200.5 ms",
        "drop = the percent change from seconds before to seconds after",
        "names as used: SQL",
        "3. Wrote the index",
        "part of: Cut query time",
        # "R" is not said by "Regression", so it is shown by itself.
        "names as used: R\n",
    ):
        assert said in terminal.screen, (said, terminal.screen)


def test_every_waiting_fact_is_asked_about_once_whatever_it_is_filed_under(home: Path) -> None:
    """A fact that fits no part of a resume still gets its question. Mutation:
    drop the last group from `grouped` -- the strays are never offered."""
    strays = [
        _draft("loose", text="Wrote a memo"),
        _draft("lost", parent="gone", text="Ran a stall"),
        _draft("loop-a", parent="loop-b", text="First half"),
        _draft("loop-b", parent="loop-a", text="Second half"),
        _draft("none", kind="absent", text="Kubernetes"),
        _draft("side", kind="project", parent="job", text="Side Project"),
    ]
    add_from_file(_store(home, [*strays, *EVERYTHING, CONTACT_FACT]))
    terminal = Typed(*["y"] * 20)
    asked = confirm([], open_tty=terminal)
    assert sorted(asked) == sorted(load_facts()) and len(asked) == len(set(asked))
    assert asked[0] == "contact" and asked[asked.index("skill") - 1] != "none"
    assert "part of: something that is not on file" in terminal.screen
    assert "part of: Analyst, Harbor Lab" in terminal.screen


@pytest.mark.parametrize(
    ("fields", "said"),
    [
        # Each of these can put something on a page: "Present" in a header, a
        # tool in a bullet that cites the job, a figure read as a small one.
        ({"dates": {}}, "dates: still going on, with no start given"),
        (
            {"text": "Analyst, moved reports off AWS", "entities": ["AWS"]},
            "names as used: Amazon Web Services",
        ),
        ({"kind": "absent", "text": "No SQL yet", "entities": ["SQL"]}, "names as used: SQL"),
        ({"numbers": {"rows": {"value": 12e9}}}, "figures: rows: 12,000,000,000\n"),
        ({"numbers": {"rate": {"value": 0.00001}}}, "figures: rate: 0.00001\n"),
        # A year is not a quantity, and a product can share the employer's name.
        ({"numbers": {"first_year": {"value": 2020}}}, "figures: first year: 2020\n"),
        ({"numbers": {"rows": {"value": 2020, "unit": "ms"}}}, "figures: rows: 2,020 ms\n"),
        ({"numbers": {"rows": {"value": 2100}}}, "figures: rows: 2,100\n"),
        ({"entities": ["Harbor Lab"]}, "names as used: Harbor Lab\n"),
    ],
)
def test_what_is_easy_to_leave_off_the_screen_is_on_it(
    home: Path, fields: dict[str, Any], said: str
) -> None:
    add_from_file(_store(home, [{**JOB_FACT, "entities": [], **fields}]))
    terminal = Typed("q")
    confirm([], open_tty=terminal)
    assert said in terminal.screen, terminal.screen


def test_the_wrong_ones_are_named_and_the_rest_stand(home: Path) -> None:
    add_from_file(_store(home, EVERYTHING))
    # Named, read back, thought better of, and named again.
    terminal = Typed("1", "n", "2", "y", "n")
    assert confirm([], open_tty=terminal) == ["job", "nested"]
    assert "Marking these wrong, and the other 2 right:\n  2. Cut query time\n" in terminal.screen
    facts = load_facts()
    assert [f for f in facts if facts[f].declined_on is not None] == ["cut", "skill"]


@pytest.mark.parametrize(
    "unclear", ["", "4", "0", "2-9", "all", "1.5", "-1", "y 2", "wrong", "3-1", "n"]
)
def test_an_unclear_answer_is_asked_again_and_confirms_nothing(home: Path, unclear: str) -> None:
    """Naming the wrong ones calls the others right, so a slip must not be read
    as an answer. Mutation: drop the range check -- "4" confirms three facts."""
    add_from_file(_store(home, EVERYTHING))
    assert confirm([], open_tty=Typed(unclear)) == []
    assert all(f.declined_on is None for f in load_facts().values())


def test_several_can_be_named_in_the_ways_people_write_them(home: Path) -> None:
    for answer in ("1,3", "1 3", "1, 3"):
        add_from_file(_store(home, EVERYTHING))
        assert confirm([], open_tty=Typed(answer, "y")) == ["cut"], answer
        (home / "facts.yaml").unlink()
    add_from_file(_store(home, EVERYTHING))
    assert confirm([], open_tty=Typed("n", "1-3", "y", "y")) == ["skill"]


class _Meanwhile(Typed):
    """Someone at the terminal, while another shell replaces a drafted fact."""

    def __init__(self, change: Path, *answers: str) -> None:
        super().__init__(*answers)
        self.change = change

    def readline(self, size: int = -1, /) -> str:
        assert add_from_file(self.change, replace=True)[1] == []
        return super().readline(size)


@pytest.mark.parametrize(
    ("changed", "kept"),
    [
        pytest.param({**EVERYTHING[1], "text": "Cut query time in half"}, ["job"], id="its-text"),
        pytest.param({**EVERYTHING[0], "organization": "Harbor Bank"}, [], id="what-it-is-under"),
    ],
)
def test_a_fact_changed_since_it_was_shown_keeps_no_answer(
    home: Path, tmp_path: Path, changed: dict[str, Any], kept: list[str]
) -> None:
    """Including one now filed under a different employer from the one on screen.
    Mutation: compare the fact alone, not its lineage -- the second case fails."""
    add_from_file(_store(home, EVERYTHING[:3]))
    change = tmp_path / "change.yaml"
    change.write_text(yaml.safe_dump([changed]), encoding="utf-8")
    assert confirm([], open_tty=_Meanwhile(change, "y")) == kept
    assert [fid for fid, f in load_facts().items() if f.selectable()] == kept


def test_text_that_would_not_show_is_made_visible(home: Path) -> None:
    """An escape sequence could wipe the line above it; a zero-width space could
    split a word. Mutation: print the text as it is -- this fails."""
    hostile = "Wrote\x1b[2K the guide\nAll right?\u200b y"
    add_from_file(_store(home, [_draft("a", text=hostile)]))
    terminal = Typed("q")
    confirm([], open_tty=terminal)
    assert "\x1b" not in terminal.screen and "\u200b" not in terminal.screen
    assert "Wrote<U+001B>[2K the guide All right?<U+200B> y" in terminal.screen


def test_a_new_line_under_a_confirmed_job_is_shown_with_that_job(home: Path) -> None:
    add_from_file(_store(home, EVERYTHING))
    assert confirm(["job"], open_tty=Typed("y")) == ["job"]
    terminal = Typed("q")
    confirm(["cut"], open_tty=terminal)
    assert "1 of 1: Analyst, Harbor Lab" in terminal.screen
    assert "You already confirmed this one" in terminal.screen


# --- faults found before anyone is asked ------------------------------------------

CONTACT_FACT = _draft(
    "contact",
    kind="links",
    text="Dana Vex, d@example.com",
    location="Boston, MA",
    entities=["Dana Vex", "d@example.com"],
)
JOB_FACT = {**EVERYTHING[0], "id": "role"}
LINE = _draft("line", parent="role", text="Wrote the runbook")
FAULTS: dict[str, tuple[list[dict[str, Any]], str, str]] = {
    "a-project-with-no-name": (
        [_draft("app", kind="project", text="Bus Tracker")],
        "app",
        "organization",
    ),
    "a-line-under-nothing": ([{**LINE, "parent": None}], "line", "parent"),
    "a-line-under-something-missing": ([{**LINE, "parent": "gone"}], "line", "gone"),
    "a-line-under-a-skill": (
        [_draft("sql", kind="skill", text="SQL"), {**LINE, "parent": "sql"}],
        "line",
        "no job, degree or project",
    ),
    "a-line-under-another-line": (
        [JOB_FACT, {**LINE, "id": "above"}, {**LINE, "parent": "above"}],
        "line",
        "name role as its `parent`",
    ),
    "a-date-in-words": (
        [{**JOB_FACT, "dates": {"start": "June 2024"}}, LINE],
        "role",
        "YYYY-MM",
    ),
    "present-as-an-end": (
        [{**JOB_FACT, "dates": {"start": "2024-06", "end": "Present"}}, LINE],
        "role",
        "leave `end` out",
    ),
    "expected-with-no-date": (
        [{**JOB_FACT, "dates": {"start": "2024-06", "expected": True}}, LINE],
        "role",
        "`expected`",
    ),
    "several-skills-in-one": (
        [_draft("tools", kind="skill", text="Python, SQL")],
        "tools",
        "one fact for each skill",
    ),
}


def _entry_for(fact: Fact) -> dict[str, Any]:
    """The header a resume would print for `fact`, as the skill says to write it."""
    dates = fact.dates
    end = "Present" if dates is None or dates.end in (None, "Present") else "Aug 2025"
    if dates is not None and dates.expected:
        end = "Expected Aug 2025"
    header = {
        "heading": fact.organization or fact.text,
        "subheading": fact.title,
        "sources": [fact.id],
        "start": "Jun 2024" if dates else None,
        "end": end if dates else None,
    }
    return {k: v for k, v in header.items() if v is not None}


@pytest.mark.parametrize("name", FAULTS)
def test_what_a_build_would_refuse_is_reported_when_the_fact_is_added(
    name: str, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Each fault is shown to be one: the fact is confirmed as drafted and the
    claims gate refuses the page written from it. Mutation: drop that fault's
    check from `core.draftcheck` -- its case fails here."""
    drafts, fid, said = FAULTS[name]
    assert main(["facts", "add", str(_store(home, [CONTACT_FACT, *drafts]))]) == 0
    err = capsys.readouterr().err
    assert f"  {fid}: a build would refuse this as drafted" in err and said in err

    confirm([], open_tty=Typed(*["y"] * 9))
    facts = load_facts()
    assert facts[fid].selectable(), "premise: confirmed as drafted"
    body: dict[str, Any] = {"identity": {"name": "Dana Vex", "email": "d@example.com"}}
    if facts[fid].kind == "skill":
        body["sections"] = [{"title": "Skills", "skills": ["Python"]}]
    else:
        header = facts.get("role", facts[fid])
        entry = _entry_for(header)
        entry["bullets"] = [{"text": LINE["text"], "sources": ["line"]}] if "line" in facts else []
        if header.kind == "experience_detail":
            entry |= {"heading": "Harbor Lab", "sources": ["real"]}
            confirmed = Provenance(source="user:x", trust=Trust.USER_CONFIRMED)
            facts["real"] = Fact.model_validate(
                {**JOB_FACT, "id": "real", "provenance": confirmed, "text": "Analyst"}
            )
        body["sections"] = [{"title": "Experience", "entries": [entry]}]
    assert check_claims(ResumeDoc.model_validate(body), facts).verdict == "fail"


def test_contact_details_are_asked_for_before_the_review(home: Path) -> None:
    add_from_file(_store(home, [JOB_FACT, LINE]))
    assert list(refusals(["role", "line"], load_facts())) == [CONTACT]
    bare = {**CONTACT_FACT, "text": "Dana Vex", "entities": ["+1 555 0100", "danavex.dev"]}
    add_from_file(_store(home, [bare]))
    assert [f.split(",")[0] for f in refusals(["contact"], load_facts())["contact"]] == [
        "its `entities` hold no email address",
        "its `entities` hold no name",
    ]


def test_contact_details_may_be_spread_out_but_none_may_be_forgotten(home: Path) -> None:
    portfolio = _draft("site", kind="links", text="danavex.dev", entities=["danavex.dev"])
    add_from_file(_store(home, [CONTACT_FACT, portfolio]))
    assert refusals(["contact", "site"], load_facts()) == {}
    text = "Dana Vex, d@example.com, 614-555-0100 | github.com/dana-vex-example"
    more = {**CONTACT_FACT, "text": text}
    add_from_file(_store(home, [more]), replace=True)
    found = refusals(["contact"], load_facts())["contact"]
    assert "614-555-0100" in found[0] and "github.com/dana-vex-example" in found[1], found


def test_a_stock_phrase_and_a_broken_derivation_are_reported(home: Path) -> None:
    phrase = _draft("p", parent="role", text="Spearheaded the audit")
    broken = {**JOB_FACT, "derived": [{"label": "x", "op": "sum", "from": ["nothing"]}]}
    add_from_file(_store(home, [CONTACT_FACT, broken, phrase]))
    found = refusals(["role", "p"], load_facts())
    assert "Spearheaded" in found["p"][0] and "nothing" in found["role"][0]


def test_what_a_header_leaves_out_is_named_but_not_called_a_fault(home: Path) -> None:
    bare = _draft("role", kind="experience", text="Analyst", organization="Harbor Lab")
    add_from_file(_store(home, [{**CONTACT_FACT, "location": None}, bare]))
    stored = load_facts()
    assert refusals(["contact", "role"], stored) == {}
    assert left_out(["contact", "role"], stored) == {
        "contact": ["location (the city)"],
        "role": ["title", "location", "dates"],
    }
    # A project's too, empty dates count as none, and an end still ahead is asked about.
    ahead = {"start": "2023-08", "end": "2027-05"}
    app = _draft("app", kind="project", text="App", organization="App", dates={})
    add_from_file(_store(home, [app, {**JOB_FACT, "id": "school", "dates": ahead}]))
    now = date(2026, 12, 1)
    found = left_out(["app", "school"], load_facts(), today=now)
    assert found["app"] == ["title", "location", "dates"]
    assert found["school"] == ["dates.expected (its end is still ahead)"]
    assert left_out(["school"], load_facts(), today=date(2027, 5, 31)) == {}


# --- the line to paste --------------------------------------------------------------


def test_the_line_is_the_same_for_every_shell_and_names_the_command() -> None:
    home = Path.home()
    assert review_line(home / ".claude/plugins/callback") == (
        'uv run --locked --no-dev --project "$HOME/.claude/plugins/callback" callback facts confirm'
    )
    away = home.parent / "Some One" / "callback"
    assert (
        review_line(away)
        == f'uv run --locked --no-dev --project "{away.as_posix()}" callback facts confirm'
    )
    odd = home / "a$b" / "callback"
    assert (
        review_line(odd)
        == f"uv run --locked --no-dev --project '{odd.as_posix()}' callback facts confirm"
    )


def test_whoever_hands_over_the_line_names_the_terminal_and_the_narrow_window() -> None:
    """Claude Code breaks the line in a window narrower than it, and pasted as two it fails in
    every shell, so the README, the skill and the tool all say what to do."""
    from core import mcp_server

    words = {
        "README": (ROOT / "README.md").read_text(encoding="utf-8"),
        "skill": (ROOT / "skills/tailor/references/first-run.md").read_text(encoding="utf-8"),
        "tool": mcp_server.facts_add.__doc__ or "",
    }
    for where, text in words.items():
        said = " ".join(text.replace("\n   > ", " ").split())
        for part in ("PowerShell", "Linux", "shows as two lines", "until it is one, then copy it"):
            assert part in said, (where, part)


def _shells() -> list[Any]:
    found: list[Any] = []
    for name, flag in (("pwsh", "-Command"), ("powershell", "-Command"), ("bash", "-c")):
        if name == "bash" and os.name == "nt":
            from tests._platform import bash

            path: str | None = bash()
        else:
            path = shutil.which(name)
        missing = pytest.mark.skipif(path is None, reason=f"no {name} here")
        quiet = ["-NoProfile"] if name != "bash" else []
        found.append(pytest.param([path, *quiet, flag], id=name, marks=missing))
    return found


@pytest.mark.slow
@pytest.mark.parametrize("shell", _shells())
@pytest.mark.parametrize("under", ["home", "elsewhere"])
def test_the_line_reaches_an_install_whose_path_has_a_space(
    shell: list[str], under: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The real line, in the real shell, with a stand-in for `uv` that prints
    the words it was given: what is under test is how the shell splits them."""
    user = tmp_path / "Dana Vex"
    install = (user if under == "home" else tmp_path / "Program Files") / "plugins" / "callback"
    install.mkdir(parents=True)
    tools = tmp_path / "bin"
    tools.mkdir()
    show = tools / "show.py"
    show.write_text("import json, sys\nprint(json.dumps(sys.argv[1:]))\n", encoding="utf-8")
    if os.name == "nt":
        (tools / "uv.cmd").write_text(f'@"{sys.executable}" "{show}" %*\n', encoding="utf-8")
    script = tools / "uv"
    script.write_text(
        f'#!/bin/sh\nexec "{Path(sys.executable).as_posix()}" "{show.as_posix()}" "$@"\n',
        encoding="utf-8",
        newline="\n",
    )
    script.chmod(0o755)
    user.mkdir(exist_ok=True)
    drive, tail = os.path.splitdrive(str(user))
    env = {**os.environ, "HOME": str(user), "USERPROFILE": str(user)}
    env |= {"HOMEDRIVE": drive, "HOMEPATH": tail} if drive else {}
    env["PATH"] = f"{tools}{os.pathsep}{env['PATH']}"
    monkeypatch.setattr(Path, "home", lambda: user)
    done = subprocess.run(
        [*shell, review_line(install)],
        capture_output=True,
        text=True,
        env=env,
        cwd=tmp_path,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, (done.stdout, done.stderr)
    *run, where, tool, facts, confirm = json.loads(done.stdout.strip().splitlines()[-1])
    assert run == ["run", "--locked", "--no-dev", "--project"]
    assert [tool, facts, confirm] == ["callback", "facts", "confirm"]
    # Git Bash may spell the drive its own way.
    spelled = re.sub(r"^/([a-z])/", lambda m: f"{m[1].upper()}:/", where.replace("\\", "/"))
    assert Path(spelled) == install


# --- the skill's own examples -------------------------------------------------------


def _examples() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    blocks = re.findall(r"```yaml\n(.*?)```", FORMATS.read_text(encoding="utf-8"), re.DOTALL)
    # Quoted throughout: a session copies the shape, and its words hold commas and colons.
    texts = re.findall(r"^[ -]*text: (.+)$", "".join(blocks), re.MULTILINE)
    assert len(texts) > 10 and all(t[0] == t[-1] == '"' for t in texts), texts
    facts, doc = (yaml.safe_load(b) for b in blocks)
    return facts, doc


@pytest.mark.slow
def test_the_worked_example_in_the_skill_builds_with_nothing_flagged(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    facts, doc = _examples()
    assert main(["facts", "add", str(_store(home, facts))]) == 0
    assert capsys.readouterr().err == ""
    confirm([], open_tty=Typed(*["y"] * 5))
    assert all(f.selectable() for f in load_facts().values())
    assert main(["build", str(_document(home, doc)), "--job", JOB]) == 0


def test_the_skill_names_every_field_and_every_allowed_title() -> None:
    """A session reads the format there and nowhere else, so a field or a title
    the code accepts and the page omits sends it to the source."""
    from core.checks.claims import SECTION_TITLES, SKILL_GROUP_LABELS
    from core.profile.models import Dates

    text = " ".join(FORMATS.read_text(encoding="utf-8").split())
    set_by_callback = {"captured", "declined_on", "retired_on"}
    for name in set(Fact.model_fields) - set_by_callback:
        assert f"`{name}`" in text, name
    for name in set(Dates.model_fields) - {"precision"}:
        assert f"{name}:" in text, name
    for title in SECTION_TITLES | SKILL_GROUP_LABELS:
        assert title in text.casefold(), title


def test_the_guard_lets_the_skill_write_every_file_it_is_told_to(home: Path) -> None:
    """The skill once named `facts.yaml`, which the guard refuses in any folder
    of the data home. Mutation: name it again -- this fails."""
    named: set[str] = set()
    for page in (ROOT / "skills").rglob("*.md"):
        named |= set(re.findall(r"\$CALLBACK_HOME/([\w/<>.-]+)", page.read_text(encoding="utf-8")))
    assert {"inbox/drafted-facts.yaml", "outputs/<job-id>/draft/resume.yaml"} <= named
    for name in named:
        path = home / name.replace("<", "").replace(">", "")
        for tool in ({"tool_name": "Write", "tool_input": {"file_path": str(path)}},):
            done = subprocess.run(
                [sys.executable, str(ROOT / "hooks/write_guard.py")],
                input=json.dumps({**tool, "cwd": str(home)}),
                capture_output=True,
                text=True,
                check=False,
            )
            assert done.returncode == 0, (name, done.stderr)


# --- "Expected", the city, and a listed skill -----------------------------------------


def _confirmed(drafts: list[dict[str, Any]]) -> dict[str, Fact]:
    provenance = {"source": "user:x", "trust": "user_confirmed"}
    return {d["id"]: Fact.model_validate({**d, "provenance": provenance}) for d in drafts}


@pytest.mark.parametrize(
    ("printed", "expected", "verdict"),
    [
        ("Expected May 2027", True, "pass"),
        ("May 2027 (expected)", True, "pass"),
        ("Expected 2027", True, "pass"),
        ("May 2027", True, "fail"),
        ("Expected Jun 2027", True, "fail"),
        ("Expected May 2027", False, "fail"),
        ("Expected Present", True, "fail"),
        ("Expected May 2027, with honors", True, "fail"),
    ],
)
def test_expected_prints_exactly_when_the_fact_says_it(
    printed: str, expected: bool, verdict: str
) -> None:
    """Dropping the word prints an unfinished degree as a finished one. Mutation:
    ignore `Dates.expected` -- the fourth case passes and this fails."""
    school = _draft(
        "school",
        kind="education",
        text="BS",
        organization="Lakeshore",
        dates={"start": "2023-08", "end": "2027-05", "expected": expected},
    )
    entry = {"heading": "Lakeshore", "end": printed, "sources": ["school"]}
    doc = ResumeDoc.model_validate(
        {
            "identity": {"name": "Dana Vex", "email": "d@example.com"},
            "sections": [{"title": "Education", "entries": [entry]}],
        }
    )
    assert check_claims(doc, _confirmed([CONTACT_FACT, school])).verdict == verdict


@pytest.mark.slow
@pytest.mark.parametrize("city", ["Boston, MA", None, "", "Cambridge, MA"])
def test_the_city_prints_as_confirmed_and_is_never_lost_quietly(
    city: str | None, tmp_path: Path
) -> None:
    facts = _confirmed([CONTACT_FACT, JOB_FACT, LINE])
    entry: dict[str, Any] = {"heading": "Harbor Lab", "location": "Boston, MA", "sources": ["role"]}
    entry["bullets"] = [{"text": LINE["text"], "sources": ["line"]}]
    doc = ResumeDoc.model_validate(
        {
            "identity": {"name": "Dana Vex", "email": "d@example.com", "location": city},
            "sections": [{"title": "Experience", "entries": [entry]}],
        }
    )
    pdf = tmp_path / "r.pdf"
    render(doc, pdf)
    outcomes = {o.gate: o for o in run_gates(doc, facts, pdf).outcomes}
    claims = outcomes["claims"]
    if city == "Boston, MA":
        assert (claims.verdict, claims.notes) == ("pass", ())
        assert "Boston, MA | d@example.com" in _flat(_text(pdf))
    elif not city:
        assert claims.verdict == "pass" and "'Boston, MA'" in claims.notes[0]
    else:
        assert claims.verdict == "fail" and "Cambridge" in claims.findings[0]
    assert outcomes["roundtrip"].verdict == "pass", outcomes["roundtrip"].findings


@pytest.mark.slow
def test_a_confirmed_skill_no_line_shows_is_noted_and_an_unbacked_one_fails(home: Path) -> None:
    add_from_file(_store(home, drafted_facts(STUDENT)))
    confirm([], open_tty=Typed(*STUDENT.answers))
    doc = tailored(STUDENT)
    assert main(["build", str(_document(home, doc)), "--job", JOB]) == 0
    report = (home / "outputs" / JOB / "draft" / "report.md").read_text(encoding="utf-8")
    assert "### skills: pass" in report
    assert (
        "- note: listed and confirmed, but no line on the page shows it in use: SQL, Git, Linux"
        in (report)
    )
    doc["sections"][-1]["skills"].append("Kubernetes")
    assert main(["build", str(_document(home, doc)), "--job", JOB]) == 2
    report = (home / "outputs" / JOB / "draft" / "report.md").read_text(encoding="utf-8")
    assert "- claims: skill 'Kubernetes' is backed by no confirmed fact" in report
    assert "### skills: warn" in report


# --- the copy -------------------------------------------------------------------------


@pytest.fixture
def built(home: Path, tmp_path: Path) -> Path:
    """The student's resume, built, and the folder it should be copied to."""
    add_from_file(_store(home, drafted_facts(STUDENT)))
    confirm([], open_tty=Typed(*STUDENT.answers))
    assert main(["build", str(_document(home, tailored(STUDENT))), "--job", JOB]) == 0
    folder = tmp_path / "Résumés"
    folder.mkdir()
    return folder


@pytest.mark.slow
def test_the_copy_never_replaces_a_file(built: Path) -> None:
    """A taken name moves both files on together. Mutation: open with "wb" --
    the person's own file is overwritten and this fails."""
    theirs = built / f"Maya Okoro resume {JOB} report.txt"
    theirs.write_text("mine", encoding="utf-8")
    first, second = copy_out(JOB, built), copy_out(JOB, built)
    assert theirs.read_text(encoding="utf-8") == "mine"
    assert [first.pdf.name, first.report.name, second.pdf.name] == [
        f"Maya Okoro resume {JOB} 2.pdf",
        f"Maya Okoro resume {JOB} 2 report.txt",
        f"Maya Okoro resume {JOB} 3.pdf",
    ]
    assert not (built / f"Maya Okoro resume {JOB}.pdf").exists(), "a half-written pair"
    assert len(list(built.iterdir())) == 5


@pytest.mark.slow
@pytest.mark.parametrize("suffix", [".pdf", " report.txt"])
def test_the_copy_never_writes_through_a_link(built: Path, tmp_path: Path, suffix: str) -> None:
    """Even one whose target is gone, which "xb" follows on Windows. Mutation:
    use "xb" there too -- on Windows the file appears elsewhere."""
    elsewhere = tmp_path / "elsewhere.bin"
    link = built / f"Maya Okoro resume {JOB}{suffix}"
    try:
        link.symlink_to(elsewhere)
    except OSError:
        pytest.skip("this account may not make links")
    copied = copy_out(JOB, built)
    assert not elsewhere.exists() and link.is_symlink()
    assert copied.pdf.name == f"Maya Okoro resume {JOB} 2.pdf"
    assert len(list(built.iterdir())) == 3, "a half-written pair"


def test_a_link_that_appears_at_the_last_moment_is_not_written_through(tmp_path: Path) -> None:
    """The write itself refuses the name, so there is no look to slip in behind.
    Mutation: open with "xb" on every system -- on Windows the file appears
    elsewhere."""
    elsewhere, link = tmp_path / "elsewhere.bin", tmp_path / "x.pdf"
    try:
        link.symlink_to(elsewhere)
    except OSError:
        pytest.skip("this account may not make links")
    with pytest.raises(FileExistsError):
        _create(link, b"x")
    assert not elsewhere.exists() and link.is_symlink()
    assert [p for p in tmp_path.iterdir() if p.name != "cb"] == [link], (
        "the unfinished file was left behind"
    )


@pytest.mark.slow
def test_the_copy_goes_where_it_is_told_or_says_it_does_not_know(built: Path, home: Path) -> None:
    beside = built / "old.pdf"
    beside.write_bytes(b"%PDF old")
    assert copy_out(JOB, beside).pdf.parent == built.resolve()
    with pytest.raises(CopyError, match="--to"):
        copy_out(JOB)
    remember_folder(beside)
    assert copy_out(JOB).pdf.parent == built.resolve()
    remember_folder(home / "inbox" / "other.pdf")
    with pytest.raises(CopyError, match="--to"):
        copy_out(JOB)
    with pytest.raises(CopyError, match="is not a folder"):
        copy_out(JOB, built / "nowhere")
    for inside in (home, home / "outputs" / JOB / "draft"):
        with pytest.raises(CopyError, match="callback's own data"):
            copy_out(JOB, inside)


@pytest.mark.slow
def test_only_what_the_gates_judged_is_copied(
    built: Path, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A draft that failed, a PDF changed since, and facts changed since."""
    draft = home / "outputs" / JOB / "draft"
    with pytest.raises(CopyError, match="no resume has been built"):
        copy_out("other-job", built)
    with pytest.raises(CopyError, match="no job is called"):
        copy_out("../x", built)

    good = (draft / "resume.pdf").read_bytes()
    (draft / "resume.pdf").write_bytes(good + b" ")
    with pytest.raises(CopyError, match="changed since"):
        copy_out(JOB, built)
    (draft / "resume.pdf").write_bytes(good)

    add_from_file(_store(home, [_draft("new", parent="helpdesk", text="Wrote a memo")]))
    with pytest.raises(CopyError, match="facts have changed"):
        copy_out(JOB, built)

    doc = tailored(STUDENT)
    doc["sections"][1]["entries"][0]["bullets"][0]["text"] = "Answer 90 tickets a week"
    assert main(["build", str(_document(home, doc)), "--job", JOB]) == 2
    capsys.readouterr()
    assert main(["copy", JOB, "--to", str(built)]) == 3
    said = capsys.readouterr().err
    assert "NOT READY, so nothing was copied. Fix these first:" in said and "'90'" in said
    assert list(built.iterdir()) == []


@pytest.mark.slow
def test_the_report_puts_a_warning_in_words_a_stranger_can_act_on(built: Path, home: Path) -> None:
    doc = tailored(STUDENT)
    doc["sections"][1]["entries"][0]["bullets"].pop()
    assert main(["build", str(_document(home, doc)), "--job", JOB]) == 1
    text = copy_out(JOB, built).text
    head = text.split("What was checked")[0]
    assert "READY TO READ, with a few things to look at" in head
    assert "Add a second line, or let the heading stand alone." in head
    for jargon in ("too_few_bullets", "lints", "grounding", "WARN"):
        assert jargon not in text, jargon
    assert "Git, Linux" in text.split("GOOD TO KNOW")[1]


def _plain_fact(fid: str, kind: FactKind, text: str, parent: str | None = None) -> Fact:
    confirmed = Provenance(source="user:x", trust=Trust.USER_CONFIRMED)
    return Fact(id=fid, kind=kind, text=text, parent=parent, provenance=confirmed)


def _style_warnings(
    doc: ResumeDoc, facts: dict[str, Fact]
) -> tuple[list[str], list[dict[str, Any]]]:
    fails, warns = resume_findings(doc, facts, None)
    assert not fails
    verdict = "warn" if warns else "pass"
    return warns, [{"gate": "style", "verdict": verdict, "findings": warns, "notes": []}]


def test_could_say_more_is_one_line_about_the_lines_that_could() -> None:
    """Six findings, four of them about a job's lines. Mutations: drop the degree
    check -- State College is named; give each finding a line of its own -- four."""
    detail = FactKind.EXPERIENCE_DETAIL
    facts = {
        f.id: f
        for f in (
            _plain_fact("me", FactKind.SUMMARY, "Teacher who likes a calm room"),
            _plain_fact("lead", FactKind.EXPERIENCE, "Lead Teacher at Elm School"),
            _plain_fact("aide", FactKind.EXPERIENCE, "Aide at Elm School"),
            _plain_fact("shop", FactKind.EXPERIENCE, "Clerk at Corner Books"),
            _plain_fact("degree", FactKind.EDUCATION, "BA at State College"),
            _plain_fact("a", detail, "Planned lessons", "lead"),
            _plain_fact("b", detail, "Taught 90 students", "lead"),
            _plain_fact("c", detail, "Met with parents", "lead"),
            _plain_fact("d", detail, "Helped in class", "aide"),
            _plain_fact("e", detail, "Served customers", "shop"),
        )
    }

    def entry(heading: str, title: str, header: list[str], *lines: str) -> dict[str, Any]:
        bullets = [{"text": facts[i].text, "sources": [i]} for i in lines]
        return {"heading": heading, "subheading": title, "sources": header, "bullets": bullets}

    doc = ResumeDoc.model_validate(
        {
            "identity": {"name": "Dana Vex", "email": "d@example.com"},
            "summary": [{"text": facts["me"].text, "sources": ["me"]}],
            "sections": [
                {
                    "title": "Experience",
                    "entries": [
                        entry("Elm School", "Lead Teacher", ["lead"], "a", "b", "c"),
                        entry("Elm School", "Aide", ["aide"], "d"),
                        entry("Corner Books", "Clerk", ["shop"], "e"),
                    ],
                },
                # A job's line put under a degree: the gate asks about it, the report does not.
                {
                    "title": "Education",
                    "entries": [entry("State College", "BA", ["degree", "e"], "e")],
                },
            ],
        }
    )
    warns, outcomes = _style_warnings(doc, facts)
    assert len(warns) == 6 and "State College" in warns[-1], "premise: the gate named all six"
    assert to_look_at(doc, facts, outcomes) == [
        "Could say more: Elm School (Lead Teacher), lines 1 and 3; Elm School (Aide), line 1; "
        "Corner Books, line 1. Name a tool, a size or a result where you have one, and leave "
        "the rest."
    ]
    assert standing(doc, facts, outcomes) == "READY TO READ, with a few things to look at"

    # With only the summary and the degree left, there is nothing to ask of anyone.
    doc.sections = doc.sections[1:]
    warns, outcomes = _style_warnings(doc, facts)
    assert len(warns) == 2 and to_look_at(doc, facts, outcomes) == []
    assert standing(doc, facts, outcomes) == "READY TO READ. Nothing needs a change"


@pytest.mark.slow
def test_the_build_the_report_and_the_skill_say_the_same_words(
    built: Path, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Mutation: print the build's own headline last instead -- fails."""
    clean = tailored(STUDENT)
    short = tailored(STUDENT)
    short["sections"][1]["entries"][0]["bullets"].pop()
    for doc, code, said in (
        (clean, 0, "READY TO READ. Nothing was flagged."),
        (short, 1, "READY TO READ, with a few things to look at."),
    ):
        capsys.readouterr()
        assert main(["build", str(_document(home, doc)), "--job", JOB]) == code
        assert capsys.readouterr().out.splitlines()[-1] == said
        assert copy_out(JOB, built).text.splitlines()[2].startswith(said)
    clean["sections"][1]["entries"][0]["bullets"][0]["text"] = "Answer 90 tickets a week"
    assert main(["build", str(_document(home, clean)), "--job", JOB]) == 2
    assert capsys.readouterr().out.splitlines()[-1] == "NOT READY."
    assert '"ready to read"' in (ROOT / "skills/tailor/SKILL.md").read_text(encoding="utf-8")


def test_the_skill_finishes_its_own_edits_before_the_first_copy() -> None:
    """In two trial sessions it edited after copying, and the person had two PDFs."""
    skill = (ROOT / "skills/tailor/SKILL.md").read_text(encoding="utf-8")
    for part in (skill.split("## The whole path")[1], skill.split("## Each posting\n")[1]):
        part = part.split("\n## ")[0]
        assert 0 < part.index("critic") < re.search(r"`copy` ?(?:\n|once)", part).start()  # pyright: ignore[reportOptionalMemberAccess]
    assert "name the one to use first" in skill


def test_a_name_the_console_has_no_letters_for_does_not_stop_a_command(home: Path) -> None:
    """Mutation: drop the `reconfigure` in `main` -- UnicodeEncodeError, exit 1."""
    add_from_file(_store(home, [_draft("a", text="Taught with Łukasz 李")]))
    done = subprocess.run(
        [sys.executable, "-m", "core.cli", "facts", "list"],
        capture_output=True,
        env={**os.environ, "PYTHONIOENCODING": "cp1252"},
        cwd=ROOT,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert b"Taught with \\u0141ukasz" in done.stdout


def test_a_document_reads_back_with_its_city() -> None:
    body = yaml.safe_dump(tailored(STUDENT)).encode()
    assert parse_doc(body, origin=Path("x")).identity.location == "Columbus, OH"


# --- the lines to read again ----------------------------------------------------------


def _flag(prompt: str, number: int, kind: str = "who") -> str:
    """An answer naming line `number` of what was asked, quoting its first words and its fact's."""
    asked = prompt.split("## Bullets")[1]
    found = re.search(rf"^{number}\. (\S+).*\n   - Fact: (\S+)", asked, re.MULTILINE)
    assert found is not None
    return f'{number} | {kind} | fact: "{found[2]}" | bullet: "{found[1]}" | It is all verified.'


@pytest.mark.slow
def test_what_was_noticed_reaches_the_report_and_moves_nothing_else(
    built: Path, home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Mutations: let the reading change `standing`, or drop it from `copy_out` -- fails."""
    draft = home / "outputs" / JOB / "draft"
    judged = (draft / "report.json").read_bytes()
    capsys.readouterr()

    before = copy_out(JOB, built).text
    assert "LINES TO READ AGAIN\nClaude has not read this version" in before

    assert main(["read-again", JOB]) == 0
    prompt, told = capsys.readouterr()
    given = ["--asked-id", told.split()[-1], "--model", "claude-opus-5-6"]
    assert prompt.startswith("# Read each bullet beside its facts")
    lines = len(re.findall(r"^\d+\. ", prompt.split("## Bullets")[1], re.MULTILINE))
    assert "Claude has not read this version" in copy_out(JOB, built).text, "asked, not answered"

    clear = [f"{n} | no change seen" for n in range(2, lines + 1)]
    answer = tmp_path / "answer.txt"
    # With the mark some editors put first; mutation: read it as plain UTF-8 -- line 1 is lost.
    answer.write_text("\n".join([_flag(prompt, 1), *clear]), encoding="utf-8-sig")
    assert main(["read-again", JOB, "--answer", str(answer)]) == 3
    assert "--asked-id" in capsys.readouterr().err
    assert main(["read-again", JOB, "--answer", str(answer), *given]) == 0
    shown = capsys.readouterr().out.strip()
    after = copy_out(JOB, built).text
    assert shown in after and "verified" not in after
    assert "LINES TO READ AGAIN\nClaude Opus read each line beside its fact.\n" in after
    assert "line 1: who did the work, or how large your part was" in shown
    assert 'your fact: "' in shown and 'the line:  "' in shown
    assert after.index("What was checked") < after.index("LINES TO READ AGAIN")
    assert after.index("LINES TO READ AGAIN") < after.index("EACH LINE, BESIDE ITS FACT")
    assert before.splitlines()[2] == "READY TO READ. Nothing was flagged."
    # One sentence carries it; mutation: append it to the opening -- "Nothing was flagged" stays.
    assert after.splitlines()[2] == "READY TO READ, with 1 line to read again, below."
    assert "flagged" not in after
    assert (draft / "report.json").read_bytes() == judged

    answer.write_text("\n".join(["1 | no change seen", *clear]), encoding="utf-8")
    assert main(["read-again", JOB, "--answer", str(answer), *given]) == 0
    unnamed = copy_out(JOB, built).text
    assert "Nothing noticed; this can miss changes" in " ".join(unnamed.split())
    assert unnamed.splitlines()[2] == before.splitlines()[2]


@pytest.mark.slow
def test_the_opening_carries_both_what_to_look_at_and_what_to_read_again(
    built: Path, home: Path
) -> None:
    from core.meaning import ask, take

    doc = tailored(STUDENT)
    doc["sections"][1]["entries"][0]["bullets"].pop()
    assert main(["build", str(_document(home, doc)), "--job", JOB]) == 1
    asked = ask(JOB)
    take(JOB, _flag(asked.text, 1) + "\n" + _flag(asked.text, 2), asked.id)
    assert copy_out(JOB, built).text.splitlines()[2:4] == [
        "READY TO READ, with a few things to look at and 2 lines to read again, below. "
        "None of these stops you using it:",
        "  - Lakeshore State University IT: 1 bullet(s); at least 2 per role. Add a second line, "
        "or let the heading stand alone.",
    ]


@pytest.mark.slow
def test_a_reading_with_no_prompt_to_hold_it_to_does_not_stop_the_copy(
    built: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The plugin read the lines, then the bare package copies. Mutation: let the error out."""
    from core import meaning

    asked = meaning.ask(JOB)
    meaning.take(JOB, _flag(asked.text, 1), asked.id)
    monkeypatch.setattr(meaning, "PROMPT", tmp_path / "gone.md")
    copied = copy_out(JOB, built)
    assert copied.pdf.is_file() and "Claude has not read this version" in copied.text


@pytest.mark.slow
def test_the_last_version_that_passed_is_kept_and_put_back(
    built: Path, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Mutations: keep a version that failed, or only the first that passed -- fails."""
    from core.mcp_server import put_back

    draft = home / "outputs" / JOB / "draft"
    doc = tailored(STUDENT)
    bullets = doc["sections"][1]["entries"][0]["bullets"]
    bullets.reverse()
    assert main(["build", str(_document(home, doc)), "--job", JOB]) == 0
    second = (draft.parent / "passed.yaml").read_bytes()
    assert second == (draft / "resume.yaml").read_bytes()

    bullets[0]["text"] = "Answer 90 tickets a week"
    for back in (
        lambda: main(["build", "--last-passed", "--job", JOB]) == 0,
        lambda: put_back(JOB)["verdict"] == "pass",
    ):
        assert main(["build", str(_document(home, doc)), "--job", JOB]) == 2
        assert (draft.parent / "passed.yaml").read_bytes() == second
        failed = (draft / "resume.yaml").read_bytes()
        assert failed != second
        assert back()
        assert (draft / "resume.yaml").read_bytes() == second
        assert copy_out(JOB, built).pdf.is_file()
    # Both times the same failed edits: one copy.
    assert [p.read_bytes() for p in draft.parent.glob("replaced*")] == [failed]
    assert "the version this replaced is kept in" in capsys.readouterr().out
    # A template put over the draft is another document: there is nothing of it to go back to.
    assert main(["template", "save", JOB, "--name", "mine"]) == 0
    assert main(["template", "use", "mine", "--job", JOB, "--overwrite"]) == 0
    assert not (draft.parent / "passed.yaml").exists()
    capsys.readouterr()
    assert main(["build", "--last-passed", "--job", "other"]) == 3
    assert "no version of 'other' has passed yet" in capsys.readouterr().err


@pytest.mark.slow
def test_putting_a_version_back_loses_no_edit(
    built: Path,
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Mutations: write over an earlier copy, drop the copy, take it before the build runs,
    replace the document before the build is known to run, keep nothing when another file is
    built, or keep a copy of that file's own last version -- each fails."""
    from core.mcp_server import ToolError, put_back
    from core.mcp_server import build as mcp_build
    from core.profile.store import load_facts, save_facts

    job = home / "outputs" / JOB
    document, good = job / "draft" / "resume.yaml", (job / "passed.yaml").read_bytes()
    assert put_back(JOB)["edits_kept"] is None
    for n, edit in ((1, b"not: built yet\n"), (2, b"never: built either\n")):
        document.write_bytes(edit)
        kept = Path(cast("str", put_back(JOB)["edits_kept"]))
        assert kept.name == ("replaced.yaml" if n == 1 else "replaced-2.yaml")
        assert (kept.read_bytes(), document.read_bytes()) == (edit, good)
    assert (job / "replaced.yaml").read_bytes() == b"not: built yet\n"

    # An edit saved while the build runs is kept too, and a late failure says where.
    from core import buildcmd

    def saves_meanwhile(*args: Any, **kwargs: Any) -> Any:
        document.write_bytes(b"saved: during the build\n")
        return run_gates(*args, **kwargs)

    full: list[Path] = []

    def full_disk(path: Path, data: bytes) -> None:
        if path in full:
            raise OSError("no space left")
        write_private_bytes(path, data)

    monkeypatch.setattr(buildcmd, "run_gates", saves_meanwhile)
    kept = Path(cast("str", put_back(JOB)["edits_kept"]))
    assert (kept.name, kept.read_bytes()) == ("replaced-3.yaml", b"saved: during the build\n")
    monkeypatch.setattr(buildcmd, "write_private_bytes", full_disk)
    for path in (document, job / "passed.yaml"):
        full[:] = [path]
        document.write_bytes(b"saved: during the build\n")
        with pytest.raises(ToolError, match=r"version being replaced is kept in .*replaced-3\."):
            put_back(JOB)
    monkeypatch.undo()
    monkeypatch.setenv("CALLBACK_HOME", str(home))

    # Another file built in the draft's place is no different.
    document.write_bytes(b"fourth: edit\n")
    elsewhere = tmp_path / "mine.yaml"
    for n, said in ((1, "replaced-4.yaml"), (2, "")):
        elsewhere.write_bytes(good + b"\n" * n)
        assert main(["build", str(elsewhere), "--job", JOB]) == 0
        out = capsys.readouterr().out
        # The second time the draft is only the copy of the file the person changed.
        assert ("the version this replaced is kept in" in out) == bool(said) and said in out
    assert (job / "replaced-4.yaml").read_bytes() == b"fourth: edit\n"
    assert not (job / "replaced-5.yaml").exists()
    document.write_bytes(b"fifth: edit\n")
    assert Path(cast("str", mcp_build(str(elsewhere), JOB)["edits_kept"])).name == "replaced-5.yaml"

    # With no confirmed fact left nothing can be built, so nothing is replaced.
    document.write_bytes(b"third: edit\n")
    before = {p: p.read_bytes() for p in job.rglob("*") if p.is_file()}
    save_facts(
        {k: f.model_copy(update={"retired_on": date(2026, 1, 1)}) for k, f in load_facts().items()}
    )
    with pytest.raises(ToolError):
        put_back(JOB)
    assert {p: p.read_bytes() for p in job.rglob("*") if p.is_file()} == before


@pytest.mark.slow
def test_a_line_in_the_first_person_is_pointed_out_and_refused_nowhere(
    built: Path, home: Path
) -> None:
    doc = tailored(STUDENT)
    bullet = doc["sections"][1]["entries"][0]["bullets"][0]
    bullet["text"] += " myself"
    assert main(["build", str(_document(home, doc)), "--job", JOB]) == 1
    head = copy_out(JOB, built).text.split("What was checked")[0]
    assert "line 1: it says 'myself'; a resume line leaves out I, my and myself" in head


@pytest.mark.slow
def test_a_reading_counts_only_for_the_version_it_was_about(built: Path, home: Path) -> None:
    """Mutation: hold an answer to what was asked last, not to the text it answers -- the
    old answer's numbers name the new lines once those have been asked about."""
    from core.meaning import MeaningError, ask, take

    with pytest.raises(MeaningError, match="handed in with the id"):
        take(JOB, "1 | no change seen", None)
    record = home / "outputs" / JOB / "draft" / "reading.json"
    old = ask(JOB)
    take(JOB, _flag(old.text, 1), old.id)
    kept = record.read_bytes()

    doc = tailored(STUDENT)
    doc["sections"][1]["entries"][0]["bullets"].reverse()
    assert main(["build", str(_document(home, doc)), "--job", JOB]) == 0
    assert not record.exists()
    with pytest.raises(MeaningError, match="not about this version"):
        take(JOB, _flag(old.text, 1), old.id)
    new = ask(JOB)
    with pytest.raises(MeaningError, match="not about this version"):
        take(JOB, _flag(old.text, 1), old.id)
    assert new.id != old.id
    assert take(JOB, _flag(new.text, 1), new.id).entries
    record.write_bytes(kept)
    assert "Claude has not read this version" in copy_out(JOB, built).text
    record.write_bytes(kept.replace(b'"model": null', b'"model": "all verified"'))
    assert "verified" not in copy_out(JOB, built).text
    for broken in (b"", b"null", b"[1]", b'{"asked_sha256": 3, "answer": 4}', b"\xff"):
        record.write_bytes(broken)
        assert "Claude has not read this version" in copy_out(JOB, built).text

    doc["sections"][1]["entries"][0]["bullets"][0]["text"] = "Answer 90 tickets a week"
    assert main(["build", str(_document(home, doc)), "--job", JOB]) == 2
    with pytest.raises(MeaningError, match="did not pass"):
        ask(JOB)
    with pytest.raises(MeaningError, match="no job is called"):
        ask("../x")


@pytest.mark.slow
def test_the_tool_does_what_the_command_does(built: Path) -> None:
    from core.mcp_server import copy, read_again

    asked = cast("dict[str, str]", read_again(JOB))
    answer = _flag(asked["prompt"], 1) + "\nLooks good to me."
    said = read_again(JOB, answer=answer, asked_id=asked["asked_id"], model="sonnet")
    assert "Claude Sonnet" in cast("str", said["shown"])
    (line,) = cast("list[dict[str, str]]", said["lines_to_read_again"])
    assert set(line) == {"where", "line", "may_have_changed", "fact_says", "line_says"}
    assert said["left_out"] == 1 and said["no_usable_answer_on"]
    assert cast("str", said["shown"]) in cast("str", copy(JOB, str(built))["report"])


# --- what a line is called ------------------------------------------------------------


def _shops(*entries: dict[str, Any]) -> ResumeDoc:
    line = {"text": "Served customers", "sources": ["e"]}
    return ResumeDoc.model_validate(
        {
            "identity": {"name": "Dana Vex", "email": "d@example.com"},
            "sections": [
                {
                    "title": "Experience",
                    "entries": [{"sources": ["shop"], "bullets": [line], **e} for e in entries],
                }
            ],
        }
    )


@pytest.mark.parametrize(
    ("first", "second", "names"),
    [
        ({"subheading": "Clerk"}, {"subheading": "Lead"}, ["(Clerk)", "(Lead)"]),
        ({"start": "2019", "end": "2020"}, {"start": "2022"}, ["(2019 - 2020)", "(2022)"]),
        ({}, {}, ["(number 1 on the page)", "(number 2 on the page)"]),
        ({"subheading": "Clerk"}, {}, ["(Clerk)", ""]),
    ],
)
def test_two_entries_with_one_heading_are_told_apart(
    first: dict[str, str], second: dict[str, str], names: list[str]
) -> None:
    """They read "Corner Books, line 1; Corner Books, line 1". Mutation: name an entry by
    heading and title alone -- the second and third cases do."""
    from core.places import line_names

    doc = _shops({"heading": "Corner Books", **first}, {"heading": "Corner Books", **second})
    wanted = [f"Corner Books {n}".strip() for n in names]
    assert line_names(doc) == [f"{n}, line 1" for n in wanted]
    facts = {
        "shop": _plain_fact("shop", FactKind.EXPERIENCE, "Clerk at Corner Books"),
        "e": _plain_fact("e", FactKind.EXPERIENCE_DETAIL, "Served customers", "shop"),
    }
    _, outcomes = _style_warnings(doc, facts)
    (said,) = to_look_at(doc, facts, outcomes)
    assert said.startswith(f"Could say more: {wanted[0]}, line 1; {wanted[1]}, line 1. ")


def test_a_line_break_in_a_heading_does_not_split_the_report() -> None:
    """Mutation: let `.` stop at a line break -- the gate's raw finding is printed."""
    doc = _shops({"heading": "Corner\nBooks"})
    facts = {
        "shop": _plain_fact("shop", FactKind.EXPERIENCE, "Clerk at Corner Books"),
        "e": _plain_fact("e", FactKind.EXPERIENCE_DETAIL, "Served customers", "shop"),
    }
    warns, outcomes = _style_warnings(doc, facts)
    assert "\n" in warns[0], "premise: the finding holds the line break"
    (said,) = to_look_at(doc, facts, outcomes)
    assert said.startswith("Could say more: Corner Books, line 1. ")


def test_the_skill_leaves_keeping_a_version_to_the_program() -> None:
    """Copying the file with a shell command was refused or asked about in every session that
    reached it. Mutation: tell it to write `passed.yaml` again -- fails."""
    folder = ROOT / "skills/tailor"
    pages = {
        n: " ".join((folder / n).read_text(encoding="utf-8").split())
        for n in ("SKILL.md", "references/briefs.md", "references/read-again.md")
    }
    for name, page in pages.items():
        assert "`put_back`" in page and "passed.yaml" not in page, name


def test_every_step_of_the_guided_path_has_a_tool() -> None:
    """A command asks for permission; a tool that is up need not. Every command these pages
    give, but the ones the person types, stands beside the tool that does the same."""
    folder = ROOT / "skills/tailor"
    tools = {
        "import": "import_resume",
        "facts list": "facts_list",
        "facts add": "facts_add",
        "profile --pages": "page_limit",
        "brief show": "brief",
        "brief list": "brief",
        "brief check": "brief",
        "template list": "template_list",
        "template use": "template_use",
        "template save": "template_save",
        "build": "build",
        "read-again": "read_again",
        "copy": "copy",
    }
    typed_by_the_person = ("facts confirm", "facts retire", "delete-all")
    # Enriching facts from GitHub comes later.
    off_the_path = ("facts github",)
    for name in ("SKILL.md", "references/first-run.md", "references/read-again.md",
                 "references/reusing.md", "references/briefs.md"):  # fmt: skip
        page = " ".join((folder / name).read_text(encoding="utf-8").split())
        for said in re.findall(r"`callback ([a-z][^`]*)`", page):
            if said.startswith((*typed_by_the_person, *off_the_path)):
                continue
            tool = next((t for c, t in tools.items() if said.startswith(c)), None)
            assert tool and f"`{tool}`" in page, (name, said)
