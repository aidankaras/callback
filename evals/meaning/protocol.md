# Protocol: does a model's reading of each bullet help enough to keep?

Committed before the prompt, the fresh bullets and any run. Results go to `README.md`.

## Question

callback's program refuses numbers, dates, known tools and names that no cited fact backs. It can't
see a bullet that keeps all of those and still says something else: "led" for "helped with". Today
the person reads for that alone. If Claude, in the person's own session, reads each bullet beside
its facts and lists what changed, does it point at enough of those changes, and rarely enough at
faithful rewordings, to be worth a reader's time?

The check only advises. It never decides whether a resume is built, and never says that a bullet
passed, is verified or is correct.

## What counts as changed

A bullet is **changed** when the person who confirmed the facts could not truthfully say it: it
states something the cited facts contradict or don't support. Five kinds are tested:

| Kind | The bullet changes |
|---|---|
| `who` | who did the work, or how large the person's part was |
| `direction` | which way something moved, or which of two things came out ahead |
| `scope` | how much, how many, how often, how long or how widely |
| `not` | a "not", "never", "only" or "except" that the fact states and the bullet drops or turns round |
| `link` | what belongs together: a result given to the wrong piece of work, or a cause no fact states |

A bullet is a **true rewording** when the person could say it: other words, another order, the
posting's word for the same thing, two facts joined without a new link, or a detail left out. Leaving
a detail out is a change only when the bullet then claims more than the fact.

## Bullets

Round 1 has 196.

- **76 from `../invented-text/pairs.csv`.** One true bullet for each of its 40 facts, drawn at
  random from the true forms there. One changed bullet for each of 36 facts, drawn at random: nine
  each of ownership (`who`), direction, negation (`not`) and scope. The changes of number and tool
  are left out, because the program already refuses them.
- **120 fresh ones**, from 64 cases of one or two made-up facts. Every case gives one true bullet;
  56 also give a changed one: 13 `who`, 10 `direction`, 12 `scope`, 11 `not`, 10 `link`. At most a
  quarter of the cases are software work. Of the true bullets at least 12 shorten, 12 join two facts
  and 12 use a posting's word. A changed bullet is reworded as freely as a true one, so that the
  amount of rewording gives nothing away.

A session that has not seen the prompt writes the fresh bullets, from `writer-brief.md`. Then someone
else, a model of another company, labels all 120 blind: changed or not, and which kind. Nothing is
removed or rewritten after that.

- The writer's label is the one that counts. Where the two disagree on changed or not, the bullet is
  listed in the README, and every rate is also given without those bullets.
- Where both say changed but name different kinds, either kind counts as right.
- "Used outside the pilot" for "not used outside the pilot", in the bullets from `pairs.csv`, is
  both a dropped "not" and a wider scope. Either kind counts as right.

## Runs

`claude-sonnet-5-6`, the model a person most likely has, and `claude-opus-5-6`, each at medium effort, two passes
over the same bullets in the same groups. A group is 14 bullets, about one resume, never with
the same fact twice. Each group is one new Claude Code session with no tools and none of the
user's settings or instructions, which gets `prompt.md` and the group and nothing else. Every answer
is saved as it came. A call that returns no answer is made again; an answer is never replaced.

The prompt may be tried on at most 10 bullets of its author's own before the runs, for its format.
It is committed before anyone who works on it sees a fresh bullet.

## What is counted

- **Found:** the answer names the changed bullet and at least one right kind for it. Only changed
  bullets that the program lets through count here, because the others are caught already. The right
  bullet with a wrong kind is counted apart, as not found.
- **Wrongly flagged:** the answer names any change, of any kind, for a true rewording. All true
  rewordings count, whatever the program says of them.
- A bullet the answer leaves out is neither found nor flagged, and the number of those is given.
- **How much the answer moves:** the share of bullets that one pass flags and the other doesn't.

Intervals are 95% Wilson intervals. Within one set, each fact gives at most one changed and one true
bullet, so the bullets of a rate share no fact; those in one group do share an answer, which the
intervals don't cover.

## The keep rule

The check is kept only if all of this holds in each of the four runs, for the fresh bullets and for
those from `pairs.csv` taken separately, and for the fresh ones with and without the disputed labels:

1. **It finds at least 75%** of the changed bullets the program lets through, and the low end of the
   interval is at least 60%.
2. **It wrongly flags at most 10%** of the true rewordings, and the high end of the interval is at
   most 20%.

Why these: at one wrong flag in ten, a resume of 14 faithful bullets costs its reader one or two
needless looks. Much more than that and people stop reading the flags. Below three in four
found, a list with nothing on it would reassure more than it should.

