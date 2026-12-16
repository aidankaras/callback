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

None so far.
