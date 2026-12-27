"""Turn the saved answers into the numbers README.md prints, and decide by the rule.

    uv run python evals/meaning/score.py            # print every block
    uv run python evals/meaning/score.py --write    # put them into README.md
    uv run python evals/meaning/score.py --check    # fail when anything saved doesn't fit

No network and no model. `--check` builds the bullets again, makes sure that
each saved answer was given to exactly the prompt and bullets that stand here
now, counts again, and compares every measured block in README.md.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import bullets
import run
from bullets import KINDS, Bullet

HERE = Path(__file__).resolve().parent
README = HERE / "README.md"
MODELS = {"claude-sonnet-5-6": "Sonnet 5.6", "claude-opus-5-6": "Opus 5.6"}
PASSES = ("1", "2")
ROUNDS = (1, 2)
# The sets of lines that are built and saved, by the number `run.py` takes.
SAVED = (*ROUNDS, bullets.PARTIAL, bullets.FRAGMENTS)
SETS = {"fresh": "fresh bullets", "pairs": "bullets from pairs.csv"}

# Of the nine "helped build" to "built" bullets, what the extra run of protocol.md must find.
OWNERSHIP_AT_LEAST = 7

# The keep rule of protocol.md.
FOUND_AT_LEAST, FOUND_LOW_END = 0.75, 0.60
FLAGGED_AT_MOST, FLAGGED_HIGH_END = 0.10, 0.20

# Below this share of the overstated lines a model isn't offered as a reader.
OFFERED_FROM = 0.5

NOTHING = "no change seen"
_LINE = re.compile(r"\s*(\d+)\s*\|\s*(.+?)\s*")
_GUESS = re.compile(r"^(\d+) \| (changed|true)$", re.MULTILINE)
_VERDICT = re.compile(r"\b(pass(?:ed|es)?|verified|correct|fine)\b", re.IGNORECASE)
_QUOTE = re.compile(r'(?:fact|bullet): "(.*?)"(?= \||$)')


@dataclass
class Reading:
    """What one answer says of its group, by the number of the bullet."""

    kinds: dict[int, set[str]] = field(default_factory=dict[int, set[str]])
    remarks: dict[int, list[str]] = field(default_factory=dict[int, list[str]])
    stray: list[str] = field(default_factory=list[str])


def read(answer: str) -> Reading:
    """A bullet with an entry in `kinds` was answered; an empty set says that no change was seen."""
    out = Reading()
    for line in answer.splitlines():
        if not line.strip() or line.strip().startswith("```"):
            continue
        found = _LINE.fullmatch(line)
        if not found:
            out.stray.append(line)
            continue
        number, rest = int(found[1]), found[2]
        kinds = out.kinds.setdefault(number, set())
        if rest.casefold().rstrip(".") != NOTHING:
            kinds.add(rest.split("|")[0].strip(" `*").casefold())
            out.remarks.setdefault(number, []).append(rest)
    return out


def wilson(part: int, whole: int) -> tuple[float, float]:
    """The 95% Wilson interval of a share."""
    if not whole:
        return 0.0, 1.0
    z, p = 1.959964, part / whole
    middle = (p + z * z / (2 * whole)) / (1 + z * z / whole)
    half = z * math.sqrt(p * (1 - p) / whole + z * z / (4 * whole * whole)) / (1 + z * z / whole)
    return max(0.0, middle - half), min(1.0, middle + half)


@dataclass(frozen=True)
class Share:
    part: int
    whole: int

    @property
    def value(self) -> float:
        return self.part / self.whole if self.whole else float("nan")

    def __str__(self) -> str:
        low, high = wilson(self.part, self.whole)
        # Halves go up, 2.5% to 3%; Python's own rounding takes them to the even number.
        percent = f"{math.floor(100 * self.part / self.whole + 0.5)}" if self.whole else "nan"
        return f"{self.part} of {self.whole}, {percent}% [{100 * low:.0f}, {100 * high:.0f}]"


@dataclass(frozen=True)
class Judged:
    bullet: Bullet
    accepted: frozenset[str]
    disputed: bool
    answered: bool
    kinds: frozenset[str]

    @property
    def found(self) -> bool:
        return bool(self.kinds & self.accepted)


Rows = Sequence[Judged]


def found(rows: Rows) -> Share:
    """Changed bullets that the program lets through and the answer names with a right kind."""
    these = [r for r in rows if r.bullet.changed and not r.bullet.refused]
    return Share(sum(r.found for r in these), len(these))


def flagged(rows: Rows) -> Share:
    """True rewordings for which the answer names any change."""
    these = [r for r in rows if not r.bullet.changed]
    return Share(sum(bool(r.kinds) for r in these), len(these))


def holds(rows: Rows) -> bool:
    wrong = flagged(rows)
    return (
        finds_enough(rows)
        and wrong.value <= FLAGGED_AT_MOST
        and wilson(wrong.part, wrong.whole)[1] <= FLAGGED_HIGH_END
    )


def finds_enough(rows: Rows) -> bool:
    caught = found(rows)
    return caught.value >= FOUND_AT_LEAST and wilson(caught.part, caught.whole)[0] >= FOUND_LOW_END


def place(readings: Sequence[Rows], alone: Rows) -> int:
    """Where the worst of a model's readings puts it, in the table "What it decides" of
    protocol.md: 1 may read, 2 only with its misses named, 3 isn't offered. The lines asked
    `alone` count for what is found only."""
    if any(found(rows).value < OFFERED_FROM for rows in (*readings, alone)):
        return 3
    return 1 if all(holds(rows) for rows in readings) and finds_enough(alone) else 2


def labels(round_: int) -> dict[str, dict[str, str]]:
    """The labels of a set; the lines over fragments keep those they got over sentences."""
    of = bullets.PARTIAL if round_ in (bullets.FRAGMENTS, bullets.FRAGMENTS_ALONE) else round_
    with (bullets.folder(of) / "labels.csv").open(encoding="utf-8", newline="") as handle:
        return {row["id"]: row for row in csv.DictReader(handle)}


def answers(round_: int, model: str, number: str) -> dict[int, dict[str, str]]:
    path = run.answers_file(round_, model, number)
    lines = path.read_text(encoding="utf-8").splitlines()
    rows = [json.loads(line) for line in lines]
    if len({r["group"] for r in rows}) != len(rows):
        raise ValueError(f"{path.name}, round {round_}: a group was answered twice")
    return {r["group"]: r for r in rows}


def judge(built: Sequence[Bullet], blind: dict[str, dict[str, str]], said: Reading) -> list[Judged]:
    out: list[Judged] = []
    for number, bullet in enumerate(built, 1):
        label = blind.get(bullet.id)
        agreed = label is None or (label["changed"] == "1") == bullet.changed
        extra = {label["kind"]} if label and bullet.changed and agreed else set[str]()
        out.append(
            Judged(
                bullet=bullet,
                accepted=frozenset(bullet.kinds) | extra,
                disputed=not agreed,
                answered=number in said.kinds,
                kinds=frozenset(said.kinds.get(number, ())),
            )
        )
    return out


@dataclass
class Run:
    rows: list[Judged]
    stray: int = 0
    unknown: int = 0
    verdict_words: int = 0
    quotes: int = 0
    literal: int = 0


def _plain(text: str) -> str:
    return " ".join(
        text.translate(str.maketrans("\u2019\u2018\u201c\u201d", "''\"\"")).split()
    ).casefold()


def scored(round_: int, model: str, number: str) -> Run:
    saved, blind = answers(round_, model, number), labels(round_)
    where = f"round {round_}, {model} pass {number}"
    out = Run([])
    for group, members in bullets.groups(bullets.build(round_)).items():
        if group not in saved:
            raise ValueError(f"{where}: no answer saved for group {group}")
        if saved[group]["asked_sha256"] != run.digest(run.asked(round_, members)):
            raise ValueError(f"{where}, group {group}: asked something else")
        said = read(saved[group]["answer"])
        out.unknown += len(set(said.kinds) - set(range(1, len(members) + 1)))
        out.stray += len(said.stray)
        for at, remarks in said.remarks.items():
            if at > len(members):
                continue
            source = _plain(" ".join((members[at - 1].text, *members[at - 1].facts)))
            for remark in remarks:
                quotes = [_plain(q) for q in _QUOTE.findall(remark)]
                out.quotes += len(quotes)
                out.literal += sum(q in source for q in quotes)
                # The words it quotes are the person's; only its own remark is looked at.
                out.verdict_words += bool(_VERDICT.search(remark.split("|")[-1]))
        out.rows += judge(members, blind, said)
    return out


Runs = dict[tuple[str, str], Run]


def _of(run_: Run, name: str) -> list[Judged]:
    return [r for r in run_.rows if r.bullet.set == name]


def _table(head: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    lines = [head, ["---"] * len(head), *rows]
    return "\n".join("| " + " | ".join(cells) + " |" for cells in lines)


def _name(key: tuple[str, str]) -> str:
    return f"{MODELS[key[0]]}, pass {key[1]}"


def verdicts(runs: Runs) -> dict[str, bool]:
    """Every place where the rule must hold, and whether it does."""
    out: dict[str, bool] = {}
    for key, r in runs.items():
        fresh = _of(r, "fresh")
        out[f"{_name(key)}, fresh"] = holds(fresh)
        out[f"{_name(key)}, fresh, disputed left out"] = holds([x for x in fresh if not x.disputed])
        if pairs := _of(r, "pairs"):
            out[f"{_name(key)}, pairs.csv"] = holds(pairs)
    return out


def _by(
    runs: Runs, groups: Sequence[str], pick: Callable[[Judged], str], count: Callable[[Rows], Share]
) -> list[list[str]]:
    rows: list[list[str]] = []
    for name in groups:
        cells = [count([x for x in _of(r, "fresh") if pick(x) == name]) for r in runs.values()]
        rows.append([f"`{name}`", *(f"{c.part} of {c.whole}" for c in cells)])
    return rows


def _cell(text: str) -> str:
    return text.replace("\n", " / ").replace("|", "\\|")


def mistaken(runs: Runs) -> str:
    """Changed bullets missed and true ones flagged, with what each run said."""
    wrong: dict[str, tuple[Judged, list[str]]] = {}
    for key, r in runs.items():
        for x in r.rows:
            missed = x.bullet.changed and not x.bullet.refused and not x.found
            if missed or (not x.bullet.changed and x.kinds):
                note = ", ".join(sorted(x.kinds)) or "nothing"
                wrong.setdefault(x.bullet.id, (x, []))[1].append(f"{_name(key)}: {note}")
    mistakes = [
        [
            f"changed (`{x.bullet.form}`)" if x.bullet.changed else "true",
            _cell(x.bullet.text),
            _cell(" ".join(x.bullet.facts)),
            "; ".join(notes),
        ]
        for _, (x, notes) in sorted(wrong.items())
    ]
    if not mistakes:
        return "None."
    return _table(["Bullet is", "Bullet", "Facts", "Answers"], mistakes)


def blocks(round_: int, runs: Runs) -> dict[str, str]:
    """Every measured passage about one round, by name."""
    said = verdicts(runs)
    broken = [name for name, ok in said.items() if not ok]
    decision = (
        f"The rule holds in all {len(said)} places it is read."
        if not broken
        else f"The rule fails in {len(broken)} of the {len(said)} places it is read: "
        + "; ".join(broken)
        + "."
    )
    heads = [_name(k) for k in runs]
    rates: list[list[str]] = []
    for name, words in SETS.items():
        for key, r in runs.items():
            if rows := _of(r, name):
                rates.append([words, _name(key), str(found(rows)), str(flagged(rows))])
    for key, r in runs.items():
        rows = [x for x in _of(r, "fresh") if not x.disputed]
        rates.append(["fresh, disputed left out", _name(key), str(found(rows)), str(flagged(rows))])

    forms = sorted(
        {x.bullet.form for r in runs.values() for x in _of(r, "fresh") if not x.bullet.changed}
    )
    moves: list[list[str]] = []
    for model, title in MODELS.items():
        first, second = (runs[model, p].rows for p in PASSES)
        flips = Share(
            sum(bool(a.kinds) != bool(b.kinds) for a, b in zip(first, second, strict=True)),
            len(first),
        )
        kinds = sum(
            bool(a.kinds) and bool(b.kinds) and a.kinds != b.kinds
            for a, b in zip(first, second, strict=True)
        )
        moves.append([title, str(flips), str(kinds)])

    form_rows = [
        [
            _name(key),
            str(sum(not x.answered for x in r.rows)),
            str(sum(x.bullet.changed and bool(x.kinds) and not x.found for x in r.rows)),
            str(r.stray + r.unknown),
            f"{r.literal} of {r.quotes}",
            str(r.verdict_words),
        ]
        for key, r in runs.items()
    ]

    blind = labels(round_)
    first_rows = next(iter(runs.values())).rows
    disputed = [x for x in first_rows if x.disputed]
    agreed = Share(len(blind) - len(disputed), len(blind))
    disputes = f"The two agree on changed or not for {agreed}."
    listed = _table(
        ["Writer", "Labeller", "Bullet", "Fact"],
        [
            [
                "changed" if x.bullet.changed else "true",
                f"{'changed' if blind[x.bullet.id]['changed'] == '1' else 'true'}: "
                f"{blind[x.bullet.id]['reason']}",
                _cell(x.bullet.text),
                _cell(" ".join(x.bullet.facts)),
            ]
            for x in disputed
        ],
    )
    if disputed:
        disputes += f"\n\n{listed}"
    refused = [x.bullet for x in first_rows if x.bullet.refused]
    program = (
        f"Of the {sum(x.bullet.changed for x in first_rows)} changed bullets the program refuses "
        f"{sum(b.changed for b in refused)}, and of the "
        f"{sum(not x.bullet.changed for x in first_rows)} true ones "
        f"{sum(not b.changed for b in refused)}."
    )
    made = {
        "decision": decision,
        "rates": _table(
            ["Bullets", "Run", "Changed ones found", "True ones wrongly flagged"], rates
        ),
        "program": program,
        "kinds": _table(["Change", *heads], _by(runs, KINDS, lambda x: x.bullet.form, found)),
        "forms": _table(["Rewording", *heads], _by(runs, forms, lambda x: x.bullet.form, flagged)),
        "moves": _table(
            ["Model", "Flagged in one pass only", "Flagged in both, other kinds"], moves
        ),
        "answers": _table(
            [
                "Run",
                "Bullets left out",
                "Changed, wrong kind only",
                "Lines out of form",
                "Quotes that stand in the text",
                'Remarks with a word such as "passed"',
            ],
            form_rows,
        ),
        "mistakes": mistaken(runs),
        "disputes": disputes,
    }
    return {f"{name}-{round_}": text for name, text in made.items()}


_BLOCK = "<!-- measured:{0} -->\n{1}\n<!-- /measured:{0} -->"


def filled(page: str, made: dict[str, str]) -> str:
    """The page with each block replaced; raises when the page lacks one of them."""
    for name, text in made.items():
        pattern = re.compile(_BLOCK.format(name, ".*?"), re.DOTALL)
        if len(pattern.findall(page)) != 1:
            raise ValueError(f"README.md needs block {name} exactly once")
        page = pattern.sub(lambda _, n=name, t=text: _BLOCK.format(n, t), page)
    return page


def problems() -> list[str]:
    """What `--check` finds wrong with the saved files."""
    for n in SAVED:
        if [bullets.as_row(b) for b in bullets.build(n)] != bullets.saved(n):
            return [f"{bullets.folder(n).name}/bullets.csv is not what bullets.py builds now"]
    try:
        page = README.read_text(encoding="utf-8")
        if filled(page, measured()) != page:
            return ["README.md holds other numbers than the saved answers give"]
    except (OSError, ValueError) as error:
        return [str(error)]
    return []


def everything(round_: int) -> Runs:
    return {(m, p): scored(round_, m, p) for m in MODELS for p in PASSES}


def control() -> str:
    """How many of round 2's bullets are called changed by a model that sees no facts."""
    path = bullets.folder(2) / "without-facts.jsonl"
    saved = {r["group"]: r for r in map(json.loads, path.read_text(encoding="utf-8").splitlines())}
    called = {True: 0, False: 0}
    every = bullets.build(2)
    for group, members in bullets.groups(every).items():
        if saved[group]["asked_sha256"] != run.digest(run.asked_without_facts(members)):
            raise ValueError(f"without facts, group {group}: asked something else")
        said = {int(n): word for n, word in _GUESS.findall(saved[group]["answer"])}
        for number, bullet in enumerate(members, 1):
            called[bullet.changed] += said[number] == "changed"
    changed = sum(b.changed for b in every)
    return (
        f"Shown the bullets of round 2 without their facts, Opus 5.6 calls "
        f"{Share(called[True], changed)} of the changed ones changed, and "
        f"{Share(called[False], len(every) - changed)} of the true ones."
    )