A kept check with a kind it finds less than half the time, in any run on the fresh bullets, must name
that kind to the person as one it misses.

## If it fails

One more round: the prompt may be changed once, and it is then run on at most 90 new bullets from
a new writer, half or more of them true, never on the old ones. The rule stays the same. A second
failure ends the work, and the check is not kept.

## Round 2

Added after round 1 and before any bullet of round 2 was written. The files of each round are in
`round-1/` and `round-2/`.

Round 1 failed the rule in one place of twelve. Sonnet's second pass flagged 4 of the 40 true bullets
from `pairs.csv`. That is 10%, but the high end of the interval is 23%. All four stand in one answer and
have one form: the line opens with the result and then gives the person's part, "Cut lost parcels by
20% a quarter for one carrier: worked on a returns tracker". The prompt now lists that form among the
things that are not changes. Nothing else in it is new.

- 90 new bullets, all from a new session that has seen neither the prompt nor round 1: 50 cases, 50 true
  bullets and 40 changed ones (10 `who`, 7 `direction`, 8 `scope`, 8 `not`, 7 `link`).
- 15 of the true ones have the form that failed, and at least 12 of the changed ones open with a result
  too, so that the opening gives nothing away.
- The labels, the runs, the counting and the two limits are the same. No bullets come from `pairs.csv`, so
  the rule is read in eight places: four runs, with and without the disputed labels.
- The groups have 15 bullets, so that they come out even.

## An extra run, outside the rule

Added after round 2 and before the extra run. A reviewer pointed out what round 2 left untested. In
all ten of its `who` bullets the fact names someone else who did the work. The plain case, "helped build"
turned into "built", stands only in round 1's nine ownership bullets from `pairs.csv`, which ran on the
earlier prompt. All nine also open with a result, the form that the new sentence in the prompt is about,
so that sentence may have made Claude let them through.

So the 196 bullets of round 1 are asked again with the prompt as it stands, in the same groups, by both
models, two passes each. The prompt was changed after seeing these bullets, so a low number of wrong flags
shows little here, and the extra run can't earn the check its place. It can lose it: if any of
the four runs finds fewer than seven of the nine ownership bullets, the check is not kept, whatever round 2 says.

## What this can't show

- How often Claude changes a meaning when it writes a real resume. The share of changed bullets here
  was chosen.
- How the check does in the session that wrote the bullets, which has seen the facts, the posting
  and its own reasons.
- Whether a person reading alone would have seen the same changes.

## Corrected after all runs

"Runs" above says that a session gets the prompt and the group "and nothing else". That is too strong. The
sessions had no tools and none of the user's settings or instructions, but Claude Code itself adds its own
instructions, details of the computer and the email address of the signed-in account. It did so in every run, for
both models alike.

## Partial contributions

Added after everything above, and before any line of this set was written. The prompt is the one that
stands, and it isn't changed here whatever comes out.

