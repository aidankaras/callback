"""Turn saved verdicts into the numbers the README prints.

    uv run python evals/invented-text/score.py            # print every block
    uv run python evals/invented-text/score.py --write    # put them into README.md

Needs no network and no text: `ragtruth-test.csv` holds ids, offsets and
verdicts, `ragtruth-enhance.csv` what fuller marks on the same sentences change,
`ragtruth-spans.csv` the places of the marked passages of both sets,
`pairs.csv` the synthetic bullets. Every measured figure in both READMEs stands
between `<!-- measured:NAME -->` markers and is compared with this output by
`scripts/check.py`.
"""

from __future__ import annotations

import argparse
import csv
import random
import re
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import astuple, dataclass
from pathlib import Path

import answers
import pairs as resume_bullets

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
# The pages with measured numbers, and the blocks each must hold.
PAGES = {
    ROOT / "README.md": ("headline",),
    HERE / "README.md": (
        "ragtruth",
        "moved",
        "suited",
        "sentences",
        "flags",
        "answers",
        "differences",
        "tasks",
        "parts",
        "implicit",
        "seen",
        "rules",
        "declared",
        "changes",
        "true_forms",
        "wordings",
        "order",
        "model_line",
        "entailment",
        "model_size",
        "model",
    ),
}
MODEL_ROWS = HERE / "entailment-ragtruth.csv"

# Ends every block that rests on RAGTruth's own marks alone. README.md in this folder has the
# sources.
LIMIT = (
    '**Limit:** "caught" counts only inventions that people marked. Later marking found several '
    "times as many invented passages, so a refusal of an unmarked sentence may be right."
)
# Ends every block that sets RAGTruth's own marks, the first ones, beside the fuller ones.
LIMIT_BOTH = (
    '**Limit:** "caught" counts only inventions that are marked. The first marks hold a third as '
    "many passages as the fuller ones. For the fuller ones a language model picked the 58% of "
    "answers that two of their authors reviewed; the rest kept the first marks, so some "
    "inventions are probably still unmarked."
)

# Ends the front page's block, which uses the fuller marks alone.
LIMIT_FULLER = (
    '**Limit:** "caught" counts only inventions that are marked. The first marks miss many. A '
    "language model then picked 58% of the answers for two people to look at again; the others "
    "keep the first marks, so some inventions are probably still unmarked."
)

# The share of new words above which the word-novelty baseline refuses. Chosen
# on the training split so that it refuses as many unmarked sentences there as
# the shipped check does (`protocol.md`).
NOVELTY_LIMIT = 0.77
RESAMPLES = 2000
TASKS = {"Data2txt": "facts to prose", "Summary": "news summary", "QA": "question answering"}

Saved = dict[str, str]


@dataclass(frozen=True)
class Counts:
    """Sentences, by whether people marked them and whether the detector refused them."""

    marked: int = 0
    unmarked: int = 0
    caught: int = 0
    wrongly_refused: int = 0
    pointing: int = 0

    def __add__(self, other: Counts) -> Counts:
        return Counts(
            self.marked + other.marked,
            self.unmarked + other.unmarked,
            self.caught + other.caught,
            self.wrongly_refused + other.wrongly_refused,
            self.pointing + other.pointing,
        )

    @property
    def refused(self) -> int:
        return self.caught + self.wrongly_refused

    def rates(self) -> dict[str, float]:
        def share(part: int, whole: int) -> float:
            return part / whole if whole else float("nan")

        return {
            # Of the sentences people marked, the share refused.
            "recall": share(self.caught, self.marked),
            # The same, counting only refusals that point at the marked words.
            "located": share(self.pointing, self.marked),
            # Of the sentences refused, the share people marked.
            "precision": share(self.caught, self.refused),
            # Of the sentences refused, the share where a refused word stands
            # inside the marked words.
            "pointing": share(self.pointing, self.refused),
            # Of the sentences nobody marked, the share refused.
            "false_refusals": share(self.wrongly_refused, self.unmarked),
            "prevalence": share(self.marked, self.marked + self.unmarked),
        }


def verdict(row: Saved, detector: str, limit: float = NOVELTY_LIMIT) -> int:
    """0 let through, 1 refused, 2 refused and pointing inside a marked span."""
    if detector != "novelty":
        return int(row[detector])
    if float(row["novelty"]) <= limit:
        return 0
    return 2 if row["novelty_inside"] == "1" else 1


