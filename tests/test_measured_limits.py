"""Every number that rests on RAGTruth's marks stands beside what those marks miss."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
FOLDERS = (str(ROOT / "scripts"), str(ROOT / "evals" / "invented-text"))
RESTS_ON_MARKS = {
    "README.md": {"headline", "ragtruth", "model_line"},
    "evals/invented-text/README.md": {
        "tasks",
        "pointing",
        "parts",
        "gap",
        "implicit",
        "model_size",
        "model",
    },
}


def _module(name: str) -> Any:
    sys.path[:0] = FOLDERS
    try:
        return importlib.import_module(name)
    finally:
        for folder in FOLDERS:
            sys.path.remove(folder)


answers = _module("answers")
check = _module("check")
score = _module("score")


@pytest.fixture
def pages(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """Copies of both READMEs, which the check then reads instead of the real ones."""
    copies: dict[str, Path] = {}
    needed: dict[Path, tuple[str, ...]] = {}
    for page, names in score.PAGES.items():
        name = page.relative_to(ROOT).as_posix()
        copies[name] = tmp_path / name
        copies[name].parent.mkdir(parents=True, exist_ok=True)
        copies[name].write_text(page.read_text(encoding="utf-8"), encoding="utf-8")
        needed[copies[name]] = names
    monkeypatch.setattr(score, "PAGES", needed)
    monkeypatch.setattr(check, "ROOT", tmp_path)
    return copies


@pytest.mark.parametrize(
    ("page", "block"), [(p, b) for p, names in RESTS_ON_MARKS.items() for b in sorted(names)]
)
def test_the_check_fails_when_a_block_loses_its_limit(
    pages: dict[str, Path], page: str, block: str
) -> None:
    assert check.marks_limit() == []
    text = pages[page].read_text(encoding="utf-8")
    start = text.index(f"<!-- measured:{block} -->")
    cut = text.index(score.LIMIT, start)
    assert cut < text.index("<!-- /measured -->", start)
    pages[page].write_text(text[:cut] + text[cut + len(score.LIMIT) :], encoding="utf-8")
    assert check.marks_limit() == [f"{page}, block {block} does not say what the marks miss"]


@pytest.mark.parametrize(
    "weaker", ["", "**Limit:** the marks are not perfect.", f"<!-- {score.LIMIT} -->"]
)
def test_a_limit_emptied_in_the_scoring_code_fails_too(
    pages: dict[str, Path], monkeypatch: pytest.MonkeyPatch, weaker: str
) -> None:
    """The pages then match the code again, so only the wording check can notice."""
    monkeypatch.setattr(score, "LIMIT", weaker)
    rows = score.load(score.HERE / "ragtruth-test.csv")
    made = score.blocks(rows, score.load(score.HERE / "pairs.csv"))
    for path in pages.values():
        filled = score.fill(path.read_text(encoding="utf-8"), made)
        path.write_text(filled, encoding="utf-8")
    assert check.readme_numbers() == []
    assert len(check.marks_limit()) == sum(map(len, RESTS_ON_MARKS.values()))


def test_a_new_block_needs_the_limit_until_it_is_known_to_use_no_marks() -> None:
    page = "<!-- measured:new -->\n50% caught\n<!-- /measured -->"
    assert check.without_limit(page, {"seen"}) == ["new"]
    assert check.without_limit(page, {"new"}) == []


@pytest.mark.parametrize("name", ["headline", "head-line"])
def test_a_second_block_beside_the_real_one_is_read_too(pages: dict[str, Path], name: str) -> None:
    page = pages["README.md"]
    extra = f"<!-- measured:{name} -->\n99% caught\n<!-- /measured -->\n\n"
    page.write_text(extra + page.read_text(encoding="utf-8"), encoding="utf-8")
    assert check.marks_limit() == [f"README.md, block {name} does not say what the marks miss"]
    assert check.readme_numbers() == [f"README.md, block {name}"]


def test_random_flags_keep_their_number_and_lose_their_place() -> None:
    """Two flags on four sentences, the first two marked. Drawn at random, both miss with chance
    1/6, wherever the check put them."""
    marked = [True, True, False, False]
    for said in ([2, 1, 0, 0], [0, 0, 1, 1]):
        at_random = answers.answer_tally(marked, said, at_random=True)
        assert (at_random.flags, at_random.on_marked) == (2, 1)
        assert at_random.blocked_there == pytest.approx(5 / 6)
    assert answers.answer_tally(marked, [0, 0, 1, 1]).blocked_there == 0


@pytest.mark.parametrize(
    ("caught", "unmarked_refused", "word"),
    [
        ((-0.01, 0.02), (0.006, 0.012), "no better"),
        ((0.01, 0.05), (-0.01, 0.01), "better"),
        ((-0.01, 0.05), (-0.05, -0.01), "better"),
        ((-0.05, -0.01), (-0.01, 0.01), "worse"),
        ((-0.01, 0.05), (0.01, 0.02), "worse"),
        ((0.01, 0.05), (0.01, 0.02), "a trade"),
        ((-0.05, -0.01), (-0.05, -0.01), "a trade"),
        ((-0.05, 0.05), (-0.01, 0.01), "not told apart"),
    ],
)
def test_the_reading_follows_the_protocol(
    caught: tuple[float, float], unmarked_refused: tuple[float, float], word: str
) -> None:
    assert answers.reading(caught, unmarked_refused) == word
