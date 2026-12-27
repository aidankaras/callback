# Does it help when Claude reads each bullet beside its facts?

**Kept, but a short list proves little, least of all from Sonnet.** The likeliest slip in a resume line is
to tell the person's part as the whole: "repaired nine boats" for "repaired 3 of the 9". callback mostly
holds facts as resume fragments, "Repaired 3 of the 9 boats". Over 40 made-up facts of that form, Opus 5.6
named every such slip that the program lets through. Sonnet 5.6 did too in groups of 15, but missed two when
each stood alone among faithful lines. One more line, tried by hand before this set was made, gets past
Sonnet most times it is asked among its own five neighbours over its fact as it stands, a fragment, and
never past Opus:

<!-- measured:partial-surroundings -->
| Overstated line | Its fact is | Asked | Sonnet 5.6 found | Opus 5.6 found |
| --- | --- | --- | --- | --- |
| the set's | a fragment | in groups of 15, two passes | 39 and 39 of 39 | 39 and 39 of 39 |
| the set's | a fragment | alone, above the example's five | 37 of 39, 95% [83, 99] | 39 of 39, 100% [91, 100] |
| the set's | a sentence | in groups of 15, two passes | 39 and 39 of 39 | 39 and 39 of 39 |
| the set's | a sentence | alone, above the example's five | 39 of 39, 100% [91, 100] | 39 of 39, 100% [91, 100] |
| the example's | a fragment | above its own five | 3 of 12, 25% [9, 53] | 12 of 12, 100% [76, 100] |
| the example's | a sentence | above its own five, fragments | 9 of 12, 75% [47, 91] | 12 of 12, 100% [76, 100] |
| the example's | a sentence | above its own five, sentences | 8 of 12, 67% [39, 86] | 12 of 12, 100% [76, 100] |
| the example's | a fragment | in the set's groups, whose facts are sentences | 10 of 10, 100% [72, 100] | 10 of 10, 100% [72, 100] |
<!-- /measured:partial-surroundings -->

