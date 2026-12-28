"""One command that checks what the README measures. No network, no model, no key.

    uv run python scripts/check.py

1. The shipped grounding check gives the answers worked out by hand in
   `evals/invented-text/fixtures.yaml`.
2. The scoring code gives the rates worked out by hand there, for sentences and for answers.
3. Run again now, every detector gives the verdicts saved in `pairs.csv` and `more.csv`.
4. Every measured block both READMEs must hold is there, and is what the saved verdicts give.
   The fuller marks must be about the same sentences, and those verdicts refuse the same ones;
   the saved passages must mark exactly the sentences saved as marked.
5. Every block that rests on RAGTruth's marks, the first or the fuller ones, says in the block
   what those marks miss.
6. The front page's passage on the second reader, between its two markers, is word for word what
   `second_reader_passage` makes of the saved answers in `evals/meaning/`. To change it, change it
   there.
7. `docs/how-it-works.md` and `docs/limitations.md` hold the phrases of `second_reader_docs`, with
   the counts of the same answers and of the earlier tries in `docs/example/read-again-tries.json`.
   The rest of what they say of the second reader is not read.
8. Outside of its measured block the front page says one thing of worked-out percentages, and
   `more.csv` shows it. It looks for the word "percentage", so other words for one get past it.
9. The front page's section on how well the check works opens with its measured block, summary
   included, and no text outside of that block has the words of `_COMPARES`. That is a short
   list: it stops the usual comparisons ("better than a lookup"), not every way to make one.
10. Every other number in digits on the front page stands in a phrase of `PHRASES`, and the words
    given there in the file they are from: the worked example's output, `docs/install.md` or
    `docs/limitations.md`. Numbers in words are not read, nor those in the other pages' text.
11. What the front page and `docs/limitations.md` say of Claude without callback, and of who has
    used it, stands word for word as in `SAID`, and the files named there still show it. The runs
    themselves are not in the repository, only their scores in `evals/README.md`.
12. The worked example runs as documented (`scripts/demo.py`).

Exits 1 and names the step when any of them fails. What it can't do offline:
rebuild `ragtruth-test.csv`, `ragtruth-enhance.csv` and `ragtruth-spans.csv`, which needs the
datasets (`evals/invented-text/README.md`).
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import re
import sys
from collections.abc import Callable, Collection
from fractions import Fraction
from pathlib import Path
from types import ModuleType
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
LIMIT_FULLER_SAYS = (
    "counts only inventions that are marked",
    "The first marks miss many",
    "language model then picked 58% of the answers",
    "the others keep the first marks",
    "some inventions are probably still unmarked",
)
ON_FULLER_MARKS = {"headline"}
ON_BOTH_MARKS = {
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

    def needed(name: str) -> tuple[str, ...]:
        if name in ON_FULLER_MARKS:
            return LIMIT_FULLER_SAYS
        return LIMIT_BOTH_SAYS if name in ON_BOTH_MARKS else LIMIT_SAYS

    return [
        name
        for name, text in score.found(page)
        if name not in unmarked
        and not all(words in _COMMENT.sub("", text) for words in needed(name))
    ]


def marks_limit() -> list[str]:
    unmarked = score.pair_blocks(score.load(FOLDER / "pairs.csv"))
    return [
        f"{page.relative_to(ROOT).as_posix()}, block {name} does not say what the marks miss"
        for page in score.PAGES
        for name in without_limit(page.read_text(encoding="utf-8"), unmarked)
    ]


def _second_reader_scores() -> ModuleType:
    """`evals/meaning/score.py`, under another name than the `score` imported above."""
    folder = ROOT / "evals" / "meaning"
    spec = importlib.util.spec_from_file_location("meaning_score", folder / "score.py")
    if spec is None or spec.loader is None:
        raise ImportError(f"{folder / 'score.py'} can't be loaded")
    for name in ("bullets", "run", "fragments"):  # those loaded from another folder
        sys.modules.pop(name, None)
    module = importlib.util.module_from_spec(spec)
    sys.modules["meaning_score"] = module
    sys.path.insert(0, str(folder))
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(folder))
    return module


SECOND_READER = ("<!-- second-reader -->", "<!-- /second-reader -->")


def _times(share: Any) -> str:
    return "every time" if share.part == share.whole else f"{share.part} times"


def second_reader_passage() -> str:
    """What the front page says of the second reader, from the answers saved in the repository.
    The words around the numbers are held to them too: it raises when they no longer fit."""
    meaning = _second_reader_scores()
    sets = meaning.bullets
    sonnet, opus = meaning.MODELS

    def found(round_: int, model: str, number: str, name: str) -> Any:
        rows = meaning.scored(round_, model, number).rows
        return meaning.found([x for x in rows if x.bullet.set == name])

    grouped = {
        m: [found(sets.FRAGMENTS, m, p, "partial") for p in meaning.PASSES] for m in meaning.MODELS
    }
    alone = {m: found(sets.FRAGMENTS_ALONE, m, "1", "partial") for m in meaning.MODELS}
    example = {m: found(sets.REPEAT, m, "1", "example") for m in meaning.MODELS}
    if any(x.part != x.whole for x in (*grouped[sonnet], *grouped[opus], alone[opus])):
        raise ValueError("a line was missed where the front page says that all were named")

    built = sets.groups(sets.build(sets.FRAGMENTS))
    lines = [x for group in built.values() for x in group if x.set == "partial" and x.changed]
    (size,) = {len(group) for group in built.values()}
    left = alone[opus].whole
    if len(lines) - left != 1:
        raise ValueError("the program refuses another number of the lines than one")
    return (
        "For the first of these, a second Claude, on Opus if your plan has it, reads every line "
        "again beside its facts, and the report lists the lines to look at. That is a model's "
        "advice: it misses changes, and it can name a line that is fine. It was tried on "
        f"{len(lines)} made-up facts, written as resume fragments like most that callback keeps, "
        "each with a line that says more than the fact does. The program refused one of these "
        f"lines. {meaning.MODELS[opus]} named all {left} others. {meaning.MODELS[sonnet]} did too "
        f"in groups of {size} lines, but found {alone[sonnet].part} of {alone[sonnet].whole} when "
        "each stood alone among faithful lines. These were clear cases; real ones can be harder to "
        f'see. Asked {example[opus].whole} times about "Migrated 14 reporting jobs" above, Opus '
        f"named it {_times(example[opus])} and Sonnet {_times(example[sonnet])} "
        "([how it was measured](evals/meaning/README.md))."
    )


def second_reader_docs() -> list[str]:
    """The same counts where other pages give them, and those of the earlier tries."""
    meaning = _second_reader_scores()
    sets = meaning.bullets
    alone, example = (
        [meaning.found(meaning.scored(n, m, "1").rows) for m in meaning.MODELS]
        for n in (sets.FRAGMENTS_ALONE, sets.REPEAT)
    )
    saved = json.loads((ROOT / "docs/example/read-again-tries.json").read_text(encoding="utf-8"))
    tries: dict[str, list[bool]] = {model: [] for model in meaning.MODELS}
    for one in saved["tries"]:
        first = one["answer"].splitlines()[0]
        tries[one["model"]].append(first != f"1 | {meaning.NOTHING}")
    sonnet, opus = (f"{sum(x)} of {len(x)}" for x in tries.values())
    often = [_times(x) for x in example]
    wanted = {
        "docs/how-it-works.md": (
            f"Asked {example[0].whole} times about the six lines of this resume, Opus 5.6 named "
            f"the bullet {often[1]} and Sonnet 5.6 {often[0]} (",
            f"Opus named it in {opus} and Sonnet in {sonnet} (",
        ),
        "docs/limitations.md": (
            f"Opus named all {alone[1].part} overstated lines that the program lets through; "
            f"Sonnet did too in groups of 15, but found {alone[0].part} of {alone[0].whole} when",
            f"was asked {example[0].whole} times: Opus named it {often[1]} and Sonnet {often[0]}.",
            f"it was {opus} and {sonnet} (",
        ),
    }
    return [
        f"{name} should say: {words}"
        for name, phrases in wanted.items()
        for words in phrases
        if words not in " ".join((ROOT / name).read_text(encoding="utf-8").split())
    ]


def second_reader() -> list[str]:
    page = (ROOT / "README.md").read_text(encoding="utf-8")
    start, end = SECOND_READER
    if page.count(start) != 1 or page.count(end) != 1:
        return [f"README.md must hold {start} and {end} once each"]
    said = page.partition(start)[2].partition(end)[0]
    try:
        wanted = second_reader_passage()
    except ValueError as error:
        return [str(error)]
    return [] if " ".join(said.split()) == wanted else [f"README.md should say: {wanted}"]


def percentages() -> list[str]:
    """The front page's one sentence by hand about worked-out percentages. A page that says more
    of them outside of its measured block, or data that shows something else, fails."""
    rows = [x for x in score.load(FOLDER / "more.csv") if x["kind"] == "percent_reused"]
    let_in = sum(x["shipped"] == "0" for x in rows)
    refused = sum(x["no_derived"] == "1" for x in rows)
    if not rows or let_in != len(rows) or refused < 0.9 * len(rows):
        return ["more.csv no longer shows when a percentage said of something else passes"]
    said = (
        "Where a fact allows a percentage to be worked out from its figures, that percentage "
        "passes even in a line about something else."
    )
    page = (ROOT / "README.md").read_text(encoding="utf-8")
    for _, block in score.found(page):
        page = page.replace(block, "")
    page = " ".join(page.split())
    if page.count(said) != 1:
        return [f"README.md should say once: {said}"]
    more = re.search(r"percentage", page.replace(said, ""), re.IGNORECASE)
    return ["README.md says more of percentages outside of the measured block"] if more else []


MEASURED = "## How well the check works"
_COMPARES = re.compile(
    r"look-?\s?ups?|word\s+search|(?:better|worse)\s+(?:\w+\s+)?than|beats|outperforms",
    re.IGNORECASE,
)


def summary_is_measured() -> list[str]:
    page = (ROOT / "README.md").read_text(encoding="utf-8")
    above = page.partition(f"\n{MEASURED}\n")[2].partition("<!-- measured:headline -->")
    wrong: list[str] = []
    if not above[1] or above[0].strip():
        wrong.append(f'README.md: "{MEASURED}" must open with the measured block "headline"')
    for _, text in score.found(page):
        page = page.replace(text, "")
    if found := _COMPARES.search(page):
        wrong.append(
            f'README.md compares outside of the measured block: "{" ".join(found[0].split())}"'
        )
    return wrong


_NUMBER = re.compile(r"\d[\d,.]*\d|\d")
# What the front page says with a number outside of what the steps above read, and the file and
# words it rests on. The words count: "2.1.295" and "140 MB" stand in install.md too, about
# something else.
PHRASES = {
    "older than 2.1.275": ("docs/install.md", "older than 2.1.275"),
    "about 80 MB": ("docs/install.md", "about 80 MB"),
    "one within 0.5% of yours": ("docs/limitations.md", "within 0.5% of a cited one"),
    '"1M" for 1,400,000': ("docs/limitations.md", '"1M" for 1,400,000'),
    'an invented "40%"': ("docs/images/demo.txt", "Cut reporting costs 40% by"),
    'such as the "40%" above': ("docs/images/demo.txt", "Cut reporting costs 40% by"),
    '"Migrated 14 reporting jobs"': ("docs/images/demo.txt", '"Migrated 14 reporting jobs"'),
    '"Helped with the migration of 14 reporting jobs"': (
        "docs/images/demo.txt",
        '"Helped with the migration of 14 reporting jobs',
    ),
}


def loose_numbers() -> list[str]:
    """Numbers on the front page that no step above reads and no phrase of `PHRASES` holds, and
    phrases that their file doesn't say."""
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    for _, block in score.found(text):
        text = text.replace(block, "")
    before, _, rest = text.partition(SECOND_READER[0])  # read whole by `second_reader`
    text = before + rest.partition(SECOND_READER[1])[2]
    text = re.sub(r"^\d\. ", "", text, flags=re.MULTILINE)  # the steps of a numbered list
    page = " ".join(text.split())
    wrong: list[str] = []
    for phrase, (name, words) in PHRASES.items():
        if phrase not in page:
            continue
        if words not in " ".join((ROOT / name).read_text(encoding="utf-8").split()):
            wrong.append(f'README.md: {name} does not say "{words}"')
        page = re.sub(rf"(?<![\d.,]){re.escape(phrase)}(?![\d.,]*\d)", "", page)
    for model in _second_reader_scores().MODELS.values():  # their names hold a number
        page = re.sub(rf"{re.escape(model)}(?![\d.]*\d)", "", page)
    return wrong + [
        f"README.md: {number} stands in no phrase this step knows"
        for number in dict.fromkeys(_NUMBER.findall(page))
    ]


