""" "Ask me about it": the page that has Claude ask what a resume line invites.

How a session goes is Claude's part, and it was tried with made-up people rather than tested here.
These tests hold what files can hold: that the page is found, that what it names exists, that its
rules on answers and facts are still written down, and that the two things it says of the program
are so.
"""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

import pytest
import yaml

from core import meaning
from core.cli import build_parser, main
from core.factscmd import add_from_file, confirm
from core.mcp_server import server
from core.paths import ensure_home
from core.terminal import review_line
from tests.guided_people import STUDENT, drafted_facts, tailored
from tests.test_docs_match_cli import _subcommands  # pyright: ignore[reportPrivateUsage]

ROOT = Path(__file__).resolve().parent.parent
REFERENCES = ROOT / "skills/tailor/references"
PAGE = (REFERENCES / "defend.md").read_text(encoding="utf-8")
FLAT = " ".join(PAGE.replace("**", "").split())
SKILL = (ROOT / "skills/tailor/SKILL.md").read_text(encoding="utf-8")
EXAMPLE = (ROOT / "docs/example/defend.md").read_text(encoding="utf-8")
JOB = "acme-support"

# What the page puts in backticks that is neither a page, a tool nor a command.
FILES_AND_FIELDS = {
    "$CALLBACK_HOME/outputs/<job-id>/draft/resume.yaml",
    "resume.yaml",
    "reading.json",
    "answer",
    "fact:",
    "bullet:",
    'provenance: {source: "assistant:practice", trust: import_unconfirmed}',
    "review_line",
}


def test_the_skill_leads_to_the_page_when_asked_and_offers_it_after_the_copy() -> None:
    """Mutation: drop the table's row, or the offer in the last step."""
    rows = [line for line in SKILL.splitlines() if line.startswith("|") and "`defend.md`" in line]
    assert len(rows) == 1 and "ask me about it" in rows[0]
    assert "ask me about my resume" in SKILL.split("---", 2)[1]
    after_copy = SKILL.split("**Hand it over, without asking,**")[1]
    assert "`defend.md`" in after_copy
    assert "Offer once each" in after_copy


def test_the_page_names_only_what_exists() -> None:
    """Mutation: name a `practice` tool, a `facts change` command or a `questions.md` page."""
    tools = {tool.name for tool in asyncio.run(server.list_tools())}
    commands = _subcommands(build_parser())
    seen: set[str] = set()
    for span in re.findall(r"`([^`]+)`", " ".join(PAGE.split())):
        if span in FILES_AND_FIELDS:
            continue
        first, *rest = span.split()
        if span.endswith(".md"):
            assert (REFERENCES / span).is_file(), span
            seen.add("page")
        elif rest:
            assert rest[0] in _subcommands(commands[first]), span
            seen.add("command")
        else:
            assert span in tools, span
            seen.add("tool")
    assert seen == {"page", "command", "tool"}


def test_it_starts_on_the_persons_word_and_stays_short() -> None:
    for rule in (
        "It starts only when they ask for it.",
        "offer it once",
        "Ask about five lines at most in a sitting",
        "ask one question about it",
        "as soon as they say stop",
        "no score, no grade",
    ):
        assert rule in FLAT, rule
    named = FLAT.index("The ones the second reader named.")
    assert named < FLAT.index(
        "The ones with a number, or that say the person led, built or designed"
    )


def test_an_answer_becomes_no_fact_and_claude_writes_none() -> None:
    """Mutation: take any of these sentences out of the page."""
    for rule in (
        "Never write the answer for them.",
        "Never suggest something to say that their facts don't hold.",
        "Make it from the line's confirmed facts, by saying less",
        'keep a "not", "only" or "except" the fact has, unless their answer left it open',
        "It must also be true to what they just said.",
        "what their own wording says that no confirmed fact does has to wait for a fact too",
        "Something they have only just told you can't stand in it yet",
        "because they had no part in it, offer none. Offer to take the line out",
        "the fact behind it stays until they retire it",
        "Have the lines read again",
        "never go back to words their answer left open",
        "Nothing in it goes into the resume, a fact or a note by itself, and you can't confirm it",
        "Ask whether they want them on record.",
        "It backs nothing until they have confirmed it in their own terminal.",
        "they retire the old one in their own terminal",
        "A wording that the build refuses is not used",
    ):
        assert rule in FLAT, rule
    assert "trust: import_unconfirmed" in FLAT and "user_confirmed" not in FLAT


def test_the_line_for_retiring_is_the_review_line_with_the_command_changed() -> None:
    """The page has Claude make it that way."""
    assert "`facts retire <old id>` in place of `facts confirm`" in FLAT
    made = review_line().replace("facts confirm", "facts retire old")
    assert made == review_line(command="facts retire old")


class _Person:
    """Types "y" to every question of the review."""

    def write(self, s: str, /) -> int:
        return len(s)

    def readline(self, size: int = -1, /) -> str:
        return "y\n"

    def flush(self) -> None: ...

    def close(self) -> None: ...


@pytest.mark.slow
def test_the_named_lines_are_where_the_page_says_and_asking_again_clears_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CALLBACK_HOME", str(tmp_path / "cb"))
    home = ensure_home()
    facts = home / "inbox" / "facts.yaml"
    facts.write_text(yaml.safe_dump(drafted_facts(STUDENT)), encoding="utf-8")
    add_from_file(facts)
    confirm([], open_tty=_Person)
    draft = home / "outputs" / JOB / "draft"
    draft.mkdir(parents=True)
    (draft / "resume.yaml").write_text(yaml.safe_dump(tailored(STUDENT)), encoding="utf-8")
    assert main(["build", str(draft / "resume.yaml"), "--job", JOB]) in (0, 1)

    asked = meaning.ask(JOB)
    found = re.search(r"^1\. (\w+).*\n   - Fact: (\w+)", asked.text, re.MULTILINE)
    assert found
    entry = f'1 | who | fact: "{found[2]}" | bullet: "{found[1]}" | Said for this test.'
    assert meaning.take(JOB, entry, asked.id, "opus").entries
    answer = json.loads((draft / "reading.json").read_text(encoding="utf-8"))["answer"]
    assert "fact:" in answer and "bullet:" in answer
    meaning.ask(JOB)
    assert "answer" not in json.loads((draft / "reading.json").read_text(encoding="utf-8"))


def test_the_example_is_labeled_and_linked() -> None:
    first = EXAMPLE.split("\n\n")[1]
    assert "made-up person" in first and "real session" in first and "shortened" in first
    guide = (ROOT / "docs/using-callback.md").read_text(encoding="utf-8")
    assert "(example/defend.md)" in guide and "ask me about it" in guide