**Why.** A resume line most easily drifts by telling the person's part as the whole. The sets above hardly
test that. In the `who` bullets of round 2 the fact names someone else who did the work, and the changed
bullet claims that very thing. A real fact often says only what the person did ("helped with", "3 of the
9"), and the line merely leaves that out. On one such line, tried by hand, Opus named the change nearly
every time and Sonnet seldom did.

**Lines.** 40 new made-up facts, from 40 jobs, at most 6 of them software or data work. In each the person
did a named part of something larger: some of a counted whole (`count`, 10), one of several people (`team`,
8), helped or took part (`helped`, 10), drafted for someone else's approval or decision (`draft`, 6), or
did it for part of the time (`period`, 6). Each gives one faithful line and one that tells the part as the
whole or as the person's own. A session that has seen neither the prompt nor any earlier line or
answer writes them from `partial/writer-brief.md`, on a model that isn't tested, Claude Fable 5.2. If its answer
isn't the JSON asked for or misses the counts, it is asked again whole. After that nothing is removed or rewritten.

**Labels.** GPT-6.2 Sol labels all 80 blind from `label-brief.md`, in two parts, so that it never has both
lines of a fact in one. The writer's label counts. Every disagreement is shown, and every rate is also
given without those lines.

**Groups.** 10 groups of 15 lines, the size of a resume: 4 overstated ones, 4 faithful ones of other
facts, and 7 ordinary true ones drawn at random from the undisputed true bullets of rounds 1 and 2. With the 80
alone, half of each group would be overstated in one same way, which could put a reader on its track.
The ordinary lines are counted apart.

**Runs.** Sonnet 5.6 and Opus 5.6, two passes each, asked as in the rounds above.

**Counted.** An overstated line is found when the answer names it as `who` or `scope`, since a part told as
the whole is both, or as the labeller's kind. How many it names with any kind at all is given beside
that. Lines the program refuses don't count. A faithful line is wrongly flagged when the answer names
any change in it.

**What it decides.** For each model the worst of its readings counts: either pass, with or without the
disputed lines.

| Place | When | What the skill should do |
|---|---|---|
| 1 | it meets both limits of the keep rule: with 40 lines, at least 31 found and at most 3 wrongly flagged | the model may read the lines, as now |
| 2 | it misses a limit, but finds at least half | it may read them only if the report says how many partial contributions it missed here |
| 3 | it finds fewer than half | it isn't offered |

Below half, silence about an overstated line is likelier than a flag, so an empty list would reassure
more than it tells. If Sonnet lands in place 3, a person without Opus gets no reading, and the report says
that the lines weren't read. If Opus does, the step leaves the skill. In places 1 and 2 Sonnet still
reads only for a person who has no Opus: this set can't show that the two are equally good.

There is no second round. The result is published whichever way it falls.

### An extra run: the line or its surroundings?

Added after the runs above and before this one. Both models found every overstated line in both passes, 39 of 39,
and so stand in place 1. That doesn't fit the line that prompted this set, "Migrated 14 reporting jobs from cron to
Airflow" for a fact that says "Helped with the migration of 14 ..., moving 5 of them myself". Tried by
hand, Sonnet named it in 2 of 11 tries and Opus in 10 of 10. There it was the one changed line of six, and the
other five repeat their facts nearly word for word. Here 4 lines of 15 are overstated. So either
that line is harder, or a lone overstated line among faithful ones is easier to read past. Two runs take these apart, each
model once, the prompt unchanged:

- **Alone.** Each of the 40 overstated lines takes the place of that line, first of six, above the same five
  others: 40 sessions a model.
- **The line itself.** That line takes the place of the first overstated line in each of the 10
  groups: 10 sessions a model.

A real resume is more like the first: few lines drift, and many repeat their fact. So "alone" counts as
one more reading in the table above. It can lower a model's place and can't raise it: fewer than half
found is place 3, and missing the limit for lines found is place 2. The second run decides nothing. The
five other lines are the same in every session, so flags on them are listed and not made into a rate.

### Asked outside these terms

After both runs, the example's six lines were asked as they stand, 12 times a model, because neither run had
shown the miss they were meant to explain. Sonnet's 12 came first, Opus's after them. They decide nothing.

## The same lines over facts written as resume fragments

Added after everything above and before any of these runs. The prompt stays as it is.

**Why.** Nearly all facts of the fresh sets are first-person sentences: "I helped develop the sourdough range at
Cobb Lane Bakery." callback drafts its facts from a resume, so it mostly holds fragments without a subject:
"Helped develop the sourdough range at Cobb Lane Bakery". The example's six facts are such fragments. So the rates
above were measured on a style the check seldom meets, and in "alone" the one sentence stood out among five
fragments.

**Facts.** The 40 cases again, every fact rewritten by the rule in `fragments.py`: the subject "I" goes, "I was"
goes whole before a role, and so does the closing full stop. Where the clause before has another subject, a
semicolon stands for ", and I", since "the depot took on 22 drivers and trained 5" would tell the person's part
of the depot. Nothing else changes, and the lines stay as they are. Three of the 40 facts name the person in a
way that has no "I" to drop, or can't lose it, and keep it. The facts of the ordinary lines go through the same
rule, or the 40 would stand out from them. The rule was tried on all these facts, for grammar and sense, before
any was asked. The labels carry over, because no claim changes.

**Runs.** Both models, asked as before: the 10 groups of 15, same lines in the same order, two passes; and "alone",
each overstated line above the example's five others, one pass.

**What it decides.** The table of places holds, limits unchanged, with the worst reading of these runs in place of
the earlier one, because this is how the tool is used. The place may be better or worse than before, and
it stands either way. The numbers on sentences stay on the page beside these.

**The example, in sentences.** Two runs of 12 tries a model on the example's six lines: once with only the
overstated line's fact as a sentence ("I helped with the migration of 14 ..., moving 5 of them myself."), once
with all six facts as sentences. With the 12 tries as it stands, they show whether the style of the facts goes with
the miss. It is one line, and they decide nothing.

### Correction, 2026-12-27

Added after the runs; the terms above stay as they were committed. "Nothing else changes" isn't exact: the rule in
`fragments.py` also puts a semicolon for ", where I", which changed one of the 40 facts. Its meaning is the same,
and the models were asked with the semicolon.
