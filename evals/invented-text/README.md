# How much invented text gets past the check

[`protocol.md`](protocol.md) holds the question, the data, the rules and how the results were to be
read. It was committed before the test split was scored. This page holds every result; the front page
has the [short version](../../README.md#how-well-the-check-works).

## What the marks miss

Every rate on RAGTruth here counts a sentence as holding an invention only if someone marked one.
Two later markings of the same answers say that RAGTruth's own marks, the *first marks* below, miss
most inventions:

- **RAGTruth++** marked 408 of the test answers again, all news summaries and question answering. It
  has 865 invented spans where the marks used here have 86
  ([dataset](https://huggingface.co/datasets/blue-guardrails/ragtruth-plus-plus),
  [paper that reports both counts](https://arxiv.org/abs/2603.27752)). It states no license, so it
  isn't used here.
- **RAGTruth-Enhance**, by the authors of that paper, covers the whole test split and holds 4,749
  spans where the first marks have 1,533. These are the *fuller marks* below.

The fuller marks have limits of their own. A language model judged every answer first. Only where it
disagreed with the first marks, in 1,546 of 2,675 answers, did two of the paper's authors review the
answer. In the file the marks of all 1,546 differ from the first ones, in place or in kind: in no
answer the model picked did the authors leave the first marks as they were. So the fuller marks may
follow the model closely, and the paper doesn't say which model it was or whether the two saw what it
said. The other answers keep the first marks, and an invention there that the model also passed over
is still unmarked. [`protocol.md`](protocol.md) has the source, the file hashes and how the rows map.

<!-- measured:moved -->
Of the 3,658 sentences with a fuller mark, 2,166 (59%) have none of the first marks; 177 of the 1,669 with a first mark lost it. Of the 1,902 refusals by callback's check that the first marks count as wrong, 298 (16%) hold a fuller mark; 21 of the 407 they count as right no longer do. **Limit:** "caught" counts only inventions that are marked. The first marks hold a third as many passages as the fuller ones. For the fuller ones a language model picked the 58% of answers that two of their authors reviewed; the rest kept the first marks, so some inventions are probably still unmarked.
<!-- /measured -->

The passages they add also suit one detector more than another: a smaller share of them holds
a digit or a capitalised word, which both callback and the plain lookup look at.

<!-- measured:suited -->
A digit, or a capitalised word after the first word, stands in 37% of the 1,533 passages of the first marks and in 29% of the 4,749 passages of the fuller marks. Of the 2,166 sentences that only the fuller marks mark, word novelty refuses 19.5% [17.4, 21.7], callback's check refuses 13.8% [12.2, 15.4] and the plain lookup refuses 12.4% [10.9, 14.0]. **Limit:** "caught" counts only inventions that are marked. The first marks hold a third as many passages as the fuller ones. For the fuller ones a language model picked the 58% of answers that two of their authors reviewed; the rest kept the first marks, so some inventions are probably still unmarked.
<!-- /measured -->

So part of the distance between callback and word novelty on the fuller marks comes from what was
added. That doesn't show which marks are right: people may have overlooked such passages the first
time, or a model may be quicker to call them invented.

"Caught" is therefore the share of *marked* inventions under either set, and a refusal counted as
wrong may be right.

## Results on RAGTruth's test split, by the first and the fuller marks

The rules, the measures and the reading were committed before anything was scored on the fuller
marks. Both sets are about the same 20,330 sentences, and what each detector refuses is the same; only
the marks differ. The last row has as many refusals in each answer as callback's check, on sentences
drawn at random, worked out as expected values. The number to compare a rate with is that row under
the same marks, not the same row under the other marks. The check changed after both scorings, on
2026-12-26 and 27, and every table on RAGTruth here holds the new counts; 10 of the 20,330 verdicts
differ, and [Changes](protocol.md#changes) has the rates from before.

In short:

<!-- measured:ragtruth -->
| | Caught, first marks | Caught, fuller marks | Refusals that held one, first marks | Refusals that held one, fuller marks |
|---|---|---|---|---|
| callback's check | 24.4% [21.6, 27.5] | 18.7% [17.1, 20.4] | 17.6% [15.3, 20.1] | 29.6% [27.1, 32.2] |
| plain lookup | 23.8% [21.1, 26.6] | 17.7% [16.0, 19.4] | 18.7% [16.0, 21.4] | 30.5% [27.7, 33.3] |
| word novelty | 25.6% [22.8, 28.4] | 22.7% [20.8, 24.7] | 16.7% [14.8, 18.7] | 32.6% [30.4, 34.8] |
| as many refusals, placed at random | 16.3% [15.2, 17.6] | 14.7% [13.7, 15.7] | 11.8% [10.5, 13.3] | 23.3% [21.7, 25.0] |

**Limit:** "caught" counts only inventions that are marked. The first marks hold a third as many passages as the fuller ones. For the fuller ones a language model picked the 58% of answers that two of their authors reviewed; the rest kept the first marks, so some inventions are probably still unmarked.
<!-- /measured -->

The sentences are the test split of [RAGTruth](https://github.com/ParticleMedia/RAGTruth): web
answers, news summaries and business descriptions, not resumes. Brackets are 95% intervals. The plain
lookup asks whether each number and capitalised word stands in the source. Word novelty, a cruder
rule, refuses a sentence when more than 77% of its content words are absent from the source.

By either set of marks callback is no better than the lookup: the differences lie within the 3 points
[set beforehand](protocol.md) as too small to count. By the fuller marks word novelty catches more
than callback does. A refusal holds a marked invention more often by the fuller marks mostly because more
sentences are marked: the last row, refusing at random, rises about as much. What callback's extra
rules are worth shows on [resume bullets](#results-on-the-resume-bullets).

By sentence, in full:

<!-- measured:sentences -->
| | Caught, first marks | Caught, fuller marks | Caught at the marked words, first marks | Caught at the marked words, fuller marks | Unmarked refused, first marks | Unmarked refused, fuller marks |
|---|---|---|---|---|---|---|
| callback's check | 24.4% [21.6, 27.5] | 18.7% [17.1, 20.4] | 20.7% [17.8, 23.6] | 13.0% [11.3, 14.7] | 10.2% [9.5, 10.9] | 9.7% [9.0, 10.4] |
| plain lookup | 23.8% [21.1, 26.6] | 17.7% [16.0, 19.4] | 20.1% [17.3, 22.8] | 12.3% [10.7, 14.0] | 9.3% [8.6, 9.9] | 8.9% [8.2, 9.5] |
| word novelty | 25.6% [22.8, 28.4] | 22.7% [20.8, 24.7] | 24.6% [21.9, 27.3] | 22.4% [20.4, 24.3] | 11.4% [10.3, 12.5] | 10.3% [9.3, 11.5] |
| as many refusals, placed at random | 16.3% [15.2, 17.6] | 14.7% [13.7, 15.7] |  |  | 10.9% [10.2, 11.6] | 10.6% [9.9, 11.3] |

**Limit:** "caught" counts only inventions that are marked. The first marks hold a third as many passages as the fuller ones. For the fuller ones a language model picked the 58% of answers that two of their authors reviewed; the rest kept the first marks, so some inventions are probably still unmarked.
<!-- /measured -->

Caught at the marked words: the sentence was refused, and a word it was refused for stands inside
the marks. From the first marks to the fuller ones that rate falls by more than a third for callback's
check and for the plain lookup, and by about a tenth for word novelty.

Where the refusals stand, of all refusals:

<!-- measured:flags -->
| | On a marked sentence, first marks | On a marked sentence, fuller marks | At the marked words, first marks | At the marked words, fuller marks |
|---|---|---|---|---|
| callback's check | 17.6% [15.3, 20.1] | 29.6% [27.1, 32.2] | 14.9% [12.7, 17.4] | 20.6% [18.2, 23.1] |
| plain lookup | 18.7% [16.0, 21.4] | 30.5% [27.7, 33.3] | 15.8% [13.2, 18.5] | 21.2% [18.4, 24.0] |
| word novelty | 16.7% [14.8, 18.7] | 32.6% [30.4, 34.8] | 16.1% [14.2, 18.0] | 32.1% [29.9, 34.3] |
| as many refusals, placed at random | 11.8% [10.5, 13.3] | 23.3% [21.7, 25.0] |  |  |

**Limit:** "caught" counts only inventions that are marked. The first marks hold a third as many passages as the fuller ones. For the fuller ones a language model picked the 58% of answers that two of their authors reviewed; the rest kept the first marks, so some inventions are probably still unmarked.
<!-- /measured -->

The rates at the marked words, here and above, favour word novelty: it refuses for every new word in a
sentence that is mostly new words, so some of them nearly always stand inside the marks.

`callback build` refuses a whole draft for one sentence, so an answer counts as blocked when at least
one of its sentences is refused. It can be blocked for the wrong sentence:

<!-- measured:answers -->
| | Marks | Answers with a marked invention | Blocked | Of those, refused at a marked sentence | Answers without one | Blocked |
|---|---|---|---|---|---|---|
| callback's check | first | 943 | 73.4% [70.1, 76.5] | 44.5% [40.5, 48.5] | 1,732 | 39.5% [36.6, 42.2] |
| callback's check | fuller | 1,582 | 63.7% [60.8, 66.5] | 52.0% [48.5, 55.5] | 1,093 | 33.8% [30.4, 37.0] |
| plain lookup | first | 943 | 70.3% [67.2, 73.5] | 44.3% [40.4, 48.3] | 1,732 | 36.4% [33.6, 39.1] |
| plain lookup | fuller | 1,582 | 60.4% [57.6, 63.3] | 50.6% [47.1, 54.2] | 1,093 | 30.8% [27.7, 34.0] |
| word novelty | first | 943 | 69.4% [65.4, 73.0] | 51.4% [47.0, 55.6] | 1,732 | 31.1% [28.3, 33.7] |
| word novelty | fuller | 1,582 | 59.4% [55.7, 62.8] | 61.3% [57.6, 64.8] | 1,093 | 23.1% [20.4, 25.8] |
| as many refusals, placed at random | first | 943 | 73.4% [70.1, 76.5] | 32.3% [30.5, 34.1] | 1,732 | 39.5% [36.6, 42.2] |
| as many refusals, placed at random | fuller | 1,582 | 63.7% [60.8, 66.5] | 42.9% [41.1, 44.6] | 1,093 | 33.8% [30.4, 37.0] |

**Limit:** "caught" counts only inventions that are marked. The first marks hold a third as many passages as the fuller ones. For the fuller ones a language model picked the 58% of answers that two of their authors reviewed; the rest kept the first marks, so some inventions are probably still unmarked.
<!-- /measured -->

Random refusals block the same answers as callback's check because they are as many in each.

Callback's check minus each of the others, in points:

<!-- measured:differences -->
| callback's check minus | Marks | Caught | Refusals that held one | Unmarked refused |
|---|---|---|---|---|
| plain lookup | first | +0.6 [-0.7, +1.8] | -1.0 [-2.0, -0.1] | +0.9 [+0.6, +1.3] |
| plain lookup | fuller | +1.0 [+0.3, +1.7] | -0.8 [-1.8, +0.2] | +0.9 [+0.5, +1.2] |
| word novelty | first | -1.2 [-5.2, +3.0] | +0.9 [-1.3, +3.3] | -1.2 [-2.5, +0.0] |
| word novelty | fuller | -4.0 [-6.8, -1.2] | -2.9 [-5.7, +0.0] | -0.6 [-1.9, +0.6] |
| as many refusals, placed at random | first | +8.1 [+6.1, +10.3] | +5.8 [+4.4, +7.3] | -0.7 [-0.9, -0.5] |
| as many refusals, placed at random | fuller | +4.0 [+2.9, +5.1] | +6.4 [+4.7, +8.0] | -0.9 [-1.1, -0.6] |

Against the plain lookup, by the rule set beforehand: no better on the first marks, no better on the fuller ones.

**Limit:** "caught" counts only inventions that are marked. The first marks hold a third as many passages as the fuller ones. For the fuller ones a language model picked the 58% of answers that two of their authors reviewed; the rest kept the first marks, so some inventions are probably still unmarked.
<!-- /measured -->

"No better" means that both differences from the lookup, caught and unmarked refused, have intervals
within 3 points of zero. On the fuller marks the check catches slightly more than the lookup and
refuses slightly more unmarked sentences. Most of the extra refusals come from its list of claim
words: "recommended" is on it because "Sam recommended me" is a claim in a cover letter, and it is an
ordinary word about a restaurant.

Sentence by sentence, word novelty does better than callback's check by the fuller marks: it catches
more, without a clear difference in unmarked sentences refused. Its refusals also hold a marked
invention slightly more often, but that interval reaches zero, so the difference isn't clear. By whole
answers, callback's check blocks a few more of those with a marked invention, and many more of those
without one. The rule set beforehand covers the lookup only; this is read from the tables. The limit of
77% was chosen on the first marks and not again.

The check does find marked sentences more often than chance, by either set of marks.

What this doesn't show: how often callback is right on resumes, how much is invented in text no one
has marked, or which set of marks is right where they disagree.

## By the first marks only

These tables were not scored on the fuller marks. By kind of text, for callback's check:

<!-- measured:tasks -->
| Text | Sentences | With a marked invention | Caught | Refusals that held one | Unmarked refused |
|---|---|---|---|---|---|
| facts to prose | 8,237 | 11% | 20.0% [17.3, 22.9] | 18.0% [15.6, 20.5] | 11.7% [10.9, 12.4] |
| news summary | 5,084 | 5% | 30.0% [23.8, 37.0] | 12.7% [10.0, 15.6] | 11.3% [9.7, 12.9] |
| question answering | 7,009 | 7% | 30.0% [22.5, 38.5] | 21.8% [15.4, 28.6] | 7.7% [6.4, 9.1] |

**Limit:** "caught" counts only inventions that people marked. Later marking found several times as many invented passages, so a refusal of an unmarked sentence may be right.
<!-- /measured -->

With one part removed, and against the plain lookup:

<!-- measured:parts -->
| | Marked inventions caught | Refusals that held a marked one | Unmarked sentences refused |
|---|---|---|---|
| callback's check | 24.4% | 17.6% | 10.2% |
| callback without rounding | 24.9% | 17.9% | 10.2% |
| callback without name forms | 24.4% | 17.6% | 10.2% |
| callback without claim words | 23.7% | 18.9% | 9.1% |
| plain lookup | 23.8% | 18.7% | 9.3% |

**Limit:** "caught" counts only inventions that people marked. Later marking found several times as many invented passages, so a refusal of an unmarked sentence may be right.
<!-- /measured -->

Without rounding the check would catch a little more here, since a rounded number that people
marked as wrong can still match.

The adapter reads the source in the check's favour, and some refusals are its fault: a source that
says "CA" does not back "California", and "Monday" does not back "Mondays".

<!-- measured:implicit -->
In 112 marked sentences the annotators noted that the added words are true, only absent from the source. Counting those as unmarked, the check catches 24.6% and 16.6% of its refusals held a marked one. **Limit:** "caught" counts only inventions that people marked. Later marking found several times as many invented passages, so a refusal of an unmarked sentence may be right.
<!-- /measured -->

## Results on the resume bullets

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

The check sees numbers, tools and the phrases on its own list, such as "led a team", "doubled" or
"thousands". Said in ordinary words, a change in who did the work, the direction, a "not" or the
scope goes through. The words tried are few: between four and eight per row, in one sentence
pattern. These are counts of what the check can do, not of how often models make such changes. An AI
agent wrote the facts, the templates and the false bullets, knowing how the check works.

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

The rule for percentages works only where a fact declares, in its field `derived`, that the percentage
may be worked out from two of its figures. Every fact here declares it. In use few do: the skill tells
Claude to write that field rarely. For the others the column "without the rule" is what happens, and a
right percentage is refused like a wrong one:

<!-- measured:declared -->
Of the true bullets with a worked-out percentage, a rounded figure or a short name, callback refuses 2 of 64 when each fact declares its percentage, and 41 of 64 when none does. The lookup refuses 61 of 64.
<!-- /measured -->

A declared percentage is accepted whatever it is said about, and a figure within 0.5% of the true one
counts as the same.

The first set alone, one wording per fact and change. The direction bullets also swap the two
numbers, so that the sentence stays coherent:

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

The true bullets, with each extra rule removed in turn. "callback" is again the check on facts that
declare their percentage:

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

The rule for worked-out figures compares a declared percentage by size alone and doesn't look at what it is
said about. The lookup refuses nearly every worked-out percentage, true or false, because none of
them stands in the fact.

The order of the review list failed the bar of 75%:

<!-- measured:order -->
160 changed and 142 true bullets got through. Over all pairs of one of each, the changed bullet had more differing words in 31% (ties count half).
<!-- /measured -->

Dropping a "not" changes one word, while a fair rewording changes four or five. The list stays in
page order.

## A small model on the same texts

Added after the results above were known, as a comparison only.

<!-- measured:model_line -->
A small open entailment model, asked about the same bullets, refused 114 of the 120 with a changed direction, "not" or scope. It missed all 40 where only who did the work changed, and refused 21 of 40 true percentages. On 1,209 of the RAGTruth sentences it also refused 81% of those nobody had marked. **Limit:** "caught" counts only inventions that people marked. Later marking found several times as many invented passages, so a refusal of an unmarked sentence may be right.
<!-- /measured -->

On the resume bullets:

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
| callback's check | 25.8% [15.1, 37.0] | 16.4% [9.0, 25.5] | 11.4% [8.1, 15.3] |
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
| `ragtruth.py` | turns RAGTruth into `ragtruth-test.csv`, and the fuller marks into `ragtruth-enhance.csv` |
| `ragtruth-test.csv` | 20,330 sentences as ids, offsets and verdicts: 0 let through, 1 refused, 2 refused and pointing at a marked span |
| `ragtruth-enhance.csv` | for the same sentences in the same order, what the fuller marks change: whether one is marked, and whether a refusal points at it |
| `ragtruth-spans.csv` | every marked passage of both sets, as offsets, and whether it holds a digit or a capitalised word after its first word |
| `answers.py` | the measures on both sets of marks: sentences caught, answers blocked, refusals on a marked passage, refusals at random |
| `facts.csv`, `pairs.py`, `pairs.csv` | the invented facts, the templates, the bullets with verdicts |
| `entailment.py`, `entailment.csv`, `entailment-ragtruth.csv` | the small model's answers |
| `more.py`, `more.csv` | the second set: near misses of the extra rules, and six wordings of each change |
| `fixtures.yaml` | small cases worked out by hand, for `scripts/check.py` |
| `score.py` | every rate, interval and table |

The sentences themselves are not here. They come from news articles, web pages and Yelp, whose terms
RAGTruth's MIT license can't pass on.

`ragtruth-enhance.csv` and the fuller marks in `ragtruth-spans.csv` are derived from *A toolkit for ase 2026 research track paper RT4CHART*, creators
given as "Anonymous", [doi.org/10.5281/zenodo.19249142](https://doi.org/10.5281/zenodo.19249142), under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Changed: its marked spans are reduced to
yes or no for each sentence and each refusal, and to offsets with a yes or no; its texts are left out.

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

For `ragtruth-enhance.csv` and `ragtruth-spans.csv`, take `RAGTruth-Enhance/dataset/response.jsonl` out of the
[archive](https://doi.org/10.5281/zenodo.19249142) into a second folder and add it. Both files' hashes
are checked first:

```bash
uv run python evals/invented-text/ragtruth.py --data FOLDER --split test --marks SECOND_FOLDER
```