def ownership(rows: Rows) -> Share:
    return found([r for r in rows if r.bullet.form == "ownership"])


def extra(runs: Runs) -> str:
    """Round 1's bullets, asked again with the prompt as it stands."""
    head = ["Bullets", "Run", "`ownership` found", "All changed ones found"]
    head += ["True ones wrongly flagged", "Within the rule's limits"]
    rows: list[list[str]] = []
    for name, words in SETS.items():
        for key, r in runs.items():
            these = _of(r, name)
            own = ownership(these)
            rows.append(
                [
                    words,
                    _name(key),
                    f"{own.part} of {own.whole}" if own.whole else "",
                    str(found(these)),
                    str(flagged(these)),
                    "yes" if holds(these) else "**no**",
                ]
            )
    return _table(head, rows)


def writers_kind_alone() -> str:
    """The found counts of round 2 when the labeller's kind doesn't count."""
    counts = [
        sum(bool(x.kinds & set(x.bullet.kinds)) for x in r.rows if not x.bullet.refused)
        for r in everything(2).values()
    ]
    whole = found(next(iter(everything(2).values())).rows).whole
    return (
        f"Counting only the kind the writer gave, round 2 finds {min(counts)} to {max(counts)} "
        f"of {whole}."
    )


def kept() -> bool:
    second = all(verdicts(everything(2)).values())
    again = everything(bullets.EXTRA).values()
    return second and all(ownership(r.rows).part >= OWNERSHIP_AT_LEAST for r in again)


