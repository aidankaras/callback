# callback

[![CI](https://github.com/aidankaras/callback/actions/workflows/ci.yml/badge.svg)](https://github.com/aidankaras/callback/actions/workflows/ci.yml)

callback is a Claude Code plugin that tailors a resume or cover letter to a job posting. The
candidate confirms a list of facts; Claude drafts from them; then a program with no language model
in it refuses the draft if it finds a number, date, known tool or name that no confirmed fact backs.

**How much invented text gets past a check like that?**

<!-- measured:headline -->
On 20,330 sentences written by language models, the check caught **24%** of the 1,669 in which people had marked an invention, and **19%** of the 3,658 with one after the same answers were marked again, more fully. The others went through. Counting only refusals for a word inside the marked ones, it caught 20% by the first marks and **13%** by the fuller ones. Of the 2,301 sentences it refused, **18%** held a marked invention by the first marks and **30%** by the fuller ones; as many refusals placed at random in the same answers would have held one 12% and 23% of the time. **Limit:** "caught" counts only inventions that are marked. The first marks hold a third as many passages as the fuller ones. For the fuller ones a language model picked the 58% of answers that two of their authors reviewed; the rest kept the first marks, so some inventions are probably still unmarked.
<!-- /measured -->

<!-- measured:ragtruth -->
| | Caught, first marks | Caught, fuller marks | Refusals that held one, first marks | Refusals that held one, fuller marks |
|---|---|---|---|---|
| callback's check | 24.1% [21.4, 27.2] | 18.6% [17.0, 20.3] | 17.5% [15.2, 20.0] | 29.6% [27.1, 32.2] |
| plain lookup | 23.8% [21.1, 26.6] | 17.7% [16.0, 19.4] | 18.7% [16.0, 21.4] | 30.5% [27.7, 33.3] |
| word novelty | 25.6% [22.8, 28.4] | 22.7% [20.8, 24.7] | 16.7% [14.8, 18.7] | 32.6% [30.4, 34.8] |
| as many refusals, placed at random | 16.2% [15.1, 17.5] | 14.6% [13.7, 15.6] | 11.8% [10.5, 13.3] | 23.2% [21.7, 24.9] |

**Limit:** "caught" counts only inventions that are marked. The first marks hold a third as many passages as the fuller ones. For the fuller ones a language model picked the 58% of answers that two of their authors reviewed; the rest kept the first marks, so some inventions are probably still unmarked.
<!-- /measured -->

The sentences are the test split of [RAGTruth](https://github.com/ParticleMedia/RAGTruth): web
answers, news summaries and business descriptions, not resumes. The first marks are RAGTruth's own.
The fuller ones, [RAGTruth-Enhance](https://doi.org/10.5281/zenodo.19249142), are a later marking of
the same answers. Brackets are 95% intervals.

By either set of marks callback is no better than a plain lookup that asks whether each number and
capitalised word stands in the source: the differences lie within the 3 points
[set beforehand](evals/invented-text/protocol.md) as too small to count. By the fuller marks word novelty, a cruder rule that refuses
a sentence when more than 77% of its content words are absent from the source, catches more than
callback does. A refusal holds a marked invention more often by the fuller marks mostly because more
sentences are marked: the last row, refusing at random, rises about as much. What callback's extra rules are
worth shows on resume bullets, below.

```bash
uv run --locked python scripts/check.py   # compares the tables here with the saved data, offline
```

Needs Python 3.12 or 3.13 and [`uv`](https://docs.astral.sh/uv/).

## On resume bullets

Bullets built from 40 invented facts, each with one thing changed so that it says what the fact
doesn't:

<!-- measured:seen -->
| What was changed | callback refuses, ordinary words | callback refuses, a phrase on its list | Plain lookup refuses |
|---|---|---|---|
| a number ("640 to 480" becomes "640 to 320") | 40 of 40 | | 40 of 40 |
| the tool, for another one | 40 of 40 | | 39 of 40 |
| who did it | 0 of 187 | 80 of 80 | 0 of 267 |
| the direction | 0 of 160 | 80 of 80 | 0 of 240 |
| a "not" dropped or overtaken | 0 of 160 | 80 of 80 | 0 of 240 |
| the scope | 0 of 199 | 80 of 80 | 0 of 279 |
<!-- /measured -->

It sees numbers, tools and the phrases on its own list, such as "led a team", "doubled" or
"thousands". Said in ordinary words, a change in who did the work, the direction, a "not" or the
scope goes through. The words tried are few: between four and eight per row, in one sentence
pattern. These are counts of what the check can do, not of how often models make such changes.

callback has four rules the plain lookup lacks. One is that list of phrases. The other three keep
true bullets from being refused, and two of them let false ones in:

<!-- measured:rules -->
| Bullet | | callback refuses | without the rule | Plain lookup refuses |
|---|---|---|---|---|
| worked-out percentages | true | 0 of 40 | 39 of 40 | 39 of 40 |
| the right percentage, direction reversed | **false** | 0 of 40 | 39 of 40 | 39 of 40 |
| the right percentage, said of something the fact never names | **false** | 0 of 40 | 39 of 40 | 39 of 40 |
| the percentage plus one point | **false** | 40 of 40 | 40 of 40 | 40 of 40 |
| the percentage of the wrong number | **false** | 40 of 40 | 40 of 40 | 40 of 40 |
| rounded figures | true | 0 of 11 | 4 of 11 | 11 of 11 |
| a figure off by 0.4% | **false** | 0 of 14 | 14 of 14 | 14 of 14 |
| a figure rounded one step too far | **false** | 11 of 11 | 11 of 11 | 11 of 11 |
| short tool names | true | 2 of 13 | 13 of 13 | 11 of 13 |
| the short name of a related tool | **false** | 13 of 13 | 13 of 13 | 13 of 13 |
<!-- /measured -->

A worked-out percentage is accepted whatever it is said about, and a figure within 0.5% of the true
one counts as the same.

<!-- measured:model_line -->
A small open entailment model, asked about the same bullets, refused 114 of the 120 with a changed direction, "not" or scope. It missed all 40 where only who did the work changed, and refused 21 of 40 true percentages. On 1,209 of the RAGTruth sentences it also refused 81% of those nobody had marked. **Limit:** "caught" counts only inventions that people marked. Later marking found several times as many invented passages, so a refusal of an unmarked sentence may be right.
<!-- /measured -->

An AI agent wrote the facts, the templates and the false bullets, knowing how the check works.
[`evals/invented-text/`](evals/invented-text/) has the rules, each set committed before it was run,
the data and more tables.

## What the tool does about it

`callback build` used to print "pass" for a bullet it couldn't judge. It now says what it looked
for, and its report lists every bullet it let through beside the confirmed facts under it, for the
candidate to read. The last bullet here is false, and all the program can say is "nothing flagged":

![Terminal output of scripts/demo.py. A draft with an invented number and tool is refused with three
fixes listed. Without that bullet it goes through. A third draft claims "Led 300 engineers using
Python"; it goes through too, and is listed beside its fact, "Cut the review queue to 300 items
using Python".](docs/images/demo.svg)

Sorting that list by how many words differ from the fact was tried and dropped: true rewordings
differ more than false claims do.

## Use it

```bash
uv sync --locked
claude --plugin-dir /path/to/callback   # from the folder you work in
```

Then ask Claude to tailor your resume to a posting. Three things stay yours: confirming a fact,
reading the list above, and sending the application. callback never submits anything, and it refuses
to read LinkedIn, Indeed, Handshake, Workday and Glassdoor.

It also re-reads each PDF with a deliberately simple text extractor, looks for hidden text, finds
postings on employers' own boards and keeps a record of what was sent.
[`docs/how-it-works.md`](docs/how-it-works.md) maps the checks and the code,
[`docs/using-callback.md`](docs/using-callback.md) covers every command.

## Limits

- **No rate for real resumes.** The measured rates come from other kinds of text, and the resume
  bullets are built from templates. Whether the tool helps anyone get an interview is unknown.
- **The marks are not perfect.** The first marks miss more than half of the sentences that the fuller
  ones mark, so some refusals they count as wrong may be right. The fuller marks came about with a
  language model's help, and probably still miss some inventions.
- **A false fact passes.** The check compares a draft with what the candidate confirmed, and
  nothing else.
- **Little recorded use.** The history records one real resume built with it (#17) and no outside users.

[`docs/limitations.md`](docs/limitations.md) has the full list.

## How it was made

callback was written with Claude Code agents. An agent also designed, ran and wrote up the
measurement on this page. Commits carry a Claude co-author line where one was added; an older
contributor guide asked for it to be left out, so a commit without it may still be an agent's.

MIT license; see [`LICENSE`](LICENSE).
