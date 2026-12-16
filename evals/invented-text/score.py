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
PAGES = (ROOT / "README.md", HERE / "README.md")
MODEL_ROWS = HERE / "entailment-ragtruth.csv"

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
    """Every measured passage of the README, by name."""
    out: dict[str, str] = {}
    main = ("shipped", "lookup", "novelty")
    bounds = intervals(rows, tuple(NAMES))
    got = {d: count(rows, d) for d in NAMES}
    s = got["shipped"]
    r = s.rates()
    out["headline"] = (
        f"On {s.marked + s.unmarked:,} sentences written by language models, in which people had "
        f"marked the invented parts, the check caught **{_pct(r['recall'])}** of the "
        f"{s.marked:,} sentences with an invention and let {_pct(1 - r['recall'])} through. "
        f"Of the {s.refused:,} sentences it refused, **{_pct(r['precision'])}** held an "
        f"invention, and in {_pct(r['pointing'])} it pointed at the invented words."
    )
    table = [
        "| | Inventions caught | Refusals that held an invention | Refusals pointing at it "
        "| Unmarked sentences refused |",
        "|---|---|---|---|---|",
    ]
    order = ("recall", "precision", "pointing", "false_refusals")
    for d in main:
        rates = got[d].rates()
        table.append(
            f"| {NAMES[d]} | " + " | ".join(_with(rates[k], bounds[d][k]) for k in order) + " |"
        )
    rate = s.refused / (s.marked + s.unmarked)
    table.append(
        f"| refusing at random, as often | {100 * rate:.1f}% | {100 * r['prevalence']:.1f}% "
        f"| | {100 * rate:.1f}% |"
    )
    out["ragtruth"] = "\n".join(table)
    tasks = [
        "| Text | Sentences | With an invention | Caught | Refusals that held one "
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
        "| | Inventions caught | Refusals that held an invention | Unmarked sentences refused |",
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
        f"{100 * i['recall']:.1f}% and {100 * i['precision']:.1f}% of its refusals are right."
    )
    both = with_model(rows)
    compared = ("shipped", "lookup", "entailment")
    b = intervals(both, compared)
    lines = [
        "| | Inventions caught | Refusals that held an invention | Unmarked sentences refused |",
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
        f"{c.marked} of them with an invention."
    )
    out.update(pair_blocks(pairs))
    answers = load(HERE / "entailment.csv")
    meaning = [x for x in answers if x["kind"] in ("direction", "negation", "scope")]
    seen = sum(int(x["entailment"]) for x in meaning)
    m = c.rates()
    out["model_line"] = (
        f"A small open entailment model, asked about the same bullets, refused {seen} of the "
        f'{len(meaning)} with a changed direction, "not" or scope. It is no way out yet: on '
        f"{c.marked + c.unmarked:,} of the RAGTruth sentences it also refused "
        f"{_pct(m['false_refusals'])} of those nobody had marked."
    )
    return out


CHANGE_NAMES = {
    "quantity": 'a number ("640 to 480" becomes "640 to 320")',
    "tool": "the tool, for another one",
    "ownership": 'who did it ("worked on" becomes "ran")',
    "direction": 'the direction ("cut" becomes "raised")',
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
        "changes": "\n".join(changes),
        "true_forms": "\n".join(forms),
        "order": order,
        "entailment": "\n".join(model),
    }


_BLOCK = re.compile(r"<!-- measured:(\w+) -->\n(.*?)\n?<!-- /measured -->", re.DOTALL)


def mismatches(readme: str, expected: dict[str, str]) -> list[str]:
    """Names of README blocks that differ from `expected`, or that it doesn't
    know; also when the README holds no measured block at all."""
    found = _BLOCK.findall(readme)
    wrong = [name for name, text in found if expected.get(name) != text]
    return wrong if found else ["no measured block found"]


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