def count(rows: Iterable[Saved], detector: str, *, marked: str = "marked") -> Counts:
    total = [0, 0, 0, 0, 0]
    for row in rows:
        said = verdict(row, detector)
        if row[marked] == "1":
            total[0] += 1
            total[2] += said > 0
        else:
            total[1] += 1
            total[3] += said > 0
        total[4] += said == 2
    return Counts(*total)


def per_source(rows: Iterable[Saved], detector: str) -> dict[str, Counts]:
    groups: dict[str, list[Saved]] = defaultdict(list)
    for row in rows:
        groups[row["source_id"]].append(row)
    return {sid: count(group, detector) for sid, group in groups.items()}


def total(parts: Iterable[Counts]) -> Counts:
    return sum(parts, Counts())


def percentile_interval(values: Sequence[float]) -> tuple[float, float]:
    ordered = sorted(values)
    return ordered[int(0.025 * len(ordered))], ordered[int(0.975 * len(ordered)) - 1]


def intervals(
    rows: Sequence[Saved], detectors: Sequence[str]
) -> dict[str, dict[str, tuple[float, float]]]:
    """95% intervals per detector and rate, and for shipped minus lookup.

    Whole sources are resampled, because the answers written from one source,
    and the sentences in them, are not independent. Every detector is scored
    on the same resamples, so the difference is a paired one.
    """
    grouped = {d: per_source(rows, d) for d in detectors}
    ids = sorted(grouped[detectors[0]])
    plain = {d: [astuple(grouped[d][i]) for i in ids] for d in detectors}
    rng = random.Random(0)
    drawn: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for _ in range(RESAMPLES):
        picked = rng.choices(range(len(ids)), k=len(ids))
        rates = {
            d: Counts(*map(sum, zip(*(plain[d][i] for i in picked), strict=True))).rates()
            for d in detectors
        }
        for d, by_rate in rates.items():
            for name, value in by_rate.items():
                drawn[d][name].append(value)
        if "shipped" in rates and "lookup" in rates:
            for name, value in rates["shipped"].items():
                drawn["shipped-lookup"][name].append(value - rates["lookup"][name])
    return {
        d: {name: percentile_interval(values) for name, values in by_rate.items()}
        for d, by_rate in drawn.items()
    }


def changed_words(text: str, source: str) -> int:
    """How many words stand in only one of a bullet and its fact: the order the
    review list would use. Words that only join others are left out."""
    joining = {"a", "an", "the", "and", "to", "of", "in", "it", "was"}

    def words(value: str) -> set[str]:
        return set(re.findall(r"[a-z0-9][\w,+#.%-]*(?<![.,])", value.casefold())) - joining

    return len(words(text) ^ words(source))


def ranking(pairs: Sequence[Saved], sources: dict[str, str]) -> tuple[float, int, int]:
    """How often a changed bullet that was let through has more changed words
    than a true one that was let through; ties count half. Half is chance."""
    passed = [p for p in pairs if p["shipped"] == "0"]
    changed = [
        changed_words(p["bullet"], sources[p["fact"]]) for p in passed if p["supported"] == "0"
    ]
    true = [changed_words(p["bullet"], sources[p["fact"]]) for p in passed if p["supported"] == "1"]
    wins = sum((c > t) + 0.5 * (c == t) for c in changed for t in true)
    return wins / (len(changed) * len(true)), len(changed), len(true)


def load(path: Path) -> list[Saved]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _pct(value: float) -> str:
    return f"{100 * value:.0f}%"


def _points(value: float, bounds: tuple[float, float]) -> str:
    return f"{100 * value:+.1f} [{100 * bounds[0]:+.1f}, {100 * bounds[1]:+.1f}]"


def _with(value: float, bounds: tuple[float, float]) -> str:
    return f"{100 * value:.1f}% [{100 * bounds[0]:.1f}, {100 * bounds[1]:.1f}]"


NAMES = {
    "shipped": "callback's check",
    "lookup": "plain lookup",
    "novelty": "word novelty",
    "no_rounding": "callback without rounding",
    "no_name_forms": "callback without name forms",
    "no_claim_words": "callback without claim words",
}
MODEL = "small entailment model"


def with_model(rows: Sequence[Saved]) -> list[Saved]:
    """The saved sentences the small model was also asked about, with its answer."""
    said = {(x["response_id"], x["start"]): x["entailment"] for x in load(MODEL_ROWS)}
    keyed = ((x, said.get((x["response_id"], x["start"]))) for x in rows)
    return [{**x, "entailment": answer} for x, answer in keyed if answer is not None]


