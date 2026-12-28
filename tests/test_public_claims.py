"""No text a user reads may promise more than the checks do.

The grounding check compares numbers, dates, known tools, names and a list of
phrases. It does not compare meaning. Every text a user meets is read here for
wording that says otherwise: the documents, the package and plugin descriptions,
the skill, each command's help and each MCP tool's description.
"""

from __future__ import annotations

import argparse
import ast
import asyncio
import importlib
import json
import re
import shutil
import sys
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import pytest

from core.cli import build_parser
from core.gates import GROUNDING_PASSED
from core.mcp_server import server
from core.paths import ensure_home
from core.profile.store import save_facts
from tests.test_letter import FACTS, POSTING

ROOT = Path(__file__).resolve().parent.parent
BANNED = re.compile(
    r"guarantee"
    r"|(?:every|each|all) (?:claims?|bullets?|statements?|numbers?)\b[^.|]{0,60}"
    r"\b(?:traced?s?|true|verified|proven|grounded)\b"
    r"|grounded claims|verified claims|claims (?:are )?verified"
    r"|(?:cannot|can\'t) (?:invent|fabricate|lie|hallucinate)|never (?:invents|fabricates|lies)\b"
    r"|(?:prevents?|stops?|eliminates?|no) (?:all )?(?:fabrications?|hallucinations?|inventions?)\b"
    r"|stays? honest|ATS[- ](?:compatible|proof|verified)|verified ATS",
    re.IGNORECASE,
)


def _help(parser: argparse.ArgumentParser, name: str = "callback") -> Iterator[tuple[str, str]]:
    yield f"{name} --help", parser.format_help()
    for action in parser._actions:  # type: ignore[reportPrivateUsage]
        if isinstance(action, argparse._SubParsersAction):  # type: ignore[reportPrivateUsage]
            found = cast("argparse._SubParsersAction[argparse.ArgumentParser]", action)  # type: ignore[reportPrivateUsage]
            for child, sub in found.choices.items():
                yield from _help(sub, f"{name} {child}")


