"""One command that checks what the README measures. No network, no model, no key.

    uv run python scripts/check.py

1. The shipped grounding check gives the answers worked out by hand in
   `evals/invented-text/fixtures.yaml`.
2. The scoring code gives the rates worked out by hand there, for sentences and for answers.
3. Run again now, every detector gives the verdicts saved in `pairs.csv` and `more.csv`.
4. Every measured block both READMEs must hold is there, and is what the saved verdicts give.
   Numbers in the running text around the blocks are not read.
   The fuller marks must be about the same sentences, and those verdicts refuse the same ones;
   the saved passages must mark exactly the sentences saved as marked.
5. Every block that rests on RAGTruth's marks, the first or the fuller ones, says in the block
   what those marks miss.
6. The worked example builds as documented (`scripts/demo.py`).

Exits 1 and names the step when any of them fails. What it can't do offline:
rebuild `ragtruth-test.csv`, `ragtruth-enhance.csv` and `ragtruth-spans.csv`, which needs the
datasets (`evals/invented-text/README.md`).
"""

from __future__ import annotations

import contextlib
import io
import re
import sys
from collections.abc import Callable, Collection
from fractions import Fraction
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
FOLDER = ROOT / "evals" / "invented-text"
sys.path[:0] = [str(ROOT), str(FOLDER), str(ROOT / "scripts")]

import answers  # noqa: E402
import demo  # noqa: E402
import detectors  # noqa: E402
import more  # noqa: E402
import pairs  # noqa: E402
import score  # noqa: E402

from core.profile.models import Fact  # noqa: E402


def _fixtures() -> dict[str, Any]:
    return yaml.safe_load((FOLDER / "fixtures.yaml").read_text(encoding="utf-8"))


def shipped_check() -> list[str]:
    data = _fixtures()
    facts = {
        name: Fact.model_validate(
            {
                "id": name,
                "kind": "experience_detail",
                "provenance": {"source": "user:fixture", "trust": "user_confirmed"},
                **body,
            }
        )
        for name, body in data["facts"].items()
    }
    wrong: list[str] = []
    for case in data["bullets"]:
        got = detectors.shipped(case["bullet"], [facts[case["fact"]]])
        if got != case["refused"]:
            wrong.append(f"{case['bullet']!r}: refused for {got}, by hand {case['refused']}")
    return wrong


def scoring() -> list[str]:
    data = _fixtures()["scoring"]
    rows = [
        {"source_id": r["source_id"], "marked": str(r["marked"]), "shipped": str(r["said"])}
        for r in data["rows"]
    ]
    summed = score.total(score.per_source(rows, "shipped").values()).rates()
    direct = score.count(rows, "shipped").rates()
    return [
        f"{name}: scored {direct[name]}, summed by source {summed[name]}, by hand {value}"
        for name, value in data["rates"].items()
        if abs(direct[name] - value) > 1e-9 or abs(summed[name] - value) > 1e-9
    ]


def answer_scoring() -> list[str]:
    data = _fixtures()["answers"]
    rows = [
        {
            "source_id": r["source_id"],
            "response_id": r["response_id"],
            "marked": str(marked),
            "shipped": str(said),
        }
        for r in data["rows"]
        for marked, said in r["sentences"]
    ]
    wrong: list[str] = []
    for detector, by_hand in data["rates"].items():
        parts = answers.by_source(rows, detector, score.verdict)
        rates = answers.total(parts.values()).rates()
        wrong += [
            f"{detector}, {name}: scored {rates[name]}, by hand {value}"
            for name, value in by_hand.items()
            if not abs(rates[name] - float(Fraction(value))) < 1e-9
        ]
    return wrong


def resume_bullets() -> list[str]:
    wrong: list[str] = []
    for name, fresh in (
        ("pairs.csv", pairs.judged(pairs.load())),
        ("more.csv", more.judged(pairs.load())),
    ):
        saved = score.load(FOLDER / name)
        if len(saved) != len(fresh):
            wrong.append(f"{name}: {len(saved)} saved, {len(fresh)} built now")
            continue
        both = zip(saved, fresh, strict=True)
        wrong += [f"{name}: {f['bullet']!r} differs" for s, f in both if s != f]
    return wrong


def readme_numbers() -> list[str]:
    try:
        made = score.saved_blocks()
    except ValueError as error:
        return [f"the saved sentences and marks do not fit: {error}"]
    wrong: list[str] = []
    for page, needed in score.PAGES.items():
        for name in score.mismatches(page.read_text(encoding="utf-8"), made, needed):
            wrong.append(f"{page.relative_to(ROOT).as_posix()}, block {name}")
    return wrong


# What a block must say when it rests on RAGTruth's own marks alone, and when it sets them beside
# the fuller ones. Written out here, not read from `score.LIMIT` and `score.LIMIT_BOTH`, so that
# emptying or softening those sentences fails too.
LIMIT_SAYS = (
    "counts only inventions that people marked",
    "found several times as many invented passages",
    "a refusal of an unmarked sentence may be right",
)
LIMIT_BOTH_SAYS = (
    "counts only inventions that are marked",
    "hold a third as many passages as the fuller ones",
    "a language model picked the 58% of answers",
    "two of their authors reviewed",
    "some inventions are probably still unmarked",
)
ON_BOTH_MARKS = {
    "headline",
    "ragtruth",
    "moved",
    "suited",
    "sentences",
    "flags",
    "answers",
    "differences",
}
_COMMENT = re.compile(r"<!--.*?(?:-->|$)", re.DOTALL)


def without_limit(page: str, unmarked: Collection[str]) -> list[str]:
    """Names of the page's measured blocks that lack the limit of the marks they use, but for
    those in `unmarked`, which use none. A new block needs the limit of the first marks until it
    is known to use others or none, and a limit inside an HTML comment, which no reader sees, is
    no limit."""
    return [
        name
        for name, text in score.found(page)
        if name not in unmarked
        and not all(
            words in _COMMENT.sub("", text)
            for words in (LIMIT_BOTH_SAYS if name in ON_BOTH_MARKS else LIMIT_SAYS)
        )
    ]


def marks_limit() -> list[str]:
    unmarked = score.pair_blocks(score.load(FOLDER / "pairs.csv"))
    return [
        f"{page.relative_to(ROOT).as_posix()}, block {name} does not say what the marks miss"
        for page in score.PAGES
        for name in without_limit(page.read_text(encoding="utf-8"), unmarked)
    ]


def worked_example() -> list[str]:
    said = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(said):
        code = demo.main([])
    return [said.getvalue().strip()] if code else []


STEPS: dict[str, Callable[[], list[str]]] = {
    "the shipped check, 13 bullets worked out by hand": shipped_check,
    "the scoring, 10 sentences worked out by hand": scoring,
    "the scoring of whole answers, 5 worked out by hand": answer_scoring,
    "every detector on the resume bullets, run again": resume_bullets,
    "measured numbers in both READMEs": readme_numbers,
    "the marks' limit beside every number that rests on them": marks_limit,
    "the worked example": worked_example,
}


def main() -> int:
    failed = False
    for name, step in STEPS.items():
        wrong = step()
        print(f"{'FAIL' if wrong else 'ok':4}  {name}")
        for line in wrong[:5]:
            print(f"      {line}")
        if len(wrong) > 5:
            print(f"      and {len(wrong) - 5} more")
        failed = failed or bool(wrong)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
