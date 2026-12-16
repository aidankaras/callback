# callback

[![CI](https://github.com/aidankaras/callback/actions/workflows/ci.yml/badge.svg)](https://github.com/aidankaras/callback/actions/workflows/ci.yml)

callback is a Claude Code plugin that tailors a resume or cover letter to a job posting. The
candidate confirms a list of facts; Claude drafts from them; then a program with no language model
in it refuses the draft if it finds a number, date, tool or name that no confirmed fact backs.

**How much invented text gets past a check like that?**

<!-- measured:headline -->
On 20,330 sentences written by language models, in which people had marked the invented parts, the check caught **24%** of the 1,669 sentences with an invention and let 76% through. Of the 2,301 sentences it refused, **18%** held an invention, and in 15% it pointed at the invented words.
<!-- /measured -->

<!-- measured:ragtruth -->
| | Inventions caught | Refusals that held an invention | Refusals pointing at it | Unmarked sentences refused |
|---|---|---|---|---|
| callback's check | 24.1% [21.4, 27.2] | 17.5% [15.2, 20.0] | 14.8% [12.6, 17.3] | 10.2% [9.5, 10.9] |
| plain lookup | 23.8% [21.1, 26.6] | 18.7% [16.0, 21.4] | 15.8% [13.2, 18.5] | 9.3% [8.6, 9.9] |
| word novelty | 25.6% [22.8, 28.4] | 16.7% [14.8, 18.7] | 16.1% [14.2, 18.0] | 11.4% [10.3, 12.5] |
| refusing at random, as often | 11.3% | 8.2% | | 11.3% |
<!-- /measured -->

The sentences are the test split of [RAGTruth](https://github.com/ParticleMedia/RAGTruth): web
answers, news summaries and business descriptions, not resumes. Brackets are 95% intervals. On this
text callback is no better than a plain lookup that asks whether each number and capitalised word
stands in the source. Its extra rules earn their place only on resume bullets, below.

```bash
uv run --locked python scripts/check.py   # checks every number here against the saved data, offline
```

Needs Python 3.12 or 3.13 and [`uv`](https://docs.astral.sh/uv/).

## On resume bullets

40 invented facts, each turned into a true bullet and into the same bullet with one thing changed:

<!-- measured:changes -->
| One thing changed | callback refuses | Plain lookup refuses |
|---|---|---|
| a number ("640 to 480" becomes "640 to 320") | 40 of 40 | 40 of 40 |
| the tool, for another one | 40 of 40 | 39 of 40 |
| who did it ("worked on" becomes "ran") | 0 of 40 | 0 of 40 |
| the direction ("cut" becomes "raised") | 0 of 40 | 0 of 40 |
| a "not" is dropped | 0 of 40 | 0 of 40 |
| the scope ("one clinic" becomes "every clinic") | 0 of 40 | 0 of 40 |
<!-- /measured -->

Numbers and tools are what it can see. Who did the work, whether a figure rose or fell, a dropped
"not" and the scope all pass. These are counts of what the check can do, not of how often models
make such changes.

<!-- measured:model_line -->
A small open entailment model, asked about the same bullets, refused 114 of the 120 with a changed direction, "not" or scope. It is no way out yet: on 1,209 of the RAGTruth sentences it also refused 81% of those nobody had marked.
<!-- /measured -->

What the extra rules buy is fewer refusals of true bullets:

<!-- measured:true_forms -->
| True bullet | callback | Plain lookup | without rounding | without worked-out figures | without name forms |
|---|---|---|---|---|---|
| the fact's own words, reordered | 0 of 40 | 0 of 40 | 0 of 40 | 0 of 40 | 1 of 40 |
| reworded ("cut" becomes "reduced") | 0 of 40 | 0 of 40 | 0 of 40 | 0 of 40 | 1 of 40 |
| a percentage worked out from two numbers ("by 25%") | 0 of 40 | 39 of 40 | 1 of 40 | 39 of 40 | 1 of 40 |
| rounded ("12,400" becomes "12K") | 0 of 11 | 11 of 11 | 4 of 11 | 0 of 11 | 0 of 11 |
| a tool's short name ("Postgres") | 2 of 13 | 11 of 13 | 2 of 13 | 2 of 13 | 13 of 13 |
<!-- /measured -->

An AI agent wrote these facts and templates knowing how the check works.
[`evals/invented-text/`](evals/invented-text/) has the rules, fixed before the results, the data and
more tables.

## What the tool does about it

`callback build` used to print "pass" for a bullet it couldn't judge. It now says what it looked
for, and its report lists every bullet it let through beside the confirmed facts under it, for the
candidate to read. The last bullet here is false and no check in the program can tell:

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
- **The marks are not perfect.** People marked the sentences, and some inventions are probably
  unmarked, so a few of the wrong refusals may be right.
- **A false fact passes.** The check compares a draft with what the candidate confirmed, and
  nothing else.
- **Little recorded use.** The history records one real resume built with it (#17) and no outside users.

[`docs/limitations.md`](docs/limitations.md) has the full list.

## How it was made

callback was written with Claude Code agents. An agent also designed, ran and wrote up the
measurement on this page. Commits carry a Claude co-author line where one was added; an older
contributor guide asked for it to be left out, so a commit without it may still be an agent's.

MIT license; see [`LICENSE`](LICENSE).