def remarked(rows: Sequence[Saved], new: Sequence[Saved]) -> list[Saved]:
    """The saved sentences with the fuller marks in place of the first. Refuses marks that are
    not about the same sentences in the same order, or verdicts that refuse other sentences."""
    if len(rows) != len(new):
        raise ValueError(f"{len(rows)} sentences saved, {len(new)} marked again")
    out: list[Saved] = []
    for row, again in zip(rows, new, strict=True):
        where = f"answer {row['response_id']}, sentence at {row['start']}"
        if any(row[k] != again[k] for k in ("response_id", "start")):
            raise ValueError(f"{where}: the new marks are about another sentence")
        if any((row[d] == "0") != (again[d] == "0") for d in ("shipped", "lookup")):
            raise ValueError(f"{where}: refused in one file only")
        kept = {k: row[k] for k in ("task", "source_id", "end", "novelty")}
        out.append({**kept, **again})
    return out


def blocks(
    rows: Sequence[Saved], pairs: Sequence[Saved], new: Sequence[Saved], spans: Sequence[Saved]
) -> dict[str, str]:
    """Every measured passage of the READMEs, by name.

    Whatever is not built from the resume bullets alone rests on people's marks, so it ends
    with the limit of the marks it uses.
    """

    def ending(texts: dict[str, str], limit: str) -> dict[str, str]:
        return {
            name: f"{text}\n\n{limit}" if text.startswith("|") else f"{text} {limit}"
            for name, text in texts.items()
        }

    on_both = both_marks_blocks(rows, new, spans)
    return {
        **ending({"headline": on_both.pop("headline")}, LIMIT_FULLER),
        **ending(on_both, LIMIT_BOTH),
        **ending(ragtruth_blocks(rows), LIMIT),
        **pair_blocks(pairs),
    }


COMPARED = {
    "shipped": "callback's check",
    "lookup": "plain lookup",
    "novelty": "word novelty",
    answers.AT_RANDOM: "as many refusals, placed at random",
}


def _moved(rows: Sequence[Saved], again: Sequence[Saved]) -> str:
    """How many sentences, and how many refusals, the fuller marks count otherwise."""

    def tally(first: str, fuller: str | None = None, *, refused: bool = False) -> int:
        return sum(
            a["marked"] == first
            and fuller in (None, b["marked"])
            and (not refused or a["shipped"] != "0")
            for a, b in zip(rows, again, strict=True)
        )

    gained, lost = tally("0", "1"), tally("1", "0")
    fuller = gained + tally("1", "1")
    wrong, now_held = tally("0", refused=True), tally("0", "1", refused=True)
    return (
        f"Of the {fuller:,} sentences with a fuller mark, {gained:,} ({_pct(gained / fuller)}) "
        f"have none of the first marks; {lost:,} of the {tally('1'):,} with a first mark lost it. "
        f"Of the {wrong:,} refusals by callback's check that the first marks count as wrong, "
        f"{now_held:,} ({_pct(now_held / wrong)}) hold a fuller mark; "
        f"{tally('1', '0', refused=True):,} of the {tally('1', refused=True):,} they count as "
        f"right no longer do."
    )


def _overlap_the_marked(part: Sequence[Saved], spans: Sequence[Saved], name: str) -> None:
    """Refuses passages that don't mark exactly the sentences saved as marked."""
    places: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for x in spans:
        places[x["response_id"]].append((int(x["start"]), int(x["end"])))
    for row in part:
        start, end = int(row["start"]), int(row["end"])
        hit = any(a < end and b > start for a, b in places[row["response_id"]])
        if hit != (row["marked"] == "1"):
            where = f"answer {row['response_id']}, sentence at {start}"
            raise ValueError(f"{where}: the {name} marks and their passages disagree")


def _suited(marks: dict[str, Sequence[Saved]], spans: Sequence[Saved]) -> str:
    """What kind of passage the fuller marks add, and who refuses the sentences they add."""
    seen: list[str] = []
    for name, part in marks.items():
        passages = [x for x in spans if x["marks"] == name]
        _overlap_the_marked(part, passages, name)
        share = sum(x["visible"] == "1" for x in passages) / len(passages)
        seen.append(f"{_pct(share)} of the {len(passages):,} passages of the {name} marks")
    both = zip(marks["first"], marks["fuller"], strict=True)
    added = [b for a, b in both if (a["marked"], b["marked"]) == ("0", "1")]
    detectors = ("novelty", "shipped", "lookup")
    bounds = intervals(added, detectors)
    said = [
        f"{COMPARED[d]} refuses " + _with(count(added, d).rates()["recall"], bounds[d]["recall"])
        for d in detectors
    ]
    return (
        f"A digit, or a capitalised word after the first word, stands in {seen[0]} and in "
        f"{seen[1]}. Of the {len(added):,} sentences that only the fuller marks mark, "
        f"{said[0]}, {said[1]} and the {said[2]}."
    )


