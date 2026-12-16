"""No text a user reads may promise more than the checks do.

The grounding check compares numbers, dates, known tools, names and a list of
phrases. It does not compare meaning. Wording that says otherwise has come back
in a plugin description after the README was corrected, so every text a user
meets is read here: the documents, the package and plugin descriptions, the
skill, each command's help and each MCP tool's description.
"""

from __future__ import annotations

import argparse
import ast
import asyncio
import json
import re
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import cast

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
    # The contributor guide tells the story of past overclaims, and quotes them.
    texts = {
        p.relative_to(ROOT).as_posix(): p.read_text(encoding="utf-8")
        for p in files
        if p.name != "CLAUDE.md"
    }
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
    """The MCP tools whose result holds a "verdict", read from the source, so that a
    new one is noticed here."""
    tree = ast.parse((ROOT / "core/mcp_server.py").read_text(encoding="utf-8"))
    return {
        f.name
        for f in tree.body
        if isinstance(f, ast.FunctionDef)
        and any(isinstance(n, ast.Constant) and n.value == "verdict" for n in ast.walk(f))
    }


# These judge a posting or a brief, not a text written for the candidate.
NOT_ABOUT_A_DRAFT = {"eligibility", "fit", "brief"}


def _call(name: str, arguments: dict[str, object]) -> dict[str, object]:
    result = asyncio.run(server.call_tool(name, arguments))
    return cast("dict[str, object]", result.structured_content)  # type: ignore[attr-defined]


@pytest.mark.slow
def test_every_tool_that_passes_a_draft_says_meaning_was_not_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mutation: drop "means" from any one of the four results -- this fails."""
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
    assert set(drafts) | NOT_ABOUT_A_DRAFT == _tools_with_a_verdict()
    for name, text in drafts.items():
        save_facts(RESUME_FACTS if name == "build" else FACTS)
        draft = tmp_path / f"{name}.yaml"
        draft.write_text(text, encoding="utf-8")
        extra: dict[str, object] = {"job_id": "acme-ml"} if name == "build" else {}
        result = _call(name, {"doc_path": str(draft), **extra})
        assert result["verdict"] == "pass", (name, result)
        assert result["means"] == GROUNDING_PASSED, name