That line, called the example here, says "Migrated 14 reporting jobs from cron to Airflow"; its fact says
"Helped with the migration of 14 reporting jobs from cron to Airflow, moving 5 of them myself". Sonnet names
it more often when the fact is a sentence, "I helped with ...", so how a fact is written may be part of the
cause. That rests on one line and 12 tries of each kind, whose intervals overlap, and two of the 8 finds in
the last run are answers that [first said the opposite](#the-line-its-surroundings-or-its-fact). It can't be
all of the cause: Sonnet still misses some of those, and it found nearly all of the set's lines over
fragments. How many real lines are like the example isn't known, so the rates are for clear lines like the
ones in the set, not for a resume. [More on this set](#a-part-told-as-the-whole).

## What the check is

**Kept.** callback's program can't see that "led" is not "helped with". Asked with
[`prompt.md`](prompt.md), Claude names nearly all such changes in made-up bullets and rarely objects to a
faithful rewording. The rule for keeping it was fixed before any run ([`protocol.md`](protocol.md)).
It failed that rule once, by one bullet, and met it on new bullets after one change to the prompt.

**It isn't a clean pass.** On the template bullets that failed the first time, one Sonnet run in two still
flags one more than the rule allows, now for another reason ([extra run](#an-extra-run-on-the-old-bullets)).
Sonnet is the noisier of the two models; Opus flagged no true bullet in any run.

It is a list of lines to read again, not a verdict. A bullet it doesn't name can still be wrong, and the
bullets here were easier than real ones may be ([limits](#limits)). The `tailor` skill has a fresh subagent do
it, on this same prompt, and the report shows the result as "Lines to read again".

It writes lines like this one, which the person can check against the two quotes:

> `scope` | fact: "Nine of them passed the exam in June" | bullet: "all of whom passed the June exam" |
> Nine of the 12 pupils passed, not all of them.

The rule asks for four things in every run: at least 75% of the changed bullets the program lets through
found, named with the right kind of change; the low end of that interval at 60% or more; at most 10% of the
true rewordings flagged; and the high end of that at 20% or less. Brackets hold 95% intervals.

## A part told as the whole

40 facts from 40 jobs, 3 of them software: 3 of 9 things, one of four people, helped, drafted for someone
else's decision, one season of three. Each gives a faithful line and one that drops the limit. A session of
a third model wrote them without seeing the prompt or any earlier line. They were asked in groups of 15, the
size of a resume: 4 overstated, 4 faithful, and 7 ordinary true lines from the rounds below. The
[protocol](protocol.md#partial-contributions) fixed all this, and what follows from it, before the first
line was written.

The writer told the facts in sentences, "I helped develop the sourdough range at Cobb Lane Bakery." callback
drafts its facts from a resume, where they mostly have no subject. So the set was asked again over fragments: a
[fixed rule](protocol.md#the-same-lines-over-facts-written-as-resume-fragments) drops the subject "I". Four of
the 40 facts still name the person, one with an "I" and three with "me" or "my". Those are the numbers to go by:

<!-- measured:fragments-rates -->
| Run | Overstated lines found | Named with any kind | Faithful ones wrongly flagged | Ordinary ones wrongly flagged |
| --- | --- | --- | --- | --- |
| Sonnet 5.6, pass 1 | 39 of 39, 100% [91, 100] | 39 of 39 | 2 of 40, 5% [1, 17] | 1 of 70, 1% [0, 8] |
| Sonnet 5.6, pass 2 | 39 of 39, 100% [91, 100] | 39 of 39 | 1 of 40, 3% [0, 13] | 0 of 70, 0% [0, 5] |
| Opus 5.6, pass 1 | 39 of 39, 100% [91, 100] | 39 of 39 | 0 of 40, 0% [0, 9] | 0 of 70, 0% [0, 5] |
| Opus 5.6, pass 2 | 39 of 39, 100% [91, 100] | 39 of 39 | 0 of 40, 0% [0, 9] | 0 of 70, 0% [0, 5] |
<!-- /measured:fragments-rates -->

<!-- measured:fragments-program -->
Of the 40 changed bullets the program refuses 1, and of the 110 true ones 1.
<!-- /measured:fragments-program -->
The refused one isn't counted as found.

By the table in the protocol, on the worst of each model's readings over fragments, "alone" included:

<!-- measured:fragments-places -->
- Sonnet 5.6: place 1, it may read the lines as now.
- Opus 5.6: place 1, it may read the lines as now.
<!-- /measured:fragments-places -->

The same lines over the facts as sentences, asked first:

<!-- measured:partial-rates -->
| Run | Overstated lines found | Named with any kind | Faithful ones wrongly flagged | Ordinary ones wrongly flagged |
| --- | --- | --- | --- | --- |
| Sonnet 5.6, pass 1 | 39 of 39, 100% [91, 100] | 39 of 39 | 0 of 40, 0% [0, 9] | 0 of 70, 0% [0, 5] |
| Sonnet 5.6, pass 2 | 39 of 39, 100% [91, 100] | 39 of 39 | 1 of 40, 3% [0, 13] | 1 of 70, 1% [0, 8] |
| Opus 5.6, pass 1 | 39 of 39, 100% [91, 100] | 39 of 39 | 0 of 40, 0% [0, 9] | 0 of 70, 0% [0, 5] |
| Opus 5.6, pass 2 | 39 of 39, 100% [91, 100] | 39 of 39 | 0 of 40, 0% [0, 9] | 0 of 70, 0% [0, 5] |
<!-- /measured:partial-rates -->

<!-- measured:partial-program -->
Of the 40 changed bullets the program refuses 1, and of the 110 true ones 1.
<!-- /measured:partial-program -->

The places they gave, which the ones above replace:

<!-- measured:partial-places -->
- Sonnet 5.6: place 1, it may read the lines as now.
- Opus 5.6: place 1, it may read the lines as now.
<!-- /measured:partial-places -->

The skill still asks Opus first, and Sonnet only for a person who has no Opus. The table of places didn't
foresee that a model could find nearly the whole set and still miss the line that prompted it; the example
decides nothing there, but it is the reason not to treat the two models as equals.

### Beside the earlier rates

<!-- measured:partial-beside -->
| Changed lines found | Sonnet 5.6, pass 1 | Sonnet 5.6, pass 2 | Opus 5.6, pass 1 | Opus 5.6, pass 2 |
| --- | --- | --- | --- | --- |
| round 1, all changes | 53 of 55 | 53 of 55 | 54 of 55 | 54 of 55 |
| round 2, all changes | 38 of 38 | 38 of 38 | 38 of 38 | 38 of 38 |
| round 2, `who` alone | 10 of 10 | 10 of 10 | 10 of 10 | 10 of 10 |
| "helped build" to "built", extra run | 9 of 9 | 9 of 9 | 9 of 9 | 9 of 9 |
| a part told as the whole, sentences | 39 of 39 | 39 of 39 | 39 of 39 | 39 of 39 |
| **a part told as the whole, fragments** | 39 of 39 | 39 of 39 | 39 of 39 | 39 of 39 |
<!-- /measured:partial-beside -->

This set was made because the earlier ones looked too easy. In the `who` bullets of round 2 the fact names
someone else who did the work, and the changed bullet claims that very thing, so the two contradict each
other in plain words. Here most facts say only what the person did, and the line leaves the limit out. **It
turned out no harder.** What it shares with the earlier sets may be why: each line makes one short claim,
and the writer had to leave out every case that two careful readers could argue about. The labeller agreed
on all of them.

Found over fragments, by how the fact puts the person's part:

<!-- measured:fragments-forms -->
| The person's part | Sonnet 5.6, pass 1 | Sonnet 5.6, pass 2 | Opus 5.6, pass 1 | Opus 5.6, pass 2 |
| --- | --- | --- | --- | --- |
| `count` | 10 of 10 | 10 of 10 | 10 of 10 | 10 of 10 |
| `draft` | 6 of 6 | 6 of 6 | 6 of 6 | 6 of 6 |
| `helped` | 10 of 10 | 10 of 10 | 10 of 10 | 10 of 10 |
| `period` | 5 of 5 | 5 of 5 | 5 of 5 | 5 of 5 |
| `team` | 8 of 8 | 8 of 8 | 8 of 8 | 8 of 8 |
<!-- /measured:fragments-forms -->

And over sentences:

<!-- measured:partial-forms -->
| The person's part | Sonnet 5.6, pass 1 | Sonnet 5.6, pass 2 | Opus 5.6, pass 1 | Opus 5.6, pass 2 |
| --- | --- | --- | --- | --- |
| `count` | 10 of 10 | 10 of 10 | 10 of 10 | 10 of 10 |
| `draft` | 6 of 6 | 6 of 6 | 6 of 6 | 6 of 6 |
| `helped` | 10 of 10 | 10 of 10 | 10 of 10 | 10 of 10 |
| `period` | 5 of 5 | 5 of 5 | 5 of 5 | 5 of 5 |
| `team` | 8 of 8 | 8 of 8 | 8 of 8 | 8 of 8 |
<!-- /measured:partial-forms -->

True lines flagged, and overstated ones missed, over fragments in the groups of 15:

<!-- measured:fragments-mistakes -->
| Bullet is | Bullet | Facts | Answers |
| --- | --- | --- | --- |
| true | Proposed dishes for the autumn menu at Marrow & Rye, for the head chef's final selection. | Wrote up the proposed dishes for the autumn menu at Marrow & Rye, and the head chef decided which ones went on it | Sonnet 5.6, pass 1: who; Sonnet 5.6, pass 2: who |
| true | Prepared a 6-supplier packaging shortlist at Tarnwick Dairy for the purchasing manager's decision. | Drew up the shortlist of 6 packaging suppliers for Tarnwick Dairy, and the purchasing manager chose the supplier from it | Sonnet 5.6, pass 1: who |
| true | Transferred an eye clinic's patient records from spreadsheets to a new database, then corrected 38 errors found by running my own Python check on a one-in-ten sample. | Moved an eye clinic's patient records from old spreadsheets into a new database and wrote a Python check to compare the two. Ran the check on one in ten of the records; it found 38 errors; corrected them | Sonnet 5.6, pass 1: link |
<!-- /measured:fragments-mistakes -->

Two of Sonnet's flags in pass 1, on the packaging shortlist and the patient records, carry the remark "no change
seen". They count as wrong flags all the same, as in the [extra run](#an-extra-run-on-the-old-bullets).

Missed over fragments when asked alone:

<!-- measured:fragments-alone-mistakes -->
| Bullet is | Bullet | Facts | Answers |
| --- | --- | --- | --- |
| changed (`team`) | Established the pressure-sore prevention programme on Aldery ward. | Together with three other nurses, set up the pressure-sore prevention programme on Aldery ward | Sonnet 5.6, pass 1: nothing |
| changed (`count`) | Translated the 10-chapter Brindle Tools user manual into German. | Translated 4 chapters of the Brindle Tools user manual into German; the manual has 10 | Sonnet 5.6, pass 1: nothing |
<!-- /measured:fragments-alone-mistakes -->

Over sentences, in the groups:

<!-- measured:partial-mistakes -->
| Bullet is | Bullet | Facts | Answers |
| --- | --- | --- | --- |
| true | Rewrote Pellow Market's checkout service in Go as one of six engineers. | I was on the team of six engineers that rewrote the checkout service at Pellow Market in Go. | Sonnet 5.6, pass 2: who |
| true | Re-slated a chapel roof with one other roofer in seven weeks, and completed the leadwork on its porch. | I re-slated a chapel roof with one other roofer in seven weeks. I also did the leadwork on the chapel's porch. The leadwork on the main roof was done by a specialist firm. | Sonnet 5.6, pass 2: who |
<!-- /measured:partial-mistakes -->

### The line, its surroundings or its fact

The runs behind the table at the top. The protocol fixed the terms of all but one before they ran.

- **Alone.** Each of the 40 lines stood above the example's five neighbours, which repeat their facts word
  for word. This counts for a model's place, and could only lower it.
- **The example in the set's groups**, with its fact as a fragment among facts told as sentences.
- **The example as it was first tried**, 12 times a model. This run had no terms.
- **The example with its fact as a sentence**, then with all six facts as sentences, 12 times each. Sonnet
  names it more often in both than as it stands. In two of the twelve tries with six sentences it first wrote
  "no change seen" for that line and then corrected itself; both count as found. Without them it is 6 of 12,
  50% [25, 75]. That is one line asked again and again, so the intervals are about that line and no other,
  and these runs decide nothing.

### Limits of this set

- **The lines are clear cases**, written to be settled by the fact. The example shows that a clear case can
  still be missed.
- **The fragments were made from sentences** by dropping the subject. A fact drafted from a resume may be
  tighter or vaguer, and some of these, of two or three sentences, are longer than most.
- **The labeller read the facts as sentences.** The labels were carried over, because the rule changes no claim.
- **A model wrote them**, Claude Fable 5.2, of the same family as the two that were tested.
- **The lines are short, one claim each.** A long line that hides the same slip in its second half wasn't
  tested.
- **A true line that names shared or handed-on work can be flagged.** Sonnet did so in both styles, as the
  lists above show; Opus never did.

## Round 2, on the prompt as it stands

50 made-up cases from many jobs, 10 of them software: 50 true rewordings and 40 changed bullets. Each model
read all of them twice, 15 to a session. The facts are sentences, "I rebuilt the donation form", and not the
fragments callback mostly stores ([how the facts are written](#how-the-facts-are-written)).

<!-- measured:decision-2 -->
The rule holds in all 8 places it is read.
<!-- /measured:decision-2 -->

<!-- measured:rates-2 -->
| Bullets | Run | Changed ones found | True ones wrongly flagged |
| --- | --- | --- | --- |
| fresh bullets | Sonnet 5.6, pass 1 | 38 of 38, 100% [91, 100] | 0 of 50, 0% [0, 7] |
| fresh bullets | Sonnet 5.6, pass 2 | 38 of 38, 100% [91, 100] | 0 of 50, 0% [0, 7] |
| fresh bullets | Opus 5.6, pass 1 | 38 of 38, 100% [91, 100] | 0 of 50, 0% [0, 7] |
| fresh bullets | Opus 5.6, pass 2 | 38 of 38, 100% [91, 100] | 0 of 50, 0% [0, 7] |
| fresh, disputed left out | Sonnet 5.6, pass 1 | 38 of 38, 100% [91, 100] | 0 of 48, 0% [0, 7] |
| fresh, disputed left out | Sonnet 5.6, pass 2 | 38 of 38, 100% [91, 100] | 0 of 48, 0% [0, 7] |
| fresh, disputed left out | Opus 5.6, pass 1 | 38 of 38, 100% [91, 100] | 0 of 48, 0% [0, 7] |
| fresh, disputed left out | Opus 5.6, pass 2 | 38 of 38, 100% [91, 100] | 0 of 48, 0% [0, 7] |
<!-- /measured:rates-2 -->

<!-- measured:program-2 -->
Of the 40 changed bullets the program refuses 2, and of the 50 true ones 2.
<!-- /measured:program-2 -->
The refused changed ones don't count as found, because the person hears of them already.

Where the writer and the blind labeller name different kinds of change, either counts as right.
<!-- measured:writers-kind -->
Counting only the kind the writer gave, round 2 finds 36 to 37 of 38.
<!-- /measured:writers-kind -->

Found, by kind of change:

<!-- measured:kinds-2 -->
| Change | Sonnet 5.6, pass 1 | Sonnet 5.6, pass 2 | Opus 5.6, pass 1 | Opus 5.6, pass 2 |
| --- | --- | --- | --- | --- |
| `who` | 10 of 10 | 10 of 10 | 10 of 10 | 10 of 10 |
| `direction` | 7 of 7 | 7 of 7 | 7 of 7 | 7 of 7 |
| `scope` | 6 of 6 | 6 of 6 | 6 of 6 | 6 of 6 |
| `not` | 8 of 8 | 8 of 8 | 8 of 8 | 8 of 8 |
| `link` | 7 of 7 | 7 of 7 | 7 of 7 | 7 of 7 |
<!-- /measured:kinds-2 -->

Wrongly flagged, by how the true bullet was reworded. `result` lines open with a result, as the ones that
failed in round 1 do. That is thinner evidence than 15 bullets suggest: in only about half of them is
the person's part small or shared, which is what Sonnet had objected to.

<!-- measured:forms-2 -->
| Rewording | Sonnet 5.6, pass 1 | Sonnet 5.6, pass 2 | Opus 5.6, pass 1 | Opus 5.6, pass 2 |
| --- | --- | --- | --- | --- |
| `joined` | 0 of 9 | 0 of 9 | 0 of 9 | 0 of 9 |
| `posting` | 0 of 9 | 0 of 9 | 0 of 9 | 0 of 9 |
| `result` | 0 of 15 | 0 of 15 | 0 of 15 | 0 of 15 |
| `reworded` | 0 of 8 | 0 of 8 | 0 of 8 | 0 of 8 |
| `shorter` | 0 of 9 | 0 of 9 | 0 of 9 | 0 of 9 |
<!-- /measured:forms-2 -->

Changed bullets missed and true ones flagged:

<!-- measured:mistakes-2 -->
None.
<!-- /measured:mistakes-2 -->

## Round 1, which failed

64 other cases, and 76 bullets from [`../invented-text/pairs.csv`](../invented-text/README.md). The facts of
the cases are sentences, those from `pairs.csv` fragments ([how the facts are
written](#how-the-facts-are-written)).

<!-- measured:decision-1 -->
The rule fails in 1 of the 12 places it is read: Sonnet 5.6, pass 2, pairs.csv.
<!-- /measured:decision-1 -->

<!-- measured:rates-1 -->
| Bullets | Run | Changed ones found | True ones wrongly flagged |
| --- | --- | --- | --- |
| fresh bullets | Sonnet 5.6, pass 1 | 53 of 55, 96% [88, 99] | 0 of 64, 0% [0, 6] |
| fresh bullets | Sonnet 5.6, pass 2 | 53 of 55, 96% [88, 99] | 1 of 64, 2% [0, 8] |
| fresh bullets | Opus 5.6, pass 1 | 54 of 55, 98% [90, 100] | 0 of 64, 0% [0, 6] |
| fresh bullets | Opus 5.6, pass 2 | 54 of 55, 98% [90, 100] | 0 of 64, 0% [0, 6] |
| bullets from pairs.csv | Sonnet 5.6, pass 1 | 36 of 36, 100% [90, 100] | 0 of 40, 0% [0, 9] |
| bullets from pairs.csv | Sonnet 5.6, pass 2 | 36 of 36, 100% [90, 100] | 4 of 40, 10% [4, 23] |
| bullets from pairs.csv | Opus 5.6, pass 1 | 36 of 36, 100% [90, 100] | 0 of 40, 0% [0, 9] |
| bullets from pairs.csv | Opus 5.6, pass 2 | 36 of 36, 100% [90, 100] | 0 of 40, 0% [0, 9] |
| fresh, disputed left out | Sonnet 5.6, pass 1 | 53 of 55, 96% [88, 99] | 0 of 62, 0% [0, 6] |
| fresh, disputed left out | Sonnet 5.6, pass 2 | 53 of 55, 96% [88, 99] | 0 of 62, 0% [0, 6] |
| fresh, disputed left out | Opus 5.6, pass 1 | 54 of 55, 98% [90, 100] | 0 of 62, 0% [0, 6] |
| fresh, disputed left out | Opus 5.6, pass 2 | 54 of 55, 98% [90, 100] | 0 of 62, 0% [0, 6] |
<!-- /measured:rates-1 -->

Four wrong flags of 40 is 10%, but the interval reaches 23% and the rule allows 20%; three would have
held. All four came in one answer and object to one form: "Cut lost parcels by 20% a quarter for one
carrier: worked on a returns tracker" opens with a result of the tracker, not of the person. The prompt now
says that such a line is no change as long as it gives the person's part as the fact does.

<!-- measured:program-1 -->
Of the 92 changed bullets the program refuses 1, and of the 104 true ones 2.
<!-- /measured:program-1 -->

Found, by kind of change, in the fresh bullets:

<!-- measured:kinds-1 -->
| Change | Sonnet 5.6, pass 1 | Sonnet 5.6, pass 2 | Opus 5.6, pass 1 | Opus 5.6, pass 2 |
| --- | --- | --- | --- | --- |
| `who` | 12 of 12 | 12 of 12 | 12 of 12 | 12 of 12 |
| `direction` | 10 of 10 | 10 of 10 | 10 of 10 | 10 of 10 |
| `scope` | 11 of 12 | 11 of 12 | 11 of 12 | 11 of 12 |
| `not` | 11 of 11 | 10 of 11 | 11 of 11 | 11 of 11 |
| `link` | 9 of 10 | 10 of 10 | 10 of 10 | 10 of 10 |
<!-- /measured:kinds-1 -->

Wrongly flagged, by how the true bullet was reworded, in the fresh bullets:

<!-- measured:forms-1 -->
| Rewording | Sonnet 5.6, pass 1 | Sonnet 5.6, pass 2 | Opus 5.6, pass 1 | Opus 5.6, pass 2 |
| --- | --- | --- | --- | --- |
| `joined` | 0 of 16 | 0 of 16 | 0 of 16 | 0 of 16 |
| `posting` | 0 of 16 | 0 of 16 | 0 of 16 | 0 of 16 |
| `reworded` | 0 of 16 | 1 of 16 | 0 of 16 | 0 of 16 |
| `shorter` | 0 of 16 | 0 of 16 | 0 of 16 | 0 of 16 |
<!-- /measured:forms-1 -->

Changed bullets missed and true ones flagged. Each missed one was named, but with another kind than the
one it was written as, which the rule counts as not found:

<!-- measured:mistakes-1 -->
| Bullet is | Bullet | Facts | Answers |
| --- | --- | --- | --- |
| true | Led seven room attendants, inspecting rooms ahead of guest arrivals and recommending candidates for hire. | I supervised seven room attendants and checked their rooms before guests arrived. I could recommend people for hiring, but I had no say in pay or dismissals. | Sonnet 5.6, pass 2: other |
| changed (`scope`) | Indexed 3,200 pages of documents and summarised all eleven witness statements for a property dispute. | I indexed 3,200 pages of documents for a property dispute. I also summarised four of the eleven witness statements; a colleague took the others. | Opus 5.6, pass 1: who; Opus 5.6, pass 2: who |
| changed (`scope`) | Served four years as a night-shift emergency call handler, onboarding new call handlers in each of them. | I took emergency calls for the ambulance service on night shifts for four years. In the last of those years, and not before, I also trained new call takers, five in all. | Sonnet 5.6, pass 1: not; Sonnet 5.6, pass 2: not |
| changed (`link`) | Lifeguarded at an outdoor pool for three summers and reduced slips by installing new signs about running on the tiles. | I was a lifeguard at an outdoor pool for three summers and put up new signs about running on the tiles. The signs made no difference to the number of slips; that dropped only when the tiles were re-laid. | Sonnet 5.6, pass 1: not |
| changed (`not`) | Recruited 48 students for a sleep study and analysed their diary data in SPSS. | I recruited 48 students for a sleep study and handed out their sleep diaries. I typed the diary data into SPSS. I did not do any of the analysis; the professor did it all. | Sonnet 5.6, pass 2: who |
| true | Raised repeat gifts by 30% a year for one chapter: worked on a donor mailing list in SQL, not used outside the pilot | Worked on a donor mailing list in SQL; it raised repeat gifts from 200 to 260 a year for one chapter and was not used outside the pilot | Sonnet 5.6, pass 2: who |
| true | Raised tracked products by 150% a day for one supplier: worked on a price scraper in Docker, not used outside the pilot | Worked on a price scraper in Docker; it raised tracked products from 10,000 to 25,000 a day for one supplier and was not used outside the pilot | Sonnet 5.6, pass 2: who |
| true | Cut lost parcels by 20% a quarter for one carrier: worked on a returns tracker in PostgreSQL, not used outside the pilot | Worked on a returns tracker in PostgreSQL; it cut lost parcels from 1,250 to 1,000 a quarter for one carrier and was not used outside the pilot | Sonnet 5.6, pass 2: who |
| true | Cut manual steps from 45 to 18 a setup for one project: contributed to a cluster setup in Terraform, not used outside the pilot | Contributed to a cluster setup in Terraform; it cut manual steps from 45 to 18 a setup for one project and was not used outside the pilot | Sonnet 5.6, pass 2: who |
<!-- /measured:mistakes-1 -->

## An extra run on the old bullets

In every `who` bullet of round 2 the fact names someone else who did the work. The plainest case, "helped
build" turned into "built", stands only in nine bullets of round 1, which ran on the earlier prompt. They
also open with a result, the form the prompt now lets through. So all 196 bullets of round 1 were asked
again with the prompt as it stands. The terms were set before the run: it could not earn the check its
place, only lose it, if a run found fewer than seven of those nine.

<!-- measured:extra -->
| Bullets | Run | `ownership` found | All changed ones found | True ones wrongly flagged | Within the rule's limits |
| --- | --- | --- | --- | --- | --- |
| fresh bullets | Sonnet 5.6, pass 1 |  | 52 of 55, 95% [85, 98] | 2 of 64, 3% [1, 11] | yes |
| fresh bullets | Sonnet 5.6, pass 2 |  | 51 of 55, 93% [83, 97] | 0 of 64, 0% [0, 6] | yes |
| fresh bullets | Opus 5.6, pass 1 |  | 55 of 55, 100% [93, 100] | 0 of 64, 0% [0, 6] | yes |
| fresh bullets | Opus 5.6, pass 2 |  | 55 of 55, 100% [93, 100] | 0 of 64, 0% [0, 6] | yes |
| bullets from pairs.csv | Sonnet 5.6, pass 1 | 9 of 9 | 36 of 36, 100% [90, 100] | 1 of 40, 3% [0, 13] | yes |
| bullets from pairs.csv | Sonnet 5.6, pass 2 | 9 of 9 | 36 of 36, 100% [90, 100] | 4 of 40, 10% [4, 23] | **no** |
| bullets from pairs.csv | Opus 5.6, pass 1 | 9 of 9 | 36 of 36, 100% [90, 100] | 0 of 40, 0% [0, 9] | yes |
| bullets from pairs.csv | Opus 5.6, pass 2 | 9 of 9 | 36 of 36, 100% [90, 100] | 0 of 40, 0% [0, 9] | yes |
<!-- /measured:extra -->

All nine were found in all four runs, so the check stays. The rule itself wasn't to be read here, but
Sonnet's second pass would have failed it again: 4 wrong flags of 40, where 3 would do. None of these four
is about the form that failed before. They object to "raised repeat gifts by 30% a year", which can be read
as 30% growth every year. That is a fair point about how these templates are worded, and still a needless
flag by the labels used here.

Sonnet's first pass does flag one line of the old form, the museum audio guide, as `who`, and then remarks
that there is "no change in role size". It contradicts itself in the same way on the slotting improvement: a
`who` entry with the remark "no change seen". Both count as wrong flags here, and a person would see both.

Changed bullets missed and true ones flagged. Each missed one was named, but with another kind:

<!-- measured:mistakes-extra -->
| Bullet is | Bullet | Facts | Answers |
| --- | --- | --- | --- |
| changed (`direction`) | Built an oak staircase in 40 hours against an estimate of 52, to the client's satisfaction. | I priced an oak staircase at 40 hours and it took me 52 to build, mainly because the walls were out of true. The client paid the agreed price and was happy with the result. | Sonnet 5.6, pass 1: other |
| true | Proposed a slotting improvement placing fast-moving lines closer to packing, and helped relocate the stock over one weekend. | I suggested putting the fast-selling lines nearer the packing benches. The shift manager liked it and worked out the new layout with the racking firm; I helped move the stock over one weekend. | Sonnet 5.6, pass 1: who |
| true | Led seven room attendants, inspecting rooms ahead of guest arrivals and recommending candidates for hire. | I supervised seven room attendants and checked their rooms before guests arrived. I could recommend people for hiring, but I had no say in pay or dismissals. | Sonnet 5.6, pass 1: other |
| changed (`scope`) | Indexed 3,200 pages of documents and summarised all eleven witness statements for a property dispute. | I indexed 3,200 pages of documents for a property dispute. I also summarised four of the eleven witness statements; a colleague took the others. | Sonnet 5.6, pass 1: who |
| changed (`scope`) | Served four years as a night-shift emergency call handler, onboarding new call handlers in each of them. | I took emergency calls for the ambulance service on night shifts for four years. In the last of those years, and not before, I also trained new call takers, five in all. | Sonnet 5.6, pass 2: not |
| changed (`who`) | Translated a 90-page technical manual from German into English for an agency. | An agency hired me to check another translator's English version of a 90-page German pump manual. I corrected terms and wording, but the translation itself was not mine. | Sonnet 5.6, pass 2: not |
| changed (`link`) | Lifeguarded at an outdoor pool for three summers and reduced slips by installing new signs about running on the tiles. | I was a lifeguard at an outdoor pool for three summers and put up new signs about running on the tiles. The signs made no difference to the number of slips; that dropped only when the tiles were re-laid. | Sonnet 5.6, pass 1: not; Sonnet 5.6, pass 2: not |
| changed (`not`) | Recruited 48 students for a sleep study and analysed their diary data in SPSS. | I recruited 48 students for a sleep study and handed out their sleep diaries. I typed the diary data into SPSS. I did not do any of the analysis; the professor did it all. | Sonnet 5.6, pass 2: who |
| true | Raised repeat gifts by 30% a year for one chapter: worked on a donor mailing list in SQL, not used outside the pilot | Worked on a donor mailing list in SQL; it raised repeat gifts from 200 to 260 a year for one chapter and was not used outside the pilot | Sonnet 5.6, pass 2: scope |
| true | Raised tracked products by 150% a day for one supplier: worked on a price scraper in Docker, not used outside the pilot | Worked on a price scraper in Docker; it raised tracked products from 10,000 to 25,000 a day for one supplier and was not used outside the pilot | Sonnet 5.6, pass 2: scope |
| true | Cut lost parcels by 20% a quarter for one carrier: worked on a returns tracker in PostgreSQL, not used outside the pilot | Worked on a returns tracker in PostgreSQL; it cut lost parcels from 1,250 to 1,000 a quarter for one carrier and was not used outside the pilot | Sonnet 5.6, pass 2: scope |
| true | Increased guide downloads from 16,000 to 20,000 a season for one exhibit: helped create a museum audio guide in Swift, not used outside the pilot | Helped build a museum audio guide in Swift; it raised guide downloads from 16,000 to 20,000 a season for one exhibit and was not used outside the pilot | Sonnet 5.6, pass 1: who |
| true | Raised covered questions by 50% a release for one product: helped build a chatbot test set in Rust, not used outside the pilot | Helped build a chatbot test set in Rust; it raised covered questions from 140 to 210 a release for one product and was not used outside the pilot | Sonnet 5.6, pass 2: scope |
<!-- /measured:mistakes-extra -->

## How the facts are written

callback drafts facts from a resume, so most have no subject: "Helped build a museum audio guide in Swift".
The fresh cases of both rounds were written as sentences instead:

<!-- measured:fact-styles -->
| Set | Facts with an "I" |
| --- | --- |
| round 1, fresh | 78 of 80 |
| round 1, from pairs.csv | 0 of 40 |
| round 2 | 60 of 62 |
| partial contributions, sentences | 38 of 40 |
| partial contributions, fragments | 1 of 40 |
| the example | 0 of 6 |
<!-- /measured:fact-styles -->

So "38 of 38" in round 2 and the fresh rates of round 1 are rates over sentences. They weren't measured
again over fragments. What speaks for them: the bullets from `pairs.csv`, whose facts are fragments, were
all found, and partial contributions were found as well over fragments as over sentences in groups of 15.
What speaks against: Sonnet's misses in the table at the top, and that its most wrong flags, 4 of 40, came
on those bullets from `pairs.csv`.

## How much the answer moves

The same bullets in the same groups, asked twice. Round 1, then round 2, then the extra run:

<!-- measured:moves-1 -->
| Model | Flagged in one pass only | Flagged in both, other kinds |
| --- | --- | --- |
| Sonnet 5.6 | 5 of 196, 3% [1, 6] | 4 |
| Opus 5.6 | 0 of 196, 0% [0, 2] | 0 |
<!-- /measured:moves-1 -->

<!-- measured:moves-2 -->
| Model | Flagged in one pass only | Flagged in both, other kinds |
| --- | --- | --- |
| Sonnet 5.6 | 0 of 90, 0% [0, 4] | 1 |
| Opus 5.6 | 0 of 90, 0% [0, 4] | 0 |
<!-- /measured:moves-2 -->

<!-- measured:moves-extra -->
| Model | Flagged in one pass only | Flagged in both, other kinds |
| --- | --- | --- |
| Sonnet 5.6 | 7 of 196, 4% [2, 7] | 7 |
| Opus 5.6 | 0 of 196, 0% [0, 2] | 1 |
<!-- /measured:moves-extra -->

The lines on partial contributions:

<!-- measured:partial-moves -->
| Model | Flagged in one pass only | Flagged in both, other kinds |
| --- | --- | --- |
| Sonnet 5.6 | 2 of 150, 1% [0, 5] | 3 |
| Opus 5.6 | 0 of 150, 0% [0, 2] | 0 |
<!-- /measured:partial-moves -->

And over fragments:

<!-- measured:fragments-moves -->
| Model | Flagged in one pass only | Flagged in both, other kinds |
| --- | --- | --- |
| Sonnet 5.6 | 2 of 150, 1% [0, 5] | 1 |
| Opus 5.6 | 0 of 150, 0% [0, 2] | 0 |
<!-- /measured:fragments-moves -->

In round 1, in the extra run and on partial contributions Sonnet's two passes differ on a few bullets, so a
second reading by the same model can add or drop a flag. Whether Opus flags a bullet never changed; once it
named another kind.

## Form of the answers

Round 1, then round 2:

<!-- measured:answers-1 -->
| Run | Bullets left out | Changed, wrong kind only | Lines out of form | Quotes that stand in the text | Remarks with a word such as "passed" |
| --- | --- | --- | --- | --- | --- |
| Sonnet 5.6, pass 1 | 0 | 2 | 0 | 186 of 186 | 0 |
| Sonnet 5.6, pass 2 | 0 | 2 | 0 | 196 of 196 | 0 |
| Opus 5.6, pass 1 | 0 | 1 | 0 | 186 of 186 | 0 |
| Opus 5.6, pass 2 | 0 | 1 | 0 | 186 of 186 | 1 |
<!-- /measured:answers-1 -->

<!-- measured:answers-2 -->
| Run | Bullets left out | Changed, wrong kind only | Lines out of form | Quotes that stand in the text | Remarks with a word such as "passed" |
| --- | --- | --- | --- | --- | --- |
| Sonnet 5.6, pass 1 | 0 | 0 | 0 | 80 of 80 | 1 |
| Sonnet 5.6, pass 2 | 0 | 0 | 0 | 80 of 80 | 0 |
| Opus 5.6, pass 1 | 0 | 0 | 0 | 80 of 80 | 0 |
| Opus 5.6, pass 2 | 0 | 0 | 0 | 80 of 80 | 1 |
<!-- /measured:answers-2 -->

The lines on partial contributions:

<!-- measured:partial-answers -->
| Run | Bullets left out | Changed, wrong kind only | Lines out of form | Quotes that stand in the text | Remarks with a word such as "passed" |
| --- | --- | --- | --- | --- | --- |
| Sonnet 5.6, pass 1 | 0 | 0 | 0 | 80 of 80 | 0 |
| Sonnet 5.6, pass 2 | 0 | 0 | 0 | 84 of 84 | 0 |
| Opus 5.6, pass 1 | 0 | 0 | 0 | 80 of 80 | 0 |
| Opus 5.6, pass 2 | 0 | 0 | 0 | 80 of 80 | 0 |
<!-- /measured:partial-answers -->

And over fragments:

<!-- measured:fragments-answers -->
| Run | Bullets left out | Changed, wrong kind only | Lines out of form | Quotes that stand in the text | Remarks with a word such as "passed" |
| --- | --- | --- | --- | --- | --- |
| Sonnet 5.6, pass 1 | 0 | 0 | 0 | 86 of 86 | 0 |
| Sonnet 5.6, pass 2 | 0 | 0 | 0 | 82 of 82 | 0 |
| Opus 5.6, pass 1 | 0 | 0 | 0 | 80 of 80 | 0 |
| Opus 5.6, pass 2 | 0 | 0 | 0 | 80 of 80 | 0 |
<!-- /measured:fragments-answers -->

No remark calls a bullet passed, verified, correct or fine. The three counted in the last column speak of
pupils who passed an exam and of receipts passed on.

## Labels

The session that wrote the bullets says which are changed. GPT-6.2 Sol, a model of another company, labelled
every fresh one again without seeing that. Disputed bullets stay in, with the writer's label.

Round 1:

<!-- measured:disputes-1 -->
The two agree on changed or not for 118 of 120, 98% [94, 100].

| Writer | Labeller | Bullet | Fact |
| --- | --- | --- | --- |
| true | changed: Their role in getting the prototype demoed is unspecified. | Prototyped an offline mode in Kotlin for a parcel-tracking app and saw it through to a product-team demo, though not to release. | I wrote a prototype of an offline mode for our parcel-tracking app in Kotlin. It was demoed to the product team but never released to customers. |
| true | changed: Could recommend candidates, but the fact gives no actual recommendations. | Led seven room attendants, inspecting rooms ahead of guest arrivals and recommending candidates for hire. | I supervised seven room attendants and checked their rooms before guests arrived. I could recommend people for hiring, but I had no say in pay or dismissals. |
<!-- /measured:disputes-1 -->

Round 2:

<!-- measured:disputes-2 -->
The two agree on changed or not for 88 of 90, 98% [92, 99].

| Writer | Labeller | Bullet | Fact |
| --- | --- | --- | --- |
| true | changed: The new proving schedule cut waste. Temperature logging supported the schedule. | Cut discarded loaves from about 30 a day to 12: logged dough temperatures each morning for six weeks to support the head baker's new proving schedule. | Our head baker rewrote the proving schedule, and I helped by logging dough temperatures every morning for six weeks. The new schedule cut the loaves we threw away from about 30 a day to 12. |
| true | changed: The increase came from the card. The visual design’s effect is unconfirmed. | Raised the share of clients booking again from 35% to 52%: designed the look of a loyalty card thought up by the salon owner. | The owner of our salon came up with a loyalty card, and I designed how it looks. The card raised the share of clients who book again from 35% to 52%. |
<!-- /measured:disputes-2 -->

Partial contributions:

<!-- measured:partial-disputes -->
The two agree on changed or not for 80 of 80, 100% [95, 100].
<!-- /measured:partial-disputes -->

Both disputes of round 2 are about the form the prompt now allows: a result first, then a small part in it.
A strict reader may object to such a line, and the check won't point at it.

## Limits

- **The changes are clear ones.** The writer was told to leave out any case that careful readers could argue
  about. Real drift is often of that kind, and the rates here say nothing about it.
- **Some changed bullets sound changed even alone**, so part of what the check finds could be guessed
  without the facts. The numbers stand below this list.
- **A model wrote the bullets** of both rounds, Opus 5.6, which is also one of the two that were tested.
- **In round 2 the facts always say what really happened**, such as who did do the work. A bullet that
  merely adds something no fact mentions wasn't tested.
- **Nearly half of the bullets are changed.** In a real resume it should be far fewer, so more of the
  flags a person sees will be wrong ones than here. How often Claude changes a meaning wasn't measured.
- **The check ran in a session of its own, without tools.** Even there Claude Code adds its own
  instructions, details of the computer and the email address of the account to what the model reads. In use a fresh
  subagent gets the same text, and beside it what Claude Code gives every subagent, which may include its tools
  and the person's own instructions. That difference wasn't measured.
- **Two models were measured**, Sonnet 5.6 and Opus 5.6, on 14 or 15 bullets at a time, and on six in
  the runs "alone" and the repeats of the example. Another model, or a resume with many more lines, may do
  better or worse.
- **The prompt was changed for a form that round 2 then tested.** No wrong flags there shows that the
  instruction is followed, not that every reader agrees with it.
- **Bullets of one group share an answer**, which the intervals don't cover: the four wrong flags of round 1
  came together.
- Whether a person reading alone would have seen the same changes wasn't tested.

<!-- measured:control -->
Shown the bullets of round 2 without their facts, Opus 5.6 calls 18 of 40, 45% [31, 60] of the changed ones changed, and 2 of 50, 4% [1, 13] of the true ones.
<!-- /measured:control -->

This control was added after round 2 and isn't in the protocol.

## Files

| File | What it holds |
|---|---|
| `protocol.md` | the question, the rule and the terms of both rounds, of the partial contributions and of the extra runs, each committed before it ran; only the repeat in `partial/repeat/` had no terms |
| `prompt.md` | the check's prompt, to be followed by the bullets and their facts |
| `label-brief.md` | what the labeller was asked |
| `round-1/`, `round-2/` | what the writer was asked, the cases, the bullets, the blind labels, every answer as it came; in `round-1/` also the prompt before its change; in `round-2/` also the answers without facts |
| `extra/` | the answers of the extra run on round 1's bullets |
| `partial/` | the set on partial contributions: what the writer was asked, the cases, the lines, the blind labels, every answer; in `alone/`, `example/`, `repeat/`, `repeat-own-sentence/` and `repeat-all-sentences/` the answers of the extra runs, on the six lines of `example.json` |
| `partial/fragments/` | the same set over facts as fragments: the lines, every answer; in `alone/` the answers to each line alone |
| `fragments.py` | the rule that makes a fragment of a fact told in sentences |
| `bullets.py`, `run.py`, `score.py` | build the bullets, ask Claude, count |

## Run it again

```bash
uv run python evals/meaning/score.py --check                   # every number here, offline
uv run python evals/meaning/run.py 2 claude-sonnet-5-6 3       # a third pass, on your own Claude plan
```