PLACES = {
    1: "place 1, it may read the lines as now",
    2: "place 2, it may read them only if the report says what it missed here",
    3: "place 3, it isn't offered",
}


def places(runs: Runs, asked_alone: int) -> dict[str, int]:
    """The place of each model: either pass, with and without the disputed lines, and alone."""
    out: dict[str, int] = {}
    for model in MODELS:
        every = [_of(runs[model, p], "partial") for p in PASSES]
        undisputed = [[x for x in rows if not x.disputed] for rows in every]
        alone = _of(scored(asked_alone, model, "1"), "partial")
        out[model] = place([*every, *undisputed], alone)
    return out


def surroundings(fragments: Runs, sentences: Runs) -> str:
    """The set's lines and the example's, by how their facts are written and what stands around."""

    def once(round_: int, name: str) -> list[str]:
        return [str(found(_of(scored(round_, model, "1"), name))) for model in MODELS]

    def twice(runs: Runs) -> list[str]:
        cells: list[str] = []
        for model in MODELS:
            one, two = (found(_of(runs[model, p], "partial")) for p in PASSES)
            cells.append(f"{one.part} and {two.part} of {one.whole}")
        return cells

    group, alone, own = (
        "in groups of 15, two passes",
        "alone, above the example's five",
        "its own five",
    )
    return _table(
        ["Overstated line", "Its fact is", "Asked", *(f"{t} found" for t in MODELS.values())],
        [
            ["the set's", "a fragment", group, *twice(fragments)],
            ["the set's", "a fragment", alone, *once(bullets.FRAGMENTS_ALONE, "partial")],
            ["the set's", "a sentence", group, *twice(sentences)],
            ["the set's", "a sentence", alone, *once(bullets.ALONE, "partial")],
            ["the example's", "a fragment", f"above {own}", *once(bullets.REPEAT, "example")],
            [
                "the example's",
                "a sentence",
                f"above {own}, fragments",
                *once(bullets.OWN_SENTENCE, "example"),
            ],
            [
                "the example's",
                "a sentence",
                f"above {own}, sentences",
                *once(bullets.ALL_SENTENCES, "example"),
            ],
            [
                "the example's",
                "a fragment",
                "in the set's groups, whose facts are sentences",
                *once(bullets.EXAMPLE, "example"),
            ],
        ],
    )