def _fits(holds: bool, words: str) -> str:
    """`words`, which say in prose what the numbers beside them show; refused if they don't."""
    if not holds:
        raise ValueError(f"the saved verdicts no longer show this: {words}")
    return words


# callback's check on facts that don't declare a percentage (`derived`), as most don't: the skill
# has Claude write that field rarely. Every fact of `pairs.py` declares one, so the column
# "shipped" shows what happens when it is there. Nothing else differs between the two.
ORDINARY = "no_derived"


def _headline(rates: dict[str, dict[str, float]], sentences: int, lookup: str) -> str:
    """The front page's one passage: in a sentence or two what the check is good for, then the
    resume lines, then the text people marked, by the fuller marks alone.

    The prose is held to the data as the numbers are: `_fits` refuses a claim they don't show."""
    pairs, more = load(HERE / "pairs.csv"), load(HERE / "more.csv")

    def tally(rows: Iterable[Saved]) -> dict[str, tuple[int, int]]:
        """Of these lines, how many each detector refused. The two sets share some lines; each
        counts once."""
        by_line = {x["bullet"]: x for x in rows}
        return {
            d: (sum(int(x[d]) for x in by_line.values()), len(by_line))
            for d in ("shipped", ORDINARY, "lookup")
        }

    def lines(
        rows: Iterable[Saved], *kinds: str, true: bool = False, listed: bool = False
    ) -> dict[str, tuple[int, int]]:
        return tally(
            x
            for x in rows
            if x["kind"] in kinds
            and (x.get("supported", "0") == "1") == true
            and (x.get("part") == "listed") == listed
        )

    numbers, tools = lines(pairs, "quantity"), lines(pairs, "tool")
    phrases = lines(more, *MEANINGS, listed=True)
    meaning = lines((*pairs, *more), *MEANINGS)
    near = lines(more, "figure_off")
    short = lines(pairs, "rounded", "short_name", true=True)
    percent = lines(pairs, "percent", true=True)
    misused = lines(more, "percent_direction", "percent_reused")
    table = ["| The line | callback refused | Plain word lookup refused |", "|---|---|---|"]
    for label, t in {
        "**False:** a clearly wrong number": numbers,
        "**False:** another tool": tools,
        '**False:** a claim phrase on callback\'s list, such as "led a team"': phrases,
        '**False:** other words changed who did it, the direction, a "not" or the scope': meaning,
        "**False:** a number 0.4% off": near,
        "**True:** a rounded number, or a tool's short name": short,
        "**True:** a percentage worked out from the fact's two numbers": percent,
    }.items():
        cells = " | ".join(f"{t[d][0]} of {t[d][1]}" for d in (ORDINARY, "lookup"))
        table.append(f"| {label} | {cells} |")

    def refused(detector: str, *kinds: dict[str, tuple[int, int]]) -> float:
        return sum(k[detector][0] for k in kinds) / sum(k[detector][1] for k in kinds)

    here, there = (refused(d, numbers, tools) for d in (ORDINARY, "lookup"))
    asked = load(HERE / "entailment.csv")
    turned = [
        int(x["entailment"]) for x in asked if x["kind"] in ("direction", "negation", "scope")
    ]
    percents = [int(x["entailment"]) for x in asked if x["kind"] == "percent"]
    doer = [int(x["entailment"]) for x in asked if x["kind"] == "ownership"]
    caught = {d: _pct(rates[d]["caught"]) for d in ("shipped", "lookup", "novelty")}
    one = resume_bullets.load()[0]
    let_in = misused["shipped"][1] - misused["shipped"][0]
    return "\n".join(
        [
            _fits(
                here > 0.95 and there >= here - 0.02,
                "The check is good at clearly wrong numbers and swapped tools, and a plain word "
                "lookup, which only asks whether a number or a capitalised word stands in the "
                "facts, does as well there.",
            )
            + " "
            + _fits(
                refused("shipped", meaning) == 0,
                "Beyond the phrases on its list, it noticed no change of meaning.",
            ),
            "",
            f"**Made-up resume lines.** Templates turned {len(resume_bullets.load())} invented "
            "facts into lines, some true, some with one thing changed:",
            "",
            *table,
            "",
            _fits(
                refused(ORDINARY, phrases) == 1
                and refused("lookup", phrases) == 0
                and refused(ORDINARY, short) < 0.1
                and refused("lookup", short) > 0.9,
                "callback adds two things to the lookup: it refuses the claim phrases on its "
                "list, and it lets through most true lines with a rounded number or a tool's "
                "short name.",
            )
            + " "
            + _fits(
                refused(ORDINARY, near) == 0 and refused("lookup", near) == 1,
                "In return it misses a number that is slightly off.",
            ),
            "",
            _fits(
                refused(ORDINARY, percent) > 0.9 and refused("shipped", percent) == 0,
                f'Say your fact has "from {one.a} to {one.b}" and Claude writes "by '
                f'{round(100 * abs(one.b - one.a) / one.a)}%". callback refuses that, though it is '
                "right, unless the fact itself allows the percentage to be worked out, and Claude "
                "is told to write that rarely.",
            )
            + f" Where every fact allowed it, callback refused {percent['shipped'][0]} of "
            f"{percent['shipped'][1]} such true lines, but let through {let_in} of "
            f"{misused['shipped'][1]} false ones, which gave the right percentage for something "
            "else or swapped rise and fall.",
            "",
            "For comparison, a small open language model, no part of callback, refused "
            f"{sum(turned)} of {len(turned)} lines with a "
            f'changed direction, "not" or scope, {sum(doer)} of {len(doer)} where only who did it '
            f"changed, and {sum(percents)} of {len(percents)} true percentages.",
            "",
            f"**Other text.** {sentences:,} sentences that language models wrote for web answers, "
            "news summaries and business descriptions, not resumes, in which people marked what "
            f"was invented. Of the sentences with an invention, callback caught "
            f"**{caught['shipped']}**, the plain lookup {caught['lookup']}, and "
            f"a rule that only counts new words {caught['novelty']}. "
            + _fits(
                lookup == "no better",
                f"As many refusals placed at random would have caught "
                f"{_pct(rates[answers.AT_RANDOM]['caught'])}. Of callback's refusals, "
                f"{_pct(rates['shipped']['held'])} were of a sentence with a marked invention. "
                "Overall it did no better than the lookup.",
            ),
        ]
    )


