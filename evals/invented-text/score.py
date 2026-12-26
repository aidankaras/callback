"""Turn saved verdicts into the numbers the README prints.

    uv run python evals/invented-text/score.py            # print every block
    uv run python evals/invented-text/score.py --write    # put them into README.md

Needs no network and no text: `ragtruth-test.csv` holds ids, offsets and
verdicts, `pairs.csv` the synthetic bullets. Every figure in the README stands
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

import pairs as resume_bullets

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
# The pages with measured numbers, and the blocks each must hold.
PAGES = {
    ROOT / "README.md": ("headline", "ragtruth", "seen", "rules", "model_line"),
    HERE / "README.md": (
        "tasks",
        "pointing",
        "parts",
        "gap",
        "implicit",
        "changes",
        "true_forms",
        "wordings",
        "order",
        "entailment",
        "model_size",
        "model",
    ),
}
MODEL_ROWS = HERE / "entailment-ragtruth.csv"

# Ends every block that rests on RAGTruth's marks. README.md in this folder has the sources.
LIMIT = (
    '**Limit:** "caught" counts only inventions that people marked. Later marking found several '
    "times as many invented passages, so a refusal of an unmarked sentence may be right."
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


def blocks(rows: Sequence[Saved], pairs: Sequence[Saved]) -> dict[str, str]:
    """Every measured passage of the READMEs, by name.

    Whatever is not built from the resume bullets alone rests on RAGTruth's marks, so it
    ends with their limit.
    """
    marked = {
        name: f"{text}\n\n{LIMIT}" if text.startswith("|") else f"{text} {LIMIT}"
        for name, text in ragtruth_blocks(rows).items()
    }
    return {**marked, **pair_blocks(pairs)}


def ragtruth_blocks(rows: Sequence[Saved]) -> dict[str, str]:
    """The passages that use RAGTruth's marks, before their limit is added."""
    out: dict[str, str] = {}
    main = ("shipped", "lookup", "novelty")
    bounds = intervals(rows, tuple(NAMES))
    got = {d: count(rows, d) for d in NAMES}
    s = got["shipped"]
    r = s.rates()
    out["headline"] = (
        f"On {s.marked + s.unmarked:,} sentences written by language models, in which people had "
        f"marked invented parts, the check caught **{_pct(r['recall'])}** of the "
        f"{s.marked:,} sentences with a marked invention, {_pct(r['located'])} by pointing at the "
        f"invented words, and let {_pct(1 - r['recall'])} through. "
        f"Of the {s.refused:,} sentences it refused, **{_pct(r['precision'])}** held a marked one."
    )
    table = [
        "| | Marked inventions caught | Caught at the invented words | Refusals that held "
        "a marked one | Unmarked sentences refused |",
        "|---|---|---|---|---|",
    ]
    order = ("recall", "located", "precision", "false_refusals")
    for d in main:
        rates = got[d].rates()
        table.append(
            f"| {NAMES[d]} | " + " | ".join(_with(rates[k], bounds[d][k]) for k in order) + " |"
        )
    rate = s.refused / (s.marked + s.unmarked)
    table.append(
        f"| refusing at random, as often | {100 * rate:.1f}% | | {100 * r['prevalence']:.1f}% "
        f"| {100 * rate:.1f}% |"
    )
    out["ragtruth"] = "\n".join(table)
    out["pointing"] = "\n".join(
        ["| | Refusals pointing at a marked invention |", "|---|---|"]
        + [
            f"| {NAMES[d]} | {_with(got[d].rates()['pointing'], bounds[d]['pointing'])} |"
            for d in main
        ]
    )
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
    gap = bounds["shipped-lookup"]
    lk = got["lookup"].rates()
    out["gap"] = (
        f"Check minus lookup, in points: caught {100 * (r['recall'] - lk['recall']):+.1f} "
        f"[{100 * gap['recall'][0]:+.1f}, {100 * gap['recall'][1]:+.1f}], unmarked sentences "
        f"refused {100 * (r['false_refusals'] - lk['false_refusals']):+.1f} "
        f"[{100 * gap['false_refusals'][0]:+.1f}, {100 * gap['false_refusals'][1]:+.1f}]."
    )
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
    answers = load(HERE / "entailment.csv")
    meaning = [x for x in answers if x["kind"] in ("direction", "negation", "scope")]
    seen = sum(int(x["entailment"]) for x in meaning)
    m = c.rates()
    owner = len([x for x in answers if x["kind"] == "ownership" and x["entailment"] == "0"])
    percents = [x for x in answers if x["kind"] == "percent"]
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
    answers = load(HERE / "entailment.csv")
    model = ["| Bullet | Small model refuses | callback refuses |", "|---|---|---|"]
    for supported, names in (("1", FORM_NAMES), ("0", CHANGE_NAMES)):
        for kind, label in names.items():
            part = [x for x in answers if x["supported"] == supported and x["kind"] == kind]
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write", action="store_true", help="update both READMEs")
    parser.add_argument("--rows", type=Path, default=HERE / "ragtruth-test.csv")
    args = parser.parse_args()
    made = blocks(load(args.rows), load(HERE / "pairs.csv"))
    for name, text in made.items():
        print(f"[{name}]\n{text}\n")
    if args.write:
        for page in PAGES:
            text = fill(page.read_text(encoding="utf-8"), made)
            page.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
