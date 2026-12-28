# How the check is measured

Fixed before the test split was scored and before any detector was run on the resume bullets. The
commit that adds this file comes before the commit that adds the results; that order is the only
proof, and it is the author's own history, not an outside timestamp.

## The question

`callback` refuses text when a number, date, technology or name in it has no confirmed source, and
calls no language model to decide. How much invented text gets past such a check, how often is a
refusal right, and does it do better than a few lines of string lookup?

## Measurement 1: text written by language models, marked by people

**Data.** [RAGTruth](https://github.com/ParticleMedia/RAGTruth) at commit
`c103204b9ce28d6bbad859304bf30de72b8ed8fe` (MIT): answers by six language models to three kinds of
task, in which annotators marked the words that contradict or go beyond the source. `ragtruth.py`
checks the hashes of both files. Answers the annotators flagged as refusals or cut off are left out
(`quality` other than `good`).

**Splits.** The training split was used freely while writing the code. The test split is scored
once, whole, with the rules below. Nothing in the check, the adapter or the scoring changes
afterwards; a bug found later is fixed openly, with both results kept under "Changes".

**Unit.** One sentence, split at line breaks and at `.`, `!` or `?` followed by a space and a
capital, a digit or an opening quote or bracket. A sentence is *marked* when any marked span
overlaps it. Spans noted as true but absent from the source count as marked: the check is meant to
refuse exactly those.

**Adapter.** A source becomes one confirmed fact, read in the check's favour: every token counts as
a listed entity and every number as a recorded quantity. Opening hours stored as `9:0-22:30` also
count in their 12-hour form. Nothing in the source has dates or derived figures in callback's
sense, so those two rules have nothing to do here.

**Detectors**, all in `detectors.py`:

- callback's check, `core.checks.grounding.check_bullet`, as shipped;
- a plain lookup: every number and every capitalised word after the first must stand in the source,
  spelled the same way;
- word novelty: refuse when more than 77% of a sentence's content words are absent from the source.
  The limit was chosen on 300 random training sources so that it refuses as many unmarked
  sentences as the shipped check;
- refusing at random as often as the shipped check, computed, not run;
- the shipped check without rounding, without name forms, and without its list of claim words.

**Rates.** Caught: marked sentences refused, of all marked. Right: refused sentences that are
marked, of all refused. Pointing: refused sentences where a refused token overlaps a marked span, of
all refused. Wrongly refused: unmarked sentences refused, of all unmarked. How common marked
sentences are is printed beside them.

**Intervals.** 95%, percentile bootstrap, 2,000 resamples of whole sources, seed 0. The difference
between the shipped check and the lookup uses the same resamples for both.

**Reading the comparison.** If the intervals of both differences, caught and wrongly refused, lie
within 3 points of zero, the README says the check is no better than the lookup on this text. On 300
training sources the two were 1.3 and 0.9 points apart.

## Measurement 2: resume bullets with one thing changed

**Data.** `facts.csv` holds 40 invented facts about invented work. `pairs.py` fills templates from
them: a bullet that says what the fact says, the same bullet with one thing changed (a number, the
tool, who did the work, the direction, a dropped "not", the scope), and other true ways to say it
(reworded, a percentage worked out from two numbers, rounded, a tool's short name). Support is known
from construction, so there are no labels.

**What it can show.** Which changes the check can see and which true forms it accepts, as counts out
of 40 or fewer. Not how often models make such changes. The facts, the templates and the kinds of
change were written by an AI agent that knew how the check works, so the mix means nothing.

**Which parts earn their place.** The same bullets go through the check without rounding, without
worked-out figures and without name forms, and through the plain lookup.

**Ordering the review list.** `callback build` prints the bullets it lets through beside their
facts. They are ordered by how many words differ from the fact only if that order works here: over
all pairs of a changed and a true bullet that both got through, the changed one must have more
differing words in at least 75% (ties count half). Otherwise the list stays in page order.

## Changes

Rules: none changed after the test split was scored. The check itself did change, on 2026-12-26 and
27; the last entry below has both results.

Added after the results were known:

- A small entailment model as a comparison, on the resume bullets and on 30 random test sources. 100
  sources were planned; that run was stopped for time, before any of its answers were saved or seen,
  and started again with 30.
- The rates with the spans that annotators noted as true counted as unmarked.
- The second set of false bullets, below.
- On 2026-12-26, what the marks miss, beside every rate that rests on them, and "marked" in the
  labels of those rates. No rate changed.
- On the same day, the test split scored again on fuller marks, by the rules in the last section.
  Refusing at random now means as many refusals in each answer as the check has there; before, it
  meant as many over all sentences. The rate "caught at the invented words", now "caught at the
  marked words", moved from the front page's table to its first paragraph and the table in
  `README.md` here. It is not among the measures above, was at first left out of the pages, and was
  put back after a review: it is a share of the marked sentences, not of the refusals, and for
  callback and the lookup it falls further than "caught" does. The count of sentences and refusals
  that the two sets of marks judge differently was added after the results were known, and so was what kind of passage the fuller
  marks add and who refuses those sentences. Two
  corrections in that section after a second reader's recount, neither touching a rule or a rate: the
  old spans not kept are 310 and 156, not 309 and 155, which counted a span listed twice as one; and
  the inventions still unmarked for sure are those in answers that were not reviewed.
- On 2026-12-26 and 27 the check changed, though "Splits" above and "Rules kept" below say that it
  would not. First it learned to read names such as 3M, 7-Eleven and AT&T, then more numbers in
  words. The test split was counted again with the new check, and 10 of 20,330 verdicts changed, one
  by the names and nine by the numbers: nine sentences are refused that weren't, and one no longer
  is. Caught went from 24.1% to 24.4% on the first marks and from 18.6% to 18.7% on the fuller ones;
  refusals that held one went from 17.5% to 17.6% on the first marks and are 29.6% both times on the
  fuller ones. Against the lookup the reading is the same, "no better" on both. The tables that stay
  on the first marks were counted again too, callback's row beside the small model included; the
  model itself was not run again. `README.md` holds the new counts.

## Addition of 2026-12-15: what the extra rules let in, and other wordings

Written after the results above were known, by the same AI agent, which had read the check's code,
and committed before any detector ran on these bullets. `more.py` builds them from the same 40
facts. Every one claims something its fact does not say.

**Near misses.** Each is a false bullet that one of the extra rules might wave through:

- the worked-out percentage plus one point;
- the percentage worked out on the wrong base, the later number instead of the earlier one;
- the right percentage with the verb reversed ("raised" for "cut");
- the right percentage attached to something the fact never mentions ("and staff turnover by 25%");
- the second figure rounded one step too far in the flattering direction, where `pairs.py` has a
  rounded bullet;
- the second figure off by 0.4% in the flattering direction, where it is 1,000 or more. The check
  allows 0.5%, so these are expected to pass;
- the short name of a related tool, from a fixed table, where `pairs.py` has a short name.

The README prints them beside the true bullets the same rule saves: refused by the check, by the
check without that rule, and by the lookup. If a rule lets false bullets in that the lookup would
refuse, the README says which.

**Wordings.** The first set changes who, direction, "not" and scope in one to three wordings each,
which is few. Here each has six per fact: four in ordinary words and two that use a phrase from the
check's list of claim words ("sole developer", "doubled", "thousands", "dozens"). Counts are given
for the two groups apart.

## Addition of 2026-12-26: the same sentences, marked again

Written before callback's check, the lookup, word novelty or random flags were scored on the new
marks. The commit that adds this section and the code for the measures comes before the commit that
adds the results. Known beforehand: every result on the old marks, the counts below, and a few of
the new marks read to learn the file's format. No refusal had been set beside a new mark.

**Source.** RAGTruth-Enhance, from Yu, Zhang, Lin, Briand and Muñoz, *Retromorphic Testing with
Hierarchical Verification for Hallucination Detection in RAG*,
[arXiv 2603.27752v1](https://arxiv.org/abs/2603.27752v1), 29 March 2026. The file is in the authors'
archive, *A toolkit for ase 2026 research track paper RT4CHART*, creators given as "Anonymous",
[doi.org/10.5281/zenodo.19249142](https://doi.org/10.5281/zenodo.19249142), the record's only version,
27 March 2026. The record says CC BY 4.0; the archive holds no license file of its own.

| File | SHA-256 |
|---|---|
| `rt4hallucination-master.zip` | `9ba183c86c26aa292b96ffe3038286cdde5e63fc85f8b87518f8c13f65abd23d` |
| in it, `RAGTruth-Enhance/dataset/response.jsonl` | `f2ee6935862e54d757fa729120967e12d9e364671b95177a7ac2614ae16ad32b` |

**How the new marks were made**, by the paper's section 4.2. A language model, not named, judged
every answer. Where its judgment matched the old marks, they were left as they were; the authors
read 70 of those and report more than 98% as right. The other 1,546 answers, 58%, went to two of the
paper's authors, who reviewed each on their own and settled differences by talking; they report
fewer than 0.5% left in dispute. The paper doesn't say whether the two saw the model's judgment or
the old marks while reviewing, how often they agreed before talking, or whether the model was the
detector the paper presents. In the file, exactly 1,546 answers have marks that differ from the old
ones, so in no answer the model picked did the authors leave the old marks as they were. The new
marks are fuller. They are not independent of a model, and in the answers that were not reviewed, an
invention that the model also passed over is still unmarked.

**How the rows map.** The file holds 2,675 answers. They are the 2,675 test answers scored above,
by id, with the same source and the same text to the letter, so the sentences and offsets are the
same 20,330. RAGTruth's test split has 25 more, all with `quality` other than `good`, which were
never scored here; no answer of the new file is without a partner. Marked spans go from 1,533 to
4,749, and answers with at least one from 943 to 1,582: 676 answers gain their first mark and 37 lose
their last. Of the old spans, 310 are not in the new file with the same start and end, and 156 of
those overlap no new span.

**Rules kept.** Sentences, "marked", the adapter, the detectors and the limit of 77% stay as they
are above. That limit was chosen on the old marks of the training split and is not chosen again. The
check is not changed, whatever comes out.

**Measures**, in `answers.py`, each on the old and on the new marks. A *flag* is a refused sentence.
An answer is *blocked* when it has at least one, as `callback build` refuses a whole draft.

1. *Sentences caught*: marked sentences flagged, of all marked. Beside it, unmarked sentences
   flagged, of all unmarked.
2. *Answers blocked*: of the answers that hold a marked invention, those blocked; the same for the
   answers that hold none; and of the blocked answers that hold one, those where at least one flag
   stands on a marked sentence.
3. *Flags that hit a marked passage*: flags on a sentence that holds a marked invention, of all
   flags; and, more strictly, flags with a refused word inside the marked words.

**Compared**: callback's check, the plain lookup, word novelty, and flags placed at random: as many
in each answer as callback raised there, on sentences of that answer drawn without looking. The
random figures are expected values, worked out. Random flags block the same answers as callback by
construction, and refuse no word, so the strict form of measure 3 has no random figure.

**Intervals.** As above: 95%, 2,000 resamples of whole sources, seed 0, the same resamples for every
detector and for both sets of marks. Differences are callback's rate minus the other's.

**Reading.**

- *Against the lookup*, on the new marks, from the differences in measure 1. Both intervals within 3
  points of zero: "no better". Otherwise "better" when callback catches more, its interval wholly
  above zero, without flagging more unmarked sentences, or flags fewer without catching less; "worse"
  in the mirrored cases; "a trade" when it catches more and also flags more, or less and less; and
  "not told apart" when both intervals hold zero. If the word is "no better", "worse" or "not told
  apart", the front page says so.
- *Against random flags*: the flags find marked passages better than chance only if the interval of
  the difference in measure 3, first form, lies wholly above zero.
- *Old against new*: with more sentences marked, any flag, a random one too, is more often on a
  marked sentence. So a higher share of flags on marked sentences is not called an improvement, and
  the random figure on the same marks stands beside it.
- The front page shows both sets of marks side by side, whichever way the numbers move, and calls
  neither the truth.

Not scored again: the tables by kind of text, with one part removed, without the marks noted as true,
and the small model. They stay on the old marks and keep that limit.
