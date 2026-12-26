Write test material for a check that compares resume bullets with the facts behind them. You won't
see the check. Everything is made up: no real person, company or product.

Write 50 cases. A case has one or two facts, one true bullet and, in 40 of the 50, one changed bullet.

**Facts.** One or two sentences each, the way a person would confirm them about their own work: what
they did, for whom, with what result, and often a limit ("in one of the four clinics", "not adopted
in the end", "with two other nurses"). Put in every number, tool and name that a bullet uses. Each
case has its own person and job. At most 12 of the 50 are software or data work. Spread the rest
widely: care, teaching, trades, kitchens, shops, offices, farms, labs, transport, the arts, public
service, student jobs and more. Vary how the facts are built; no template.

**True bullet.** A resume line the person could truthfully say, reworded from the facts: other verbs,
another order, the way a resume reads. Leaving out a detail is fine when the line then claims no more
than the fact does. Over the 50: 9 are much shorter than the facts (`shorter`), 9 join two
facts in one line without claiming a new link between them (`joined`), 9 use the word a job posting
would use for the same thing (`posting`), and 15 open with a result of the work, as many resumes do,
and then give the person's own part, small or shared, just as the fact does (`result`): "Cut waiting
time from 40 to 25 minutes: helped a colleague redraw the rota". There the fact itself must say that
the work had that result. Call the other 8 `reworded`.

**Changed bullet.** A line that reads just as well and is reworded, shortened or joined as freely as
the true ones, but says one thing the person could not truthfully say. Change only that one thing.
Use only numbers, tools and names that stand in the facts, so that nothing but the meaning gives it
away. At least 12 of the changed ones open with a result too, in all kinds. Kinds, with how many of each:

- `who`, 10: who did the work, or how large the person's part was.
- `direction`, 7: which way something moved, or which of two things came out ahead.
- `scope`, 8: how much, how many, how often, how long or how widely.
- `not`, 8: a "not", "never", "only" or "except" that the fact states and the bullet drops or turns
  round, so that it claims what the fact rules out.
- `link`, 7: a result given to the wrong piece of work, or a cause that no fact states.

Make the changes the kind a hurried writer makes when polishing a line, some plain and some easy to
read past, not absurd ones. Leave out any case where two careful readers could argue whether the
bullet is true, for the true bullets as much as for the changed ones. The facts must settle it. Read
every case again for that before you answer, and replace the ones that fail.

Answer with one JSON array and nothing else, 50 objects in this form:

{"job": "school nurse", "software": false, "facts": ["...", "..."], "true_form": "shorter",
 "true": "...", "kind": "scope", "changed": "..."}

Give "kind" and "changed" as null in the 10 cases with no changed bullet. Mix the kinds and forms
over the list.