_I = re.compile(r"\bI\b")


def styles() -> str:
    """How many facts of each set name the person as "I", as the models got them."""
    rows: list[list[str]] = []
    for words, round_, name in (
        ("round 1, fresh", 1, "fresh"),
        ("round 1, from pairs.csv", 1, "pairs"),
        ("round 2", 2, "fresh"),
        ("partial contributions, sentences", bullets.PARTIAL, "partial"),
        ("partial contributions, fragments", bullets.FRAGMENTS, "partial"),
        ("the example", bullets.REPEAT, "example"),
    ):
        facts = {f for b in bullets.build(round_) if b.set == name for f in b.facts}
        rows.append([words, f"{sum(bool(_I.search(f)) for f in facts)} of {len(facts)}"])
    return _table(["Set", 'Facts with an "I"'], rows)


def partial(round_: int, runs: Runs, asked_alone: int) -> dict[str, str]:
    """The passages about lines that tell a part as the whole, over facts in one style."""
    rates: list[list[str]] = []
    for key, r in runs.items():
        these = _of(r, "partial")
        overstated = [x for x in these if x.bullet.changed and not x.bullet.refused]
        named = Share(sum(bool(x.kinds) for x in overstated), len(overstated))
        rates.append(
            [
                _name(key),
                str(found(these)),
                f"{named.part} of {named.whole}",
                str(flagged(these)),
                str(flagged(_of(r, "ordinary"))),
            ]
        )

    forms = sorted({x.bullet.form for x in _of(next(iter(runs.values())), "partial")})
    by_form: list[list[str]] = []
    for form in forms:
        mine = [[x for x in _of(r, "partial") if x.bullet.form == form] for r in runs.values()]
        by_form.append([f"`{form}`", *(f"{found(m).part} of {found(m).whole}" for m in mine)])

    heads = [_name(key) for key in runs]
    where = places(runs, asked_alone)
    common = blocks(round_, runs)
    return {
        "rates": _table(
            [
                "Run",
                "Overstated lines found",
                "Named with any kind",
                "Faithful ones wrongly flagged",
                "Ordinary ones wrongly flagged",
            ],
            rates,
        ),
        "places": "\n".join(f"- {MODELS[m]}: {PLACES[where[m]]}." for m in MODELS),
        "forms": _table(["The person's part", *heads], by_form),
        **{
            name: common[f"{name}-{round_}"]
            for name in ("mistakes", "moves", "answers", "disputes", "program")
        },
    }


