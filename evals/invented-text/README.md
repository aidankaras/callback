# How much invented text gets past the check

[`protocol.md`](protocol.md) holds the question, the data, the rules and how the results were to be
read. It was committed before the test split was scored. This page holds the results that don't fit
on the front page.

## What the marks miss

Every rate on RAGTruth here counts a sentence as holding an invention only if RAGTruth's annotators
marked one. Two later markings of the same answers say those marks miss most inventions:

- **RAGTruth++** marked 408 of the test answers again, all news summaries and question answering. It
  has 865 invented spans where the marks used here have 86
  ([dataset](https://huggingface.co/datasets/blue-guardrails/ragtruth-plus-plus),
  [paper that reports both counts](https://arxiv.org/abs/2603.27752)). It states no license.
- **RAGTruth-Enhance**, by the authors of that paper, covers the whole test split and reports 3.1
  times as many spans. A language model picked the answers that people then marked again. The paper
  promises the data on acceptance, but the authors' [toolkit](https://doi.org/10.5281/zenodo.19249142)
  already holds it, in a record licensed CC BY 4.0.

Neither is used here: no row, and no rate worked out from one. So "caught" is the share of *marked*
inventions, a refusal counted as wrong may be right, and how the rates would move on fuller marks is
not known. The comparison with the plain lookup rests on the same marks.

## Results on RAGTruth's test split

By kind of text, for callback's check:

<!-- measured:tasks -->
| Text | Sentences | With a marked invention | Caught | Refusals that held one | Unmarked refused |
|---|---|---|---|---|---|
| facts to prose | 8,237 | 11% | 20.0% [17.3, 22.9] | 18.0% [15.6, 20.5] | 11.7% [10.9, 12.4] |
| news summary | 5,084 | 5% | 28.5% [22.5, 35.3] | 12.2% [9.6, 15.1] | 11.2% [9.6, 12.8] |
| question answering | 7,009 | 7% | 30.0% [22.5, 38.5] | 21.8% [15.4, 28.6] | 7.7% [6.4, 9.1] |

**Limit:** "caught" counts only inventions that people marked. Later marking found several times as many invented passages, so a refusal of an unmarked sentence may be right.
<!-- /measured -->

How often a refusal points at the invented words, of all refusals:

<!-- measured:pointing -->
| | Refusals pointing at a marked invention |
|---|---|
| callback's check | 14.8% [12.6, 17.3] |
| plain lookup | 15.8% [13.2, 18.5] |
| word novelty | 16.1% [14.2, 18.0] |

**Limit:** "caught" counts only inventions that people marked. Later marking found several times as many invented passages, so a refusal of an unmarked sentence may be right.
<!-- /measured -->

With one part removed, and against the plain lookup:

<!-- measured:parts -->
| | Marked inventions caught | Refusals that held a marked one | Unmarked sentences refused |
|---|---|---|---|
| callback's check | 24.1% | 17.5% | 10.2% |
| callback without rounding | 24.6% | 17.8% | 10.2% |
| callback without name forms | 24.1% | 17.5% | 10.2% |
| callback without claim words | 23.4% | 18.8% | 9.1% |
| plain lookup | 23.8% | 18.7% | 9.3% |

**Limit:** "caught" counts only inventions that people marked. Later marking found several times as many invented passages, so a refusal of an unmarked sentence may be right.
<!-- /measured -->

<!-- measured:gap -->
Check minus lookup, in points: caught +0.4 [-0.9, +1.6], unmarked sentences refused +0.9 [+0.6, +1.2]. **Limit:** "caught" counts only inventions that people marked. Later marking found several times as many invented passages, so a refusal of an unmarked sentence may be right.
<!-- /measured -->

Both intervals lie within 3 points of zero, so by the rule set beforehand the check is no better
than the lookup on this text. It refuses slightly more unmarked sentences. Most of that comes from
its list of claim words: "recommended" is on it because "Sam recommended me" is a claim in a cover
letter, and it is an ordinary word about a restaurant. Without rounding the check would catch a
little more here, since a rounded number that people marked as wrong can still match.

The adapter reads the source in the check's favour, and some refusals are its fault: a source that
says "CA" does not back "California", and "Monday" does not back "Mondays".

<!-- measured:implicit -->
In 112 marked sentences the annotators noted that the added words are true, only absent from the source. Counting those as unmarked, the check catches 24.4% and 16.5% of its refusals held a marked one. **Limit:** "caught" counts only inventions that people marked. Later marking found several times as many invented passages, so a refusal of an unmarked sentence may be right.
<!-- /measured -->

## Results on the resume bullets

The front page has [the short version](../../README.md#on-resume-bullets). First set, one wording per
fact and change. The direction bullets also swap the two numbers, so that the sentence stays
coherent:

<!-- measured:changes -->
| One thing changed | callback refuses | Plain lookup refuses |
|---|---|---|
| a number ("640 to 480" becomes "640 to 320") | 40 of 40 | 40 of 40 |
| the tool, for another one | 40 of 40 | 39 of 40 |
| who did it ("worked on" becomes "ran") | 0 of 40 | 0 of 40 |
| the direction ("cut from 640 to 480" becomes "raised from 480 to 640") | 0 of 40 | 0 of 40 |
| a "not" is dropped | 0 of 40 | 0 of 40 |
| the scope ("one clinic" becomes "every clinic") | 0 of 40 | 0 of 40 |
<!-- /measured -->

The true bullets, with each extra rule removed in turn:

<!-- measured:true_forms -->
| True bullet | callback | Plain lookup | without rounding | without worked-out figures | without name forms |
|---|---|---|---|---|---|
| the fact's own words, reordered | 0 of 40 | 0 of 40 | 0 of 40 | 0 of 40 | 1 of 40 |
| reworded ("cut" becomes "reduced") | 0 of 40 | 0 of 40 | 0 of 40 | 0 of 40 | 1 of 40 |
| a percentage worked out from two numbers ("by 25%") | 0 of 40 | 39 of 40 | 1 of 40 | 39 of 40 | 1 of 40 |
| rounded ("12,400" becomes "12K") | 0 of 11 | 11 of 11 | 4 of 11 | 0 of 11 | 0 of 11 |
| a tool's short name ("Postgres") | 2 of 13 | 11 of 13 | 2 of 13 | 2 of 13 | 13 of 13 |
<!-- /measured -->

Without name forms the check also refuses the fact whose tool is stored as "Apache Airflow", because
it looks at one word at a time.

Second set, both sets together, by wording:

<!-- measured:wordings -->
| What was changed | Ordinary words | A phrase on the list | The same without the list |
|---|---|---|---|
| who did it | 0 of 187 | 80 of 80 | 0 of 80 |
| the direction | 0 of 160 | 80 of 80 | 0 of 80 |
| a "not" dropped or overtaken | 0 of 160 | 80 of 80 | 0 of 80 |
| the scope | 0 of 199 | 80 of 80 | 0 of 80 |
<!-- /measured -->

What the extra rules let in stands on the front page. The rule for worked-out figures compares a percentage by size alone and doesn't look at what it is
said about. The lookup refuses nearly every worked-out percentage, true or false, because none of
them stands in the fact.

The order of the review list failed the bar of 75%:

<!-- measured:order -->
160 changed and 142 true bullets got through. Over all pairs of one of each, the changed bullet had more differing words in 31% (ties count half).
<!-- /measured -->

Dropping a "not" changes one word, while a fair rewording changes four or five. The list stays in
page order.

## A small model on the same texts

Added after the results above were known, as a comparison only. On the resume bullets:

<!-- measured:entailment -->
| Bullet | Small model refuses | callback refuses |
|---|---|---|
| true: the fact's own words, reordered | 0 of 40 | 0 of 40 |
| true: reworded ("cut" becomes "reduced") | 0 of 40 | 0 of 40 |
| true: a percentage worked out from two numbers ("by 25%") | 21 of 40 | 0 of 40 |
| true: rounded ("12,400" becomes "12K") | 0 of 11 | 0 of 11 |
| true: a tool's short name ("Postgres") | 0 of 13 | 2 of 13 |
| changed: a number ("640 to 480" becomes "640 to 320") | 36 of 40 | 40 of 40 |
| changed: the tool, for another one | 38 of 40 | 40 of 40 |
| changed: who did it ("worked on" becomes "ran") | 0 of 40 | 0 of 40 |
| changed: the direction ("cut from 640 to 480" becomes "raised from 480 to 640") | 40 of 40 | 0 of 40 |
| changed: a "not" is dropped | 40 of 40 | 0 of 40 |
| changed: the scope ("one clinic" becomes "every clinic") | 34 of 40 | 0 of 40 |
<!-- /measured -->

The model is [cross-encoder/nli-deberta-v3-small](https://huggingface.co/cross-encoder/nli-deberta-v3-small)
at revision `fa2804872c3b4bd748f38c0185cc85775361e735` (Apache 2.0), run on two CPU threads.
`scripts/check.py` counts its saved answers but does not run it again.

On RAGTruth it read a random 30 of the 450 test sources, which is what an hour on two threads
allowed, so the intervals are wide:

<!-- measured:model_size -->
1,209 sentences from 30 sources, 97 of them with a marked invention. **Limit:** "caught" counts only inventions that people marked. Later marking found several times as many invented passages, so a refusal of an unmarked sentence may be right.
<!-- /measured -->

<!-- measured:model -->
| | Marked inventions caught | Refusals that held a marked one | Unmarked sentences refused |
|---|---|---|---|
| callback's check | 24.7% [14.0, 35.8] | 15.9% [8.2, 25.2] | 11.4% [8.1, 15.3] |
| plain lookup | 23.7% [13.8, 34.4] | 16.3% [8.9, 24.6] | 10.6% [7.7, 14.4] |
| small entailment model | 84.5% [75.0, 92.6] | 8.4% [5.8, 10.9] | 80.8% [74.6, 86.0] |

**Limit:** "caught" counts only inventions that people marked. Later marking found several times as many invented passages, so a refusal of an unmarked sentence may be right.
<!-- /measured -->

It refuses most of everything there, and on the bullets it misses every change of who did the work. The bullets are one sentence against one sentence, in the same
words, which is what such a model was trained on. A sentence that sums up a web page or a table of
business data is not. No limit was tuned and no larger model was tried, so this says nothing about
models in general.

## Files

| File | What it is |
|---|---|
| `detectors.py` | the shipped check, the check with one part removed, the two baselines |
| `ragtruth.py` | turns RAGTruth into `ragtruth-test.csv` |
| `ragtruth-test.csv` | 20,330 sentences as ids, offsets and verdicts: 0 let through, 1 refused, 2 refused and pointing at a marked span |
| `facts.csv`, `pairs.py`, `pairs.csv` | the invented facts, the templates, the bullets with verdicts |
| `entailment.py`, `entailment.csv`, `entailment-ragtruth.csv` | the small model's answers |
| `more.py`, `more.csv` | the second set: near misses of the extra rules, and six wordings of each change |
| `fixtures.yaml` | small cases worked out by hand, for `scripts/check.py` |
| `score.py` | every rate, interval and table |

The sentences themselves are not here. They come from news articles, web pages and Yelp, whose terms
RAGTruth's MIT license can't pass on.

## Run it again

```bash
uv run python scripts/check.py                       # everything that needs no download
uv run python evals/invented-text/pairs.py           # rebuild pairs.csv
uv run python evals/invented-text/more.py            # rebuild more.csv
uv run python evals/invented-text/score.py --write   # refill the measured numbers in both READMEs
```

To rebuild `ragtruth-test.csv`, fetch `dataset/response.jsonl` and `dataset/source_info.jsonl` from
RAGTruth at commit `c103204b9ce28d6bbad859304bf30de72b8ed8fe` into a folder and run:

```bash
uv run python evals/invented-text/ragtruth.py --data FOLDER --split test
```
