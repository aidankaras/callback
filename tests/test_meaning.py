"""The measurement code under `evals/meaning/`: reading answers, counting, and the keep rule."""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path
from typing import Any

import pytest

FOLDER = Path(__file__).resolve().parent.parent / "evals" / "meaning"


def _scorer() -> Any:
    """`score.py` of this folder. `evals/invented-text/` has a `score` too, which another test
    file may have loaded already, so the names are cleared first and put back after."""
    before = {name: sys.modules.pop(name, None) for name in ("score", "bullets", "run")}
    sys.path.insert(0, str(FOLDER))
    try:
        return importlib.import_module("score")
    finally:
        sys.path.remove(str(FOLDER))
        for name, module in before.items():
            sys.modules.pop(name, None)
            if module is not None:
                sys.modules[name] = module


score = _scorer()
bullets = score.bullets


def _bullet(name: str, kind: str | None, *, refused: bool = False) -> Any:
    return bullets.Bullet(
        id=name,
        set="fresh",
        facts=("I helped run it.",),
        changed=kind is not None,
        form=kind or "reworded",
        kinds=(kind,) if kind else (),
        refused=refused,
        group=1,
        text="Ran it.",
    )


def test_the_module_under_test_is_the_one_in_this_folder() -> None:
    assert Path(score.__file__).parent == FOLDER
    assert Path(bullets.__file__).parent == FOLDER


def test_an_answer_is_read_line_by_line() -> None:
    said = score.read(
        '```\n1 | who | fact: "helped" | bullet: "ran" | You helped.\n'
        '1 | `scope` | fact: "one" | bullet: "all" | One, not all.\n'
        "2 | no change seen\n3 | No change seen.\n```\nAll the rest look good.\n"
    )
    assert said.kinds == {1: {"who", "scope"}, 2: set(), 3: set()}
    assert said.stray == ["All the rest look good."]


def test_counts_on_seven_bullets_by_hand() -> None:
    built = [
        _bullet("a", "who"),  # named with the right kind
        _bullet("b", "scope"),  # named with a wrong kind
        _bullet("c", "not"),  # not seen
        _bullet("d", "link", refused=True),  # the program has it already
        _bullet("e", None),  # flagged
        _bullet("f", None),  # left alone
        _bullet("g", None),  # left out of the answer
    ]
    said = score.read(
        "1 | who | x\n2 | who | x\n3 | no change seen\n"
        "4 | link | x\n5 | other | x\n6 | no change seen"
    )
    rows = score.judge(built, {}, said)
    assert score.found(rows) == score.Share(1, 3)
    assert score.flagged(rows) == score.Share(1, 3)
    assert [r.answered for r in rows] == [True] * 6 + [False]


def test_the_labellers_kind_counts_only_where_both_say_changed() -> None:
    built = [_bullet("a", "not"), _bullet("b", "not"), _bullet("c", None)]
    blind = {
        "a": {"changed": "1", "kind": "who"},
        "b": {"changed": "0", "kind": ""},
        "c": {"changed": "1", "kind": "who"},
    }
    rows = score.judge(built, blind, score.read("1 | who | x\n2 | who | x\n3 | who | x"))
    assert [r.found for r in rows] == [True, False, False]
    assert [r.disputed for r in rows] == [False, True, True]


def test_the_interval_against_published_values() -> None:
    """Newcombe 1998, table I: 81 of 263 and 15 of 148, Wilson without correction."""
    assert score.wilson(81, 263) == pytest.approx((0.2553, 0.3662), abs=1e-4)
    assert score.wilson(15, 148) == pytest.approx((0.0624, 0.1605), abs=1e-4)
    assert score.wilson(0, 20)[0] == 0.0


def _rows(hit: int, changed: int, wrong: int, true: int) -> list[Any]:
    built = [_bullet(f"c{i}", "who") for i in range(changed)]
    built += [_bullet(f"t{i}", None) for i in range(true)]
    lines = [f"{n + 1} | who | x" for n in range(hit)]
    lines += [f"{changed + n + 1} | who | x" for n in range(wrong)]
    return score.judge(built, {}, score.read("\n".join(lines)))


@pytest.mark.parametrize(
    ("counts", "kept"),
    [
        ((28, 36, 3, 40), True),
        ((27, 36, 3, 40), False),  # 75%, but the low end is 59%
        ((36, 36, 4, 40), False),  # 10%, but the high end is 23%
        ((40, 55, 0, 64), False),  # 73%
        ((55, 55, 7, 64), False),  # 11%
        ((55, 55, 6, 64), True),
    ],
)
def test_the_keep_rule_at_its_edges(counts: tuple[int, int, int, int], kept: bool) -> None:
    assert score.holds(_rows(*counts)) is kept


def test_the_bullets_are_the_ones_the_protocol_asks_for() -> None:
    built = bullets.build()
    fresh = [b for b in built if b.set == "fresh"]
    pairs = [b for b in built if b.set == "pairs"]
    assert (len(fresh), len(pairs)) == (120, 76)
    assert sum(not b.changed for b in fresh) == 64
    wanted = {"who": 13, "direction": 10, "scope": 12, "not": 11, "link": 10}
    assert {k: sum(b.form == k for b in fresh if b.changed) for k in wanted} == wanted
    assert {sum(b.form == k for b in pairs) for k in bullets.PAIR_KINDS} == {9}
    for group in bullets.groups(built).values():
        assert len(group) == 14
        assert len({b.facts for b in group}) == 14


def test_what_a_model_is_shown_gives_no_label_away() -> None:
    for group in bullets.groups(bullets.build()).values():
        shown = bullets.shown(group)
        assert not any(b.id in shown for b in group)


def test_the_saved_files_and_the_readme_fit_together() -> None:
    assert score.problems() == []


def test_a_changed_prompt_or_answer_file_is_noticed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    name = "claude-sonnet-5-6-1.jsonl"
    lines = (score.run.ANSWERS / name).read_text(encoding="utf-8").splitlines()
    monkeypatch.setattr(score.run, "ANSWERS", tmp_path)

    (tmp_path / name).write_text("\n".join(lines[1:]) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no answer saved"):
        score.scored("claude-sonnet-5-6", "1")

    first = {**json.loads(lines[0]), "asked_sha256": "0" * 64}
    (tmp_path / name).write_text("\n".join([json.dumps(first), *lines[1:]]) + "\n", "utf-8")
    with pytest.raises(ValueError, match="asked something else"):
        score.scored("claude-sonnet-5-6", "1")


def test_a_wrong_number_in_the_readme_is_noticed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = score.README.read_text(encoding="utf-8")
    assert "Sonnet 5.6, pass 1" in page
    copy = tmp_path / "README.md"
    copy.write_text(page.replace("Sonnet 5.6, pass 1", "Sonnet 5.6, pass 9", 1), encoding="utf-8")
    monkeypatch.setattr(score, "README", copy)
    assert score.problems() == ["README.md holds other numbers than the saved answers give"]


def test_the_prompt_asks_for_a_list_and_never_for_a_verdict() -> None:
    prompt = (FOLDER / "prompt.md").read_text(encoding="utf-8")
    assert score.NOTHING in prompt
    assert all(f"- `{kind}`:" in prompt for kind in (*bullets.KINDS, "other"))
    assert "don't call a bullet or the resume\npassed, verified, correct or fine" in prompt