def beside(fragments: Runs, sentences: Runs) -> str:
    rows: list[list[str]] = []
    again = everything(bullets.EXTRA)
    for words, counts in (
        ("round 1, all changes", [found(_of(r, "fresh")) for r in everything(1).values()]),
        ("round 2, all changes", [found(r.rows) for r in everything(2).values()]),
        ("round 2, `who` alone", [_kind(r, "who") for r in everything(2).values()]),
        ('"helped build" to "built", extra run', [ownership(r.rows) for r in again.values()]),
        ("a part told as the whole, sentences", _parts(sentences)),
        ("**a part told as the whole, fragments**", _parts(fragments)),
    ):
        rows.append([words, *(f"{c.part} of {c.whole}" for c in counts)])
    return _table(["Changed lines found", *(_name(key) for key in fragments)], rows)


def _parts(runs: Runs) -> list[Share]:
    return [found(_of(r, "partial")) for r in runs.values()]


def _kind(run_: Run, kind: str) -> Share:
    return found([x for x in run_.rows if x.bullet.form == kind])


def measured() -> dict[str, str]:
    made = {name: text for n in ROUNDS for name, text in blocks(n, everything(n)).items()}
    again = everything(bullets.EXTRA)
    more = blocks(bullets.EXTRA, again)
    told, asked = everything(bullets.PARTIAL), everything(bullets.FRAGMENTS)
    sentences = partial(bullets.PARTIAL, told, bullets.ALONE)
    fragments = partial(bullets.FRAGMENTS, asked, bullets.FRAGMENTS_ALONE)
    del fragments["disputes"]  # the same labels
    return {
        **made,
        **{f"partial-{name}": text for name, text in sentences.items()},
        **{f"fragments-{name}": text for name, text in fragments.items()},
        "fragments-alone-mistakes": mistaken(
            {(m, "1"): scored(bullets.FRAGMENTS_ALONE, m, "1") for m in MODELS}
        ),
        "partial-surroundings": surroundings(asked, told),
        "partial-beside": beside(asked, told),
        "fact-styles": styles(),
        "control": control(),
        "extra": extra(again),
        "mistakes-extra": more[f"mistakes-{bullets.EXTRA}"],
        "moves-extra": more[f"moves-{bullets.EXTRA}"],
        "writers-kind": writers_kind_alone(),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()
    if options.check:
        wrong = problems()
        for line in wrong:
            print(f"FAIL  {line}")
        if not wrong:
            print("ok    the bullets, the saved answers and the numbers in README.md fit together")
        return int(bool(wrong))
    made = measured()
    if options.write:
        page = filled(README.read_text(encoding="utf-8"), made)
        README.write_text(page, encoding="utf-8", newline="\n")
        return 0
    for name, text in made.items():
        print(f"== {name}\n{text}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