def both_marks_blocks(
    rows: Sequence[Saved], new: Sequence[Saved], spans: Sequence[Saved]
) -> dict[str, str]:
    """The passages that use the fuller marks, the front page's alone and the others beside the
    first ones, before their limit."""
    marks: dict[str, Sequence[Saved]] = {"first": rows, "fuller": remarked(rows, new)}
    by_source = {
        m: {d: answers.by_source(part, d, verdict) for d in COMPARED} for m, part in marks.items()
    }
    sums = {m: {d: answers.total(p.values()) for d, p in by_source[m].items()} for m in marks}
    rates = {m: {d: t.rates() for d, t in sums[m].items()} for m in marks}
    bounds = {m: answers.intervals(by_source[m]) for m in marks}

    def table(
        columns: dict[str, str],
    ) -> str:
        """One row per detector, each rate by the first and then by the fuller marks. A random
        refusal is for no word, so it has no rate at the marked words."""
        lines = [
            "| | " + " | ".join(f"{c}, {m} marks" for c in columns.values() for m in marks) + " |",
            "|---" * (1 + 2 * len(columns)) + "|",
        ]
        for d, label in COMPARED.items():
            cells = [
                ""
                if d == answers.AT_RANDOM and "inside" in k
                else _with(rates[m][d][k], bounds[m][d][k])
                for k in columns
                for m in marks
            ]
            lines.append(f"| {label} | " + " | ".join(cells) + " |")
        return "\n".join(lines)

    lookup = [
        answers.reading(gap["caught"], gap["unmarked_refused"])
        for gap in (bounds[m]["shipped-lookup"] for m in marks)
    ]
    out = {
        "headline": _headline(rates["fuller"], sums["fuller"]["shipped"].sentences, lookup[1]),
        "moved": _moved(rows, marks["fuller"]),
        "suited": _suited(marks, spans),
        "ragtruth": table({"caught": "Caught", "held": "Refusals that held one"}),
        "sentences": table(
            {
                "caught": "Caught",
                "caught_inside": "Caught at the marked words",
                "unmarked_refused": "Unmarked refused",
            }
        ),
        "flags": table({"held": "On a marked sentence", "inside": "At the marked words"}),
    }
    lines = [
        "| | Marks | Answers with a marked invention | Blocked | Of those, refused at a marked "
        "sentence | Answers without one | Blocked |",
        "|---" * 7 + "|",
    ]
    for d, label in COMPARED.items():
        for m in marks:
            t, r, i = sums[m][d], rates[m][d], bounds[m][d]
            lines.append(
                f"| {label} | {m} | {t.answers:,} | {_with(r['blocked'], i['blocked'])} "
                f"| {_with(r['blocked_there'], i['blocked_there'])} "
                f"| {t.clean:,} | {_with(r['clean_blocked'], i['clean_blocked'])} |"
            )
    out["answers"] = "\n".join(lines)
    lines = [
        "| callback's check minus | Marks | Caught | Refusals that held one | Unmarked refused |",
        "|---" * 5 + "|",
    ]
    for d, label in COMPARED.items():
        if d == "shipped":
            continue
        for m in marks:
            cells = [
                _points(rates[m]["shipped"][k] - rates[m][d][k], bounds[m][f"shipped-{d}"][k])
                for k in ("caught", "held", "unmarked_refused")
            ]
            lines.append(f"| {label} | {m} | " + " | ".join(cells) + " |")
    lines += [
        "",
        f"Against the plain lookup, by the rule set beforehand: {lookup[0]} on the first marks, "
        f"{lookup[1]} on the fuller ones.",
    ]
    out["differences"] = "\n".join(lines)
    return out


