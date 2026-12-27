"""Every number that rests on RAGTruth's marks, the first or the fuller ones, stands beside what
those marks miss."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
FOLDERS = (str(ROOT / "scripts"), str(ROOT / "evals" / "invented-text"))
RESTS_ON_MARKS = {
    "README.md": {"headline"},
    "evals/invented-text/README.md": {
        "ragtruth",
        "model_line",
        "moved",
        "suited",
        "sentences",
        "flags",
        "answers",
        "differences",
        "tasks",
        "parts",
        "implicit",
        "model_size",
        "model",
    },
}
ON_BOTH_MARKS = {
    "ragtruth",
    "moved",
    "suited",
    "sentences",
    "flags",
    "answers",
    "differences",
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
ragtruth = _module("ragtruth")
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


@pytest.fixture(scope="module")
def made() -> dict[str, str]:
    """Every block as the saved verdicts give it, worked out once: the intervals take seconds."""
    return score.saved_blocks()


@pytest.mark.parametrize(
    ("page", "block"), [(p, b) for p, names in RESTS_ON_MARKS.items() for b in sorted(names)]
)
def test_the_check_fails_when_a_block_loses_its_limit(
    pages: dict[str, Path], page: str, block: str
) -> None:
    assert check.marks_limit() == []
    text = pages[page].read_text(encoding="utf-8")
    start = text.index(f"<!-- measured:{block} -->")
    limit = score.LIMIT_BOTH if block in ON_BOTH_MARKS else score.LIMIT
    if block == "headline":
        limit = score.LIMIT_FULLER
    cut = text.index(limit, start)
    assert cut < text.index("<!-- /measured -->", start)
    pages[page].write_text(text[:cut] + text[cut + len(limit) :], encoding="utf-8")
    assert check.marks_limit() == [f"{page}, block {block} does not say what the marks miss"]


@pytest.mark.parametrize(
    ("page", "block"),
    [(p.relative_to(ROOT).as_posix(), b) for p, names in score.PAGES.items() for b in names],
)
def test_the_check_fails_when_a_block_is_missing_or_changed(
    pages: dict[str, Path],
    made: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    page: str,
    block: str,
) -> None:
    monkeypatch.setattr(score, "saved_blocks", lambda: made)
    text = pages[page].read_text(encoding="utf-8")
    start = text.index(f"<!-- measured:{block} -->\n")
    end = text.index("<!-- /measured -->", start) + len("<!-- /measured -->")
    pages[page].write_text(text[:start] + text[end:], encoding="utf-8")
    assert check.readme_numbers() == [f"{page}, block {block} (missing)"]
    digit = next(i for i in range(start + len(block) + 20, end) if text[i].isdigit())
    other = "1" if text[digit] != "1" else "2"
    pages[page].write_text(text[:digit] + other + text[digit + 1 :], encoding="utf-8")
    assert check.readme_numbers() == [f"{page}, block {block}"]


@pytest.mark.parametrize(
    "weaker", ["", "**Limit:** the marks are not perfect.", f"<!-- {score.LIMIT} -->"]
)
def test_a_limit_emptied_in_the_scoring_code_fails_too(
    pages: dict[str, Path], monkeypatch: pytest.MonkeyPatch, weaker: str
) -> None:
    """The pages then match the code again, so only the wording check can notice."""
    monkeypatch.setattr(score, "LIMIT", weaker)
    monkeypatch.setattr(score, "LIMIT_BOTH", weaker)
    monkeypatch.setattr(score, "LIMIT_FULLER", weaker)
    made = score.saved_blocks()
    for path in pages.values():
        filled = score.fill(path.read_text(encoding="utf-8"), made)
        path.write_text(filled, encoding="utf-8")
    assert check.readme_numbers() == []
    assert len(check.marks_limit()) == sum(map(len, RESTS_ON_MARKS.values()))


def test_a_block_needs_the_limit_of_the_marks_it_uses() -> None:
    """The first marks' limit doesn't do for a block that also uses the fuller ones, nor the
    other way round."""

    def lacks(name: str, limit: str) -> bool:
        page = f"<!-- measured:{name} -->\n50% caught {limit}\n<!-- /measured -->"
        return check.without_limit(page, ()) == [name]

    assert not lacks("headline", score.LIMIT_FULLER) and lacks("headline", score.LIMIT)
    assert not lacks("moved", score.LIMIT_BOTH) and lacks("moved", score.LIMIT_FULLER)
    assert not lacks("tasks", score.LIMIT) and lacks("tasks", score.LIMIT_BOTH)


def test_a_changed_mark_fails_the_check(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A sentence loses its fuller mark while its passage still marks it; a row is lost; a passage
    turns out to hold a digit, so that the files fit and a number doesn't; a verdict changes; a
    row is about another sentence."""
    for name in score.HERE.glob("*.csv"):
        (tmp_path / name.name).write_bytes(name.read_bytes())
    monkeypatch.setattr(score, "HERE", tmp_path)
    assert check.readme_numbers() == []
    file = tmp_path / "ragtruth-enhance.csv"
    good = file.read_text(encoding="utf-8").splitlines(keepends=True)
    at = next(i for i, x in enumerate(good) if x.split(",")[2:4] == ["1", "1"])

    def with_row(row: list[str]) -> list[str]:
        file.write_text("".join([*good[:at], *row, *good[at + 1 :]]), encoding="utf-8")
        return check.readme_numbers()

    cells = good[at].split(",")
    changed = with_row([",".join([*cells[:2], "0", *cells[3:]])])
    assert "the fuller marks and their passages disagree" in changed[0]
    assert "do not fit" in with_row([])[0]
    assert "another sentence" in with_row([",".join([cells[0], "99999", *cells[2:]])])[0]
    file.write_text("".join(good), encoding="utf-8")
    passages = tmp_path / "ragtruth-spans.csv"
    kept = passages.read_text(encoding="utf-8")
    passages.write_text(kept.replace(",0\n", ",1\n", 30), encoding="utf-8")
    assert check.readme_numbers() == ["evals/invented-text/README.md, block suited"]
    passages.write_text(kept, encoding="utf-8")
    assert "refused in one file only" in with_row([",".join([*cells[:3], "0", *cells[4:]])])[0]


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


@pytest.mark.parametrize(
    ("passage", "seen"),
    [
        ("Open daily", False),
        ("the Monday crowd", True),
        ("- Great food", False),
        ("seats 40", True),
        ("40 seats", True),
        ("(The Blue Door)", True),
        ("a McDonald lunch, iPhone", True),
        ("an iPhone", False),
    ],
)
def test_a_passage_the_check_could_look_at(passage: str, seen: bool) -> None:
    assert ragtruth.visible(passage) is seen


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