# What a skeptic asks first, answered with numbers in words, which `loose_numbers` doesn't read: the
# page, what it must say once, and the file and words it rests on.
_SCORES = (
    "Three runs per case per arm, Claude Code 2.1.280, in September 2026, on the skill as it was "
    "before 0.2.0.",
    "| `no-fabrication` | 1.00 | 1.00 | 0 |",
)
_NONE_OF_THEM = (
    "facts lacked, and Claude put none of them in the resume, with callback or without ("
)
SAID: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    (
        "README.md",
        "Nor is it known how often Claude invents something without callback: in three small test "
        "runs each way, on an earlier version, a posting asked for skills and numbers that the "
        f"person's {_NONE_OF_THEM}",
        "evals/README.md",
        _SCORES,
    ),
    (
        "docs/limitations.md",
        "In three small runs each way on an earlier version, a posting asked for skills and "
        f"numbers that the {_NONE_OF_THEM}",
        "evals/README.md",
        _SCORES,
    ),
    (
        "README.md",
        "one real resume built with it is on record, and no outside users.",
        "docs/limitations.md",
        ("One real resume built with it is on record, and no outside users.",),
    ),
)


def said_in_words() -> list[str]:
    def text(name: str) -> str:
        return " ".join((ROOT / name).read_text(encoding="utf-8").split())

    wrong = [
        f"{page} should say once: {said}"
        for page, said, _, _ in SAID
        if text(page).count(said) != 1
    ]
    return wrong + [
        f'{page}: {name} does not say "{one}"'
        for page, _, name, words in SAID
        for one in words
        if one not in text(name)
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
    "what the front page says of the second reader": second_reader,
    "the second reader's numbers in docs/": second_reader_docs,
    "what the front page says of worked-out percentages": percentages,
    "the front page's summary is the measured one": summary_is_measured,
    "every other number in digits on the front page": loose_numbers,
    "what the front page says of Claude without callback, and of use": said_in_words,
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