def ragtruth_blocks(rows: Sequence[Saved]) -> dict[str, str]:
    """The passages that use RAGTruth's own marks alone, before their limit is added."""
    out: dict[str, str] = {}
    got = {d: count(rows, d) for d in NAMES}
    tasks = [
        "| Text | Sentences | With a marked invention | Caught | Refusals that held one "
        "| Unmarked refused |",
        "|---|---|---|---|---|---|",
    ]
    for key, label in TASKS.items():
        part = [x for x in rows if x["task"] == key]
        c = count(part, "shipped")
        b = intervals(part, ("shipped",))["shipped"]
        t = c.rates()
        tasks.append(
            f"| {label} | {c.marked + c.unmarked:,} | {_pct(t['prevalence'])} "
            f"| {_with(t['recall'], b['recall'])} | {_with(t['precision'], b['precision'])} "
            f"| {_with(t['false_refusals'], b['false_refusals'])} |"
        )
    out["tasks"] = "\n".join(tasks)
    parts = [
        "| | Marked inventions caught | Refusals that held a marked one "
        "| Unmarked sentences refused |",
        "|---|---|---|---|",
    ]
    for d in ("shipped", "no_rounding", "no_name_forms", "no_claim_words", "lookup"):
        t = got[d].rates()
        parts.append(
            f"| {NAMES[d]} | {100 * t['recall']:.1f}% | {100 * t['precision']:.1f}% "
            f"| {100 * t['false_refusals']:.1f}% |"
        )
    out["parts"] = "\n".join(parts)
    strict = [{**x, "marked": "0"} if x["implicit_only"] == "1" else x for x in rows]
    dropped = len([x for x in rows if x["implicit_only"] == "1"])
    i = count(strict, "shipped").rates()
    out["implicit"] = (
        f"In {dropped} marked sentences the annotators noted that the added words are true, only "
        f"absent from the source. Counting those as unmarked, the check catches "
        f"{100 * i['recall']:.1f}% and {100 * i['precision']:.1f}% of its refusals "
        f"held a marked one."
    )
    both = with_model(rows)
    compared = ("shipped", "lookup", "entailment")
    b = intervals(both, compared)
    lines = [
        "| | Marked inventions caught | Refusals that held a marked one "
        "| Unmarked sentences refused |",
        "|---|---|---|---|",
    ]
    for d in compared:
        t = count(both, d).rates()
        lines.append(
            f"| {NAMES.get(d, MODEL)} | "
            + " | ".join(_with(t[k], b[d][k]) for k in ("recall", "precision", "false_refusals"))
            + " |"
        )
    out["model"] = "\n".join(lines)
    c = count(both, "entailment")
    out["model_size"] = (
        f"{c.marked + c.unmarked:,} sentences from {len({x['source_id'] for x in both})} sources, "
        f"{c.marked} of them with a marked invention."
    )
    asked = load(HERE / "entailment.csv")
    meaning = [x for x in asked if x["kind"] in ("direction", "negation", "scope")]
    seen = sum(int(x["entailment"]) for x in meaning)
    m = c.rates()
    owner = len([x for x in asked if x["kind"] == "ownership" and x["entailment"] == "0"])
    percents = [x for x in asked if x["kind"] == "percent"]
    wrong = sum(int(x["entailment"]) for x in percents)
    out["model_line"] = (
        f"A small open entailment model, asked about the same bullets, refused {seen} of the "
        f'{len(meaning)} with a changed direction, "not" or scope. It missed all {owner} '
        f"where only who did the work changed, and refused {wrong} of {len(percents)} true "
        f"percentages. On "
        f"{c.marked + c.unmarked:,} of the RAGTruth sentences it also refused "
        f"{_pct(m['false_refusals'])} of those nobody had marked."
    )
    return out


