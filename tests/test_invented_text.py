"""The measurement code under `evals/invented-text/`: splitting, marking, scoring, pair building."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import Any

import pytest

from core.checks.grounding import Verdict, check_bullet

FOLDER = Path(__file__).resolve().parent.parent / "evals" / "invented-text"


def _module(name: str) -> Any:
    sys.path.insert(0, str(FOLDER))
    try:
        return importlib.import_module(name)
    finally:
        sys.path.remove(str(FOLDER))


detectors = _module("detectors")
pairs = _module("pairs")
ragtruth = _module("ragtruth")
score = _module("score")


def test_sentences_split_at_stops_and_line_breaks_only() -> None:
    text = "Open at 9.30 daily. Closed Sunday!\n- Dr. who? (Yes)"
    got = [text[a:b] for a, b in ragtruth.sentences(text)]
    assert got == ["Open at 9.30 daily.", "Closed Sunday!", "- Dr. who?", "(Yes)"]


def test_a_refusal_points_only_when_the_token_stands_in_a_marked_span() -> None:
    sentence = "Cut 40% in Kafka"
    assert ragtruth.code([], sentence, [(0, 16)]) == 0
    assert ragtruth.code(["40%"], sentence, [(11, 16)]) == 1
    assert ragtruth.code(["40%", "Kafka"], sentence, [(11, 16)]) == 2


def test_the_source_backs_what_it_states_and_nothing_else() -> None:
    fact = ragtruth.source_fact({"name": "Blue Door", "hours": {"Monday": "9:0-22:30"}, "stars": 4})
    assert detectors.shipped("The Blue Door closes at 10:30 PM", [fact]) == []
    assert detectors.shipped("It seats 85 at the Red Door", [fact]) == ["85", "Red"]


def _row(sid: str, marked: int, shipped: int) -> dict[str, str]:
    return {"source_id": sid, "marked": str(marked), "shipped": str(shipped)}


def test_the_rates_on_ten_sentences_counted_by_hand() -> None:
    """Four marked, two refused (one pointing at the span); six unmarked, three refused."""
    rows = [_row("a", 1, 2), _row("a", 1, 1), _row("b", 1, 0), _row("b", 1, 0)]
    rows += [_row("b", 0, 1) for _ in range(3)] + [_row("c", 0, 0) for _ in range(3)]
    assert score.count(rows, "shipped").rates() == {
        "recall": 2 / 4,
        "located": 1 / 4,
        "precision": 2 / 5,
        "pointing": 1 / 5,
        "false_refusals": 3 / 6,
        "prevalence": 4 / 10,
    }
    by_source = score.per_source(rows, "shipped")
    assert set(by_source) == {"a", "b", "c"}
    assert score.total(by_source.values()) == score.count(rows, "shipped")


def test_every_fact_passes_the_check_a_candidate_runs_before_confirming() -> None:
    for row in pairs.load():
        fact = pairs.fact(row)
        verdict, findings = check_bullet(fact.text, [fact])
        assert verdict is not Verdict.FAIL, (row.id, findings)


def test_each_changed_bullet_differs_from_the_plain_one_and_only_in_its_kind() -> None:
    facts = pairs.load()
    built = list(pairs.build(facts))
    assert len(facts) == 40
    for row in facts:
        mine = [b for b in built if b["fact"] == row.id]
        plain = next(b["bullet"] for b in mine if b["kind"] == "plain")
        changed = {b["kind"]: b["bullet"] for b in mine if b["supported"] == "0"}
        assert tuple(changed) == pairs.CHANGES
        assert plain not in changed.values()
        assert len(set(changed.values())) == len(changed)
        assert row.tool not in changed["tool"].split(" in ")[-1].split(", ")[0].split(" and ")
        assert changed["negation"] == plain.replace("not used", "used")
        assert changed["scope"] == plain.replace(row.one, row.all)


def test_a_source_interval_contains_the_point_estimate() -> None:
    rows = [_row(str(i), int(i % 3 == 0), int(i % 2 == 0)) for i in range(60)]
    low, high = score.intervals(rows, ("shipped",))["shipped"]["recall"]
    assert low < score.count(rows, "shipped").rates()["recall"] < high


def test_the_readme_comparison_sees_an_edited_number() -> None:
    page = "<!-- measured:x -->\n27% caught\n<!-- /measured -->"
    right = {"x": "27% caught"}
    assert score.mismatches(page, right, ["x"]) == []
    assert score.mismatches(page.replace("27", "72"), right, ["x"]) == ["x"]
    assert score.mismatches("the block was deleted", right, ["x"]) == ["x (missing)"]
    assert score.fill(page.replace("27", "72"), {"x": "27% caught"}) == page


@pytest.mark.parametrize(
    ("text", "refused"),
    [
        ("Handled 1,200 tickets in Kafka", []),
        ("Handled 1,300 tickets in Redis", ["1,300", "Redis"]),
        ("Redis handled 1200 tickets", []),
    ],
)
def test_the_plain_lookup_is_spelling_only(text: str, refused: list[str]) -> None:
    fact = ragtruth.source_fact("Handled 1,200 tickets in Kafka")
    assert detectors.lookup(text, [fact]) == refused


def test_the_check_command_passes() -> None:
    """Every step of `scripts/check.py` but the worked example, which
    `tests/test_demo.py` runs: the README's numbers are the saved verdicts' numbers."""
    sys.path.insert(0, str(FOLDER.parent.parent / "scripts"))
    try:
        check: Any = importlib.import_module("check")
    finally:
        sys.path.remove(str(FOLDER.parent.parent / "scripts"))
    for name, step in check.STEPS.items():
        if name != "the worked example":
            assert step() == [], name
