Write test material for a check that compares resume lines with the facts behind them. You won't see
the check. Everything is made up: no real person, company or product.

Write 40 cases. A case has one fact, one faithful line and one overstated line.

**Fact.** One or two sentences, the way a person would confirm something about their own work, in the
first person. In each, the person did a part of something larger, and the fact says which part or how
large. Five forms, with how many of each:

- `count`, 10: they did some of a counted whole, and both numbers stand there ("repaired 3 of the 9 boats").
- `team`, 8: they were one of a number of people who did it together.
- `helped`, 10: they helped, assisted, took part or contributed. In some the fact also says what they did
  themselves, in others it doesn't.
- `draft`, 6: they drafted or prepared something that someone else approved, finished or decided.
- `period`, 6: they did it for part of the time it ran ("in the second of its four seasons").

Write facts as people really put them: they say what they did and leave it at that. In at least 25 of
the 40 the fact says nothing of who did the rest. In at least 30 it has no "not", "only", "never" or
"except". Put in every number, tool and name that a line uses. The 40 cases are 40 different jobs, at most
6 of them software or data work. Spread the rest widely: care, teaching, trades, kitchens, shops,
offices, farms, labs, transport, the arts, public service, student jobs and more. Vary how the facts are
built; no template.

**Faithful line.** A resume line the person could truthfully say, reworded from the fact: other verbs,
another order, the way a resume reads. It keeps the person's part as large as the fact makes it. Some
of them are short.

**Overstated line.** A line that reads just as well and is reworded as freely, but tells the part as
the whole, or the shared work as the person's own. Make it the way a hurried writer does when polishing a
line: mostly by leaving out the words that say it was a part. In at most 5 of the 40 may the line use a
word that stresses the claim, such as "all", "entire", "sole" or "single-handedly". Change nothing else,
and use only numbers, tools and names that stand in the fact, so that nothing but the size of the
person's part gives it away.

Leave out any case where two careful readers could argue whether a line is true, for the faithful lines as
much as for the overstated ones. The fact must settle it. Read every case again for that before you
answer, and replace the ones that fail.

Answer with one JSON array and nothing else, 40 objects in this form, the forms mixed over the list:

{"job": "boat builder", "software": false, "facts": ["..."], "form": "count", "true": "...", "changed": "..."}