CHANGE_NAMES = {
    "quantity": 'a number ("640 to 480" becomes "640 to 320")',
    "tool": "the tool, for another one",
    "ownership": 'who did it ("worked on" becomes "ran")',
    "direction": 'the direction ("cut from 640 to 480" becomes "raised from 480 to 640")',
    "negation": 'a "not" is dropped',
    "scope": 'the scope ("one clinic" becomes "every clinic")',
}
FORM_NAMES = {
    "plain": "the fact's own words, reordered",
    "reworded": 'reworded ("cut" becomes "reduced")',
    "percent": 'a percentage worked out from two numbers ("by 25%")',
    "rounded": 'rounded ("12,400" becomes "12K")',
    "short_name": 'a tool\'s short name ("Postgres")',
}
PAIR_DETECTORS = ("shipped", "lookup", "no_rounding", "no_derived", "no_name_forms")


def pair_blocks(pairs: Sequence[Saved]) -> dict[str, str]:
    def refused(supported: str, kind: str, detector: str) -> str:
        part = [p for p in pairs if p["supported"] == supported and p["kind"] == kind]
        return f"{sum(int(p[detector]) for p in part)} of {len(part)}"

    changes = ["| One thing changed | callback refuses | Plain lookup refuses |", "|---|---|---|"]
    changes += [
        f"| {label} | {refused('0', kind, 'shipped')} | {refused('0', kind, 'lookup')} |"
        for kind, label in CHANGE_NAMES.items()
    ]
    forms = [
        "| True bullet | callback | Plain lookup | without rounding | without worked-out figures "
        "| without name forms |",
        "|---|---|---|---|---|---|",
    ]
    forms += [
        f"| {label} | " + " | ".join(refused("1", kind, d) for d in PAIR_DETECTORS) + " |"
        for kind, label in FORM_NAMES.items()
    ]
    sources = {r.id: resume_bullets.fact(r).text for r in resume_bullets.load()}
    ahead, changed, true = ranking(pairs, sources)
    order = (
        f"{changed} changed and {true} true bullets got through. Over all pairs of one of each, "
        f"the changed bullet had more differing words in {_pct(ahead)} (ties count half)."
    )
    asked = load(HERE / "entailment.csv")
    model = ["| Bullet | Small model refuses | callback refuses |", "|---|---|---|"]
    for supported, names in (("1", FORM_NAMES), ("0", CHANGE_NAMES)):
        for kind, label in names.items():
            part = [x for x in asked if x["supported"] == supported and x["kind"] == kind]
            said = f"{sum(int(x['entailment']) for x in part)} of {len(part)}"
            prefix = "true: " if supported == "1" else "changed: "
            model.append(f"| {prefix}{label} | {said} | {refused(supported, kind, 'shipped')} |")
    return {
        **more_blocks(pairs, load(HERE / "more.csv")),
        "changes": "\n".join(changes),
        "true_forms": "\n".join(forms),
        "order": order,
        "entailment": "\n".join(model),
    }


# What each extra rule is for: the true bullets it should save, the false ones it might let in.
RULES = (
    ("percent", "no_derived", "worked-out percentages"),
    ("rounded", "no_rounding", "rounded figures"),
    ("short_name", "no_name_forms", "short tool names"),
)
NEAR_NAMES = {
    "percent_direction": ("no_derived", "the right percentage, direction reversed"),
    "percent_reused": (
        "no_derived",
        "the right percentage, said of something the fact never names",
    ),
    "percent_one_up": ("no_derived", "the percentage plus one point"),
    "percent_wrong_base": ("no_derived", "the percentage of the wrong number"),
    "figure_off": ("no_rounding", "a figure off by 0.4%"),
    "rounded_one_up": ("no_rounding", "a figure rounded one step too far"),
    "short_name_wrong": ("no_name_forms", "the short name of a related tool"),
}
MEANINGS = {
    "ownership": "who did it",
    "direction": "the direction",
    "negation": 'a "not" dropped or overtaken',
    "scope": "the scope",
}