def user_texts() -> dict[str, str]:
    files = [
        *ROOT.glob("*.md"),
        *(ROOT / "docs").rglob("*.md"),
        *(ROOT / "skills").rglob("*.md"),
        ROOT / "evals/README.md",
        ROOT / "evals/invented-text/README.md",
        ROOT / "evals/grounding-probes/README.md",
        ROOT / "CITATION.cff",
    ]
    texts = {p.relative_to(ROOT).as_posix(): p.read_text(encoding="utf-8") for p in files}
    plugin = json.loads((ROOT / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
    texts["plugin.json"] = plugin["description"]
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    texts["pyproject.toml"] = project["project"]["description"]
    texts.update(_help(build_parser()))
    for tool in asyncio.run(server.list_tools()):
        texts[f"MCP tool {tool.name}"] = tool.description or ""
    return texts


def test_no_text_a_user_reads_promises_more_than_the_checks_do() -> None:
    texts = user_texts()
    assert {"README.md", "skills/tailor/SKILL.md", "plugin.json", "MCP tool outreach"} <= set(texts)
    found = {
        name: [" ".join(m.group().split()) for m in BANNED.finditer(" ".join(text.split()))]
        for name, text in texts.items()
    }
    assert {name: hits for name, hits in found.items() if hits} == {}


@pytest.mark.parametrize(
    "promise",
    [
        "Every claim traces to a fact the user confirmed",
        "every number, date, tool and name traced to a fact the candidate confirmed",
        "What the checks guarantee",
        "grounded claims, round-trip parseability",
        "Cover letters stay honest",
        "callback cannot invent a number",
    ],
)
def test_the_wording_this_repository_has_used_before_is_caught(promise: str) -> None:
    assert BANNED.search(promise), promise


def _tools_with_a_verdict() -> set[str]:
    """The MCP tools whose result holds a "verdict", by themselves or through a helper, read
    from the source, so that a new one is noticed here."""
    tree = ast.parse((ROOT / "core/mcp_server.py").read_text(encoding="utf-8"))
    functions = [f for f in tree.body if isinstance(f, ast.FunctionDef)]

    def holding(what: type[ast.Constant] | type[ast.Name], values: set[str]) -> set[str]:
        return {
            f.name
            for f in functions
            for n in ast.walk(f)
            if isinstance(n, what) and (n.value if isinstance(n, ast.Constant) else n.id) in values
        }

    direct = holding(ast.Constant, {"verdict"})
    helpers = {name for name in direct if name.startswith("_")}
    return (direct | holding(ast.Name, helpers)) - helpers


# These judge a posting or a brief, not a text written for the candidate.
NOT_ABOUT_A_DRAFT = {"eligibility", "fit", "brief"}


def _call(name: str, arguments: dict[str, object]) -> dict[str, object]:
    result = asyncio.run(server.call_tool(name, arguments))
    return cast("dict[str, object]", result.structured_content)  # type: ignore[attr-defined]


@pytest.mark.slow
def test_every_tool_that_passes_a_draft_says_meaning_was_not_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mutation: drop "means" from any one of the results -- this fails."""
    from core.letter.io import dump_letter
    from core.resume.io import dump_doc
    from tests.test_build import FACTS as RESUME_FACTS
    from tests.test_build import sample_doc
    from tests.test_letter import letter
    from tests.test_outreach import CLAIM, note

    monkeypatch.setenv("CALLBACK_HOME", str(tmp_path / "cb"))
    home = ensure_home()
    (home / "inbox" / "acme-ml-intern.md").write_text(POSTING, encoding="utf-8")
    answers = {
        "job_id": "acme-ml-intern",
        "company": "Acme Robotics",
        "role": "Machine Learning Intern",
        "candidate_name": "Dana Vex",
        "answers": [{"question": "Why you?", "sentences": [CLAIM.model_dump(mode="json")]}],
    }
    drafts = {
        "letter": dump_letter(letter()),
        "answers": json.dumps(answers),
        "outreach": note().model_dump_json(),
        "build": dump_doc(sample_doc()),
    }
    assert set(drafts) | {"put_back"} | NOT_ABOUT_A_DRAFT == _tools_with_a_verdict()
    for name, text in drafts.items():
        save_facts(RESUME_FACTS if name == "build" else FACTS)
        draft = tmp_path / f"{name}.yaml"
        draft.write_text(text, encoding="utf-8")
        extra: dict[str, object] = {"job_id": "acme-ml"} if name == "build" else {}
        result = _call(name, {"doc_path": str(draft), **extra})
        assert result["verdict"] == "pass", (name, result)
        assert result["means"] == GROUNDING_PASSED, name
    assert _call("put_back", {"job_id": "acme-ml"})["means"] == GROUNDING_PASSED


@pytest.fixture
def check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """`scripts/check.py`, reading a copy of the front page and of the files behind it."""
    monkeypatch.setattr(sys, "path", [str(ROOT / "scripts"), *sys.path])
    module: Any = importlib.import_module("check")
    pages = ("README.md", "docs/how-it-works.md", "docs/limitations.md", "evals/README.md")
    for name in (*pages, *{name for name, _ in module.PHRASES.values()}):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, tmp_path / name)
    shutil.copytree(ROOT / "docs/example", tmp_path / "docs/example")
    shutil.copytree(ROOT / "evals/meaning", tmp_path / "evals/meaning")
    shutil.copytree(ROOT / "evals/invented-text", tmp_path / "evals/invented-text")
    monkeypatch.setattr(module, "ROOT", tmp_path)
    assert module.second_reader() == [] and module.loose_numbers() == []
    assert module.summary_is_measured() == [] and module.second_reader_docs() == []
    assert module.percentages() == [] and module.said_in_words() == []
    return module


def _edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, old
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def test_the_front_page_cannot_say_more_of_the_second_reader_than_was_saved(check: Any) -> None:
    """A better count on the page fails, and so does a saved answer that changes under it."""
    page = check.ROOT / "README.md"
    good = page.read_text(encoding="utf-8")
    _edit(page, "found 37 of", "found 39 of")
    assert len(check.second_reader()) == 1
    for old, new in (
        ("Sonnet 3 times", "Sonnet 9 times"),
        ("These were clear cases", "These were hard cases"),
        (check.SECOND_READER[1], f"It misses little.\n{check.SECOND_READER[1]}"),
        (check.SECOND_READER[0], ""),
    ):
        assert old in good, old
        page.write_text(good.replace(old, new), encoding="utf-8")
        assert len(check.second_reader()) == 1, old
    page.write_text(good, encoding="utf-8")
    saved = check.ROOT / "evals/meaning/partial"
    _edit(saved / "repeat/claude-sonnet-5-6-1.jsonl", '"1 | who |', '"1 | no change seen\\n')
    assert "Opus named it every time and Sonnet 2 times" in check.second_reader()[0]


def test_a_missed_line_ends_the_front_pages_all(check: Any) -> None:
    """The passage says that every line was named in groups; one that wasn't refuses the words."""
    saved = check.ROOT / "evals/meaning/partial/fragments/answers/claude-opus-5-6-1.jsonl"
    rows = [json.loads(x) for x in saved.read_text(encoding="utf-8").splitlines()]
    rows[0]["answer"] = "\n".join(f"{n} | no change seen" for n in range(1, 16))
    saved.write_text("\n".join(json.dumps(x) for x in rows) + "\n", encoding="utf-8")
    assert check.second_reader() == [
        "a line was missed where the front page says that all were named"
    ]


@pytest.mark.parametrize(
    ("page", "said", "instead"),
    [
        ("docs/how-it-works.md", "Sonnet 5.6 3 times", "Sonnet 5.6 9 times"),
        ("docs/how-it-works.md", "Sonnet in 2 of 11", "Sonnet in 9 of 11"),
        ("docs/limitations.md", "found 37 of 39", "found 39 of 39"),
        ("docs/limitations.md", "10 of 10 and 2 of 11", "10 of 10 and 9 of 11"),
    ],
)
def test_the_docs_give_the_second_readers_saved_counts(
    check: Any, page: str, said: str, instead: str
) -> None:
    _edit(check.ROOT / page, said, instead)
    (wrong,) = check.second_reader_docs()
    assert wrong.startswith(f"{page} should say: ")


def test_the_front_page_says_no_more_of_percentages_than_the_data(check: Any) -> None:
    """The first replacement is the sentence that stood there once, and was false."""
    page = check.ROOT / "README.md"
    good = page.read_text(encoding="utf-8")
    start = good.index("Where a fact allows a percentage")
    end = good.index("something else.", start)
    false = "A percentage worked out from your figures passes even in a line about "
    page.write_text(good[:start] + false + good[end:], encoding="utf-8")
    assert "should say once" in check.percentages()[0]
    page.write_text(good.replace("## Privacy", f"{false}it.\n\n## Privacy"), encoding="utf-8")
    assert "says more of percentages" in check.percentages()[0]


def test_a_number_on_the_front_page_needs_a_file_behind_it(check: Any) -> None:
    _edit(check.ROOT / "README.md", "## Privacy", "It is right 97% of the time.\n\n## Privacy")
    assert check.loose_numbers() == ["README.md: 97 stands in no phrase this step knows"]


@pytest.mark.parametrize(
    ("said", "instead", "left"),
    [
        # Both stand in docs/install.md, about something else.
        ("older than 2.1.275", "older than 2.1.295", "2.1.295"),
        ("about 80 MB", "about 140 MB", "140"),
        ("about 80 MB", "about 30 MB", "30"),
        ("0.5% of yours", "0.4% of yours", "0.4"),
        ("## Privacy", "callback catches 40% of inventions.\n\n## Privacy", "40"),
        ("## Privacy", "It misses 3. \n\n## Privacy", "3"),
        ("Claude Opus 5.6", "Claude Opus 5.61", "5.61"),
    ],
)
def test_a_number_on_the_front_page_is_held_to_its_words(
    check: Any, said: str, instead: str, left: str
) -> None:
    _edit(check.ROOT / "README.md", said, instead)
    assert check.loose_numbers() == [f"README.md: {left} stands in no phrase this step knows"]


def test_a_number_that_changes_in_its_file_fails_the_front_page(check: Any) -> None:
    _edit(check.ROOT / "docs/install.md", "older than 2.1.275", "older than 2.1.300")
    assert check.loose_numbers() == ['README.md: docs/install.md does not say "older than 2.1.275"']


@pytest.mark.parametrize(
    ("page", "said", "instead"),
    [
        ("README.md", "in three small", "in thirty small"),
        ("README.md", "Claude put none of them", "Claude put many of them"),
        ("README.md", "Nor is it known how often", "It is known how often"),
        ("README.md", "one real resume", "ten real resumes"),
        ("docs/limitations.md", "In three small runs", "In thirty small runs"),
        ("evals/README.md", "`no-fabrication` | 1.00 | 1.00 |", "`no-fabrication` | 1.00 | 0.67 |"),
        ("evals/README.md", "in September 2026", "in December 2026"),
        ("docs/limitations.md", "One real resume built", "Two real resumes built"),
    ],
)
def test_the_unfavorable_answers_stand_on_the_front_page(
    check: Any, page: str, said: str, instead: str
) -> None:
    """How often Claude invents without callback, and who has used it, with the scores behind
    them. Mutation: leave one out of `SAID`."""
    _edit(check.ROOT / page, said, instead)
    assert check.said_in_words(), said


@pytest.mark.parametrize("place", ["<!-- measured:headline -->", "There is no rate for real"])
def test_no_summary_by_hand_compares_the_check_with_the_lookup(check: Any, place: str) -> None:
    """Above the measured block and below it."""
    page = check.ROOT / "README.md"
    good = page.read_text(encoding="utf-8")
    for said in (
        "It is far better than a plain word lookup.",
        "It finds more than a word search.",
        "It beats simple matching.",
    ):
        page.write_text(good.replace(place, f"{said}\n\n{place}", 1), encoding="utf-8")
        assert "outside of the measured block" in check.summary_is_measured()[-1], said


def test_a_summary_the_data_does_not_show_is_refused() -> None:
    """The words around the front page's figures come from the same rows. Mutation: print them
    whatever the rows say."""
    sys.path.insert(0, str(ROOT / "evals/invented-text"))
    try:
        score: Any = importlib.import_module("score")
    finally:
        sys.path.pop(0)
    rates = {d: {"caught": 0.2, "held": 0.3} for d in ("shipped", "lookup", "novelty")}
    rates["random"] = {"caught": 0.1}
    said = score._headline(rates, 10, "no better")
    assert "did no better than the lookup" in said
    assert "placed at random would have caught 10%. Of callback's refusals, 30% were" in said
    with pytest.raises(ValueError, match="no longer show this"):
        score._headline(rates, 10, "worse")
