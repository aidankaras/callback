"""Every `callback …` command the documentation names must exist.

Prose describing a command that was renamed, or never built, is the fastest
way to lose a reader's trust in the parts that are real -- and it has happened
here: `callback export` was documented before it existed. This test reads the
command names out of the documents themselves, so a rename cannot pass by
being spelled consistently in one file.
"""

from __future__ import annotations

import argparse
import asyncio
import re
from pathlib import Path
from typing import cast

from core.cli import build_parser
from core.mcp_server import server

ROOT = Path(__file__).resolve().parent.parent
SKILL_REFERENCES = sorted(
    str(p.relative_to(ROOT)) for p in (ROOT / "skills/tailor/references").glob("*.md")
)
DOCS = (
    "README.md",
    "docs/how-it-works.md",
    "docs/using-callback.md",
    "docs/tracker.md",
    "docs/privacy.md",
    "docs/limitations.md",
    "skills/tailor/SKILL.md",
    *SKILL_REFERENCES,
)
MENTION = re.compile(
    r"`(?:uv run --locked --no-dev --project <repo root> )?callback ([a-z-]+)(?: ([a-z-]+))?"
)

SPAN = re.compile(r"`(?:uv run --locked --no-dev --project <repo root> )?callback ([a-z][^`]*)`")


def test_the_skill_reference_files_are_scanned() -> None:
    """The skill loads these on demand; a command named only there must still exist."""
    assert len(SKILL_REFERENCES) >= 5, SKILL_REFERENCES


def _subcommands(parser: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
    for action in parser._actions:  # type: ignore[reportPrivateUsage]
        if isinstance(action, argparse._SubParsersAction):  # type: ignore[reportPrivateUsage]
            subparsers = cast("argparse._SubParsersAction[argparse.ArgumentParser]", action)  # type: ignore[reportPrivateUsage]
            return dict(subparsers.choices)
    return {}


def _mentions() -> set[tuple[str, str]]:
    found: set[tuple[str, str]] = set()
    for name in DOCS:
        for match in MENTION.finditer((ROOT / name).read_text(encoding="utf-8")):
            found.add((match.group(1), match.group(2) or ""))
    return found


def test_the_documents_name_commands_that_exist() -> None:
    """Mutation: document a `callback publish` command -- this test fails."""
    commands = _subcommands(build_parser())
    mentions = _mentions()
    assert len(mentions) > 20, "the command mentions are no longer being found in the docs"
    unknown = sorted({c for c, _ in mentions} - set(commands))
    assert unknown == [], f"documented but not a command: {unknown}"


def test_the_documents_name_subcommands_that_exist() -> None:
    commands = _subcommands(build_parser())
    wrong: list[str] = []
    for command, second in sorted(_mentions()):
        children = _subcommands(commands[command])
        # A second word is a subcommand only where the command has any; on the
        # others it is an argument, e.g. `callback letter letter.yaml`.
        if children and second and second[0] != "-" and second not in children:
            wrong.append(f"{command} {second}")
    assert wrong == [], f"documented but not a subcommand: {wrong}"


def test_the_documents_name_options_that_exist() -> None:
    """Mutation: document `callback build --last` -- this test fails."""
    commands = _subcommands(build_parser())
    wrong: list[str] = []
    seen = 0
    for name in DOCS:
        for said in SPAN.findall((ROOT / name).read_text(encoding="utf-8")):
            first, *rest = said.split()
            parser = commands[first]
            if rest and rest[0] in _subcommands(parser):
                parser = _subcommands(parser)[rest[0]]
            for option in re.findall(r"--[a-z][a-z-]*", said):
                seen += 1
                if option not in parser.format_help():
                    wrong.append(f"{name}: callback {said}")
    assert seen > 30 and wrong == []


def test_the_documents_name_files_that_exist() -> None:
    """Every relative link and its heading, and every path in backticks that opens with a folder
    of the repository. Mutation: rename a page, or a heading that is linked to."""
    folders = tuple(f"{p.name}/" for p in ROOT.iterdir() if p.is_dir() and p.name[0] != ".")
    pages = [ROOT / name for name in DOCS]
    pages += [
        *ROOT.glob("*.md"),
        ROOT / "docs/install.md",
        *(ROOT / "docs/design-notes").glob("*.md"),
    ]
    wrong: list[str] = []
    for page in dict.fromkeys(pages):
        text = page.read_text(encoding="utf-8")
        for target in re.findall(r"\]\(([^)\s]+)\)", " ".join(text.split())):
            if "://" in target:
                continue
            path, _, heading = target.partition("#")
            file = (page.parent / path) if path else page
            if not file.exists():
                wrong.append(f"{page.name}: {target}")
            elif heading and heading not in _anchors(file):
                wrong.append(f"{page.name}: no heading for {target}")
        for path in re.findall(r"`([\w./-]+)`", text):
            if path.startswith(folders) and not (ROOT / path).exists():
                # The data home has folders of the same names, as `templates/` does.
                wrong.append(f"{page.name}: `{path}`")
    assert wrong == []


def _anchors(page: Path) -> set[str]:
    """The names GitHub gives a page's headings."""
    titles = re.findall(r"^#+ (.+)$", page.read_text(encoding="utf-8"), re.MULTILINE)
    return {re.sub(r"[^\w\- ]", "", t.lower()).replace(" ", "-") for t in titles}


def test_the_tools_the_documents_list_are_the_ones_there_are() -> None:
    """Mutation: add a tool to the server and to neither page."""
    tools = {t.name for t in asyncio.run(server.list_tools())}
    named: set[str] = set()
    for name, start in (("using-callback.md", "## The MCP server"), ("tracker.md", "")):
        text = (ROOT / "docs" / name).read_text(encoding="utf-8")
        named |= set(re.findall(r"`([a-z_]+)`", text[text.index(start) :]))
    assert tools - named == set()


def test_the_messages_the_install_page_explains_are_ones_the_program_prints() -> None:
    """Those of Claude Code itself, which this repository doesn't hold, are named here."""
    theirs = ("blocking because", "failed; blocking", "Skipping connection", "Failed to clone")
    page = " ".join((ROOT / "docs/install.md").read_text(encoding="utf-8").split())
    section = page[page.index("## What each message means") :]
    said = re.findall(r'\*\*"(.+?)"\*\*', section)
    sources = [*(ROOT / "hooks").glob("*"), *(ROOT / "core").rglob("*.py"), *ROOT.glob(".*.json")]
    sources += [p for p in (ROOT / ".claude-plugin").glob("*") if p.is_file()]
    code = " ".join(p.read_text(encoding="utf-8") for p in sources if p.is_file())
    # A message may be split over lines of source: quotes, backslashes and breaks don't count.
    code = " ".join(re.sub(r"[\"'\\]", " ", code).split())
    ours = [m for m in said if not m.startswith(theirs)]
    assert len(ours) >= 5
    missing = [m for m in ours if " ".join(m.rstrip(".:").replace("'", " ").split()) not in code]
    assert missing == []


def test_every_command_is_documented_somewhere() -> None:
    """The union of the documents must cover the CLI: a command nobody can
    find is as good as unbuilt. Mutation: add a command to the parser without
    documenting it -- this fails."""
    documented = {c for c, _ in _mentions()}
    missing = sorted(set(_subcommands(build_parser())) - documented)
    assert missing == [], f"a command no document names: {missing}"