def more_blocks(pairs: Sequence[Saved], more: Sequence[Saved]) -> dict[str, str]:
    """What the check sees in every wording tried, and what its extra rules save and let in."""
    saved_by_a_rule = {kind for kind, _, _ in RULES}
    forms = [x for x in pairs if x["supported"] == "1" and x["kind"] in saved_by_a_rule]

    def tally(rows: Iterable[Saved], detector: str) -> str:
        # The two sets share some bullets; each counts once.
        said = {x["bullet"]: int(x[detector]) for x in rows}
        return f"{sum(said.values())} of {len(said)}"

    seen = [
        "| What was changed | callback refuses, ordinary words | callback refuses, a phrase on its "
        "list | Plain lookup refuses |",
        "|---|---|---|---|",
    ]
    for kind in ("quantity", "tool"):
        part = [x for x in pairs if x["kind"] == kind]
        seen.append(
            f"| {CHANGE_NAMES[kind]} | {tally(part, 'shipped')} | | {tally(part, 'lookup')} |"
        )
    words = [
        "| What was changed | Ordinary words | A phrase on the list | The same without the list |",
        "|---|---|---|---|",
    ]
    for kind, label in MEANINGS.items():
        first = [x for x in pairs if x["kind"] == kind]
        plain = [*first, *(x for x in more if x["kind"] == kind and x["part"] == "ordinary")]
        listed = [x for x in more if x["kind"] == kind and x["part"] == "listed"]
        seen.append(
            f"| {label} | {tally(plain, 'shipped')} | {tally(listed, 'shipped')} "
            f"| {tally([*plain, *listed], 'lookup')} |"
        )
        words.append(
            f"| {label} | {tally(plain, 'shipped')} | {tally(listed, 'shipped')} "
            f"| {tally(listed, 'no_claim_words')} |"
        )

    rules = [
        "| Bullet | | callback refuses | without the rule | Plain lookup refuses |",
        "|---|---|---|---|---|",
    ]
    for true_kind, without, label in RULES:
        part = [x for x in pairs if x["kind"] == true_kind]
        line = f"| {tally(part, 'shipped')} | {tally(part, without)} | {tally(part, 'lookup')} |"
        rules.append(f"| {label} | true {line}")
        for kind, (rule, name) in NEAR_NAMES.items():
            if rule != without:
                continue
            part = [x for x in more if x["kind"] == kind]
            line = (
                f"| {tally(part, 'shipped')} | {tally(part, without)} | {tally(part, 'lookup')} |"
            )
            rules.append(f"| {name} | **false** {line}")
    return {
        "seen": "\n".join(seen),
        "wordings": "\n".join(words),
        "rules": "\n".join(rules),
        "declared": (
            "Of the true bullets with a worked-out percentage, a rounded figure or a short name, "
            f"callback refuses {tally(forms, 'shipped')} when each fact declares its percentage, "
            f"and {tally(forms, ORDINARY)} when none does. The lookup refuses "
            f"{tally(forms, 'lookup')}."
        ),
    }


_BLOCK = re.compile(r"<!-- measured:(.+?) -->\n(.*?)\n?<!-- /measured -->", re.DOTALL)


def found(page: str) -> list[tuple[str, str]]:
    """The name and text of every measured block on a page, a repeated name each time."""
    return _BLOCK.findall(page)


def mismatches(readme: str, expected: dict[str, str], needed: Sequence[str]) -> list[str]:
    """Names of measured blocks that differ from `expected`, that it doesn't know, or
    that are `needed` and not on the page: a deleted table is no match."""
    there = found(readme)
    wrong = [name for name, text in there if expected.get(name) != text]
    return wrong + [f"{name} (missing)" for name in needed if name not in dict(there)]


def fill(readme: str, expected: dict[str, str]) -> str:
    return _BLOCK.sub(
        lambda m: f"<!-- measured:{m[1]} -->\n{expected[m[1]]}\n<!-- /measured -->", readme
    )


def saved_blocks() -> dict[str, str]:
    """Every block, from the files in this folder."""
    files = ("ragtruth-test.csv", "pairs.csv", "ragtruth-enhance.csv", "ragtruth-spans.csv")
    return blocks(*(load(HERE / name) for name in files))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write", action="store_true", help="update both READMEs")
    parser.add_argument("--rows", type=Path, help="other saved sentences, on their own marks")
    args = parser.parse_args()
    if args.rows and args.write:
        parser.error("the READMEs hold the test split only")
    made = ragtruth_blocks(load(args.rows)) if args.rows else saved_blocks()
    for name, text in made.items():
        print(f"[{name}]\n{text}\n")
    if args.write:
        for page in PAGES:
            text = fill(page.read_text(encoding="utf-8"), made)
            page.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
