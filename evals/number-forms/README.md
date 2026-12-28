# Ways of writing a number

Two lists that the grounding check is held to by `tests/test_grounding.py`. Neither is a
measurement: they are what the check is built to do.

| File | What it is |
|---|---|
| `forms.yaml` | 170 ways of writing a quantity in a resume line, each with what the check does and why: 142 are held to a figure in the cited facts, 8 are claim words a fact has to say, and 20 are left open on purpose |
| `ordinary.yaml` | 248 ordinary resume lines with words that only look like quantities ("zero-downtime", "third-party", "half-time"), each with the kinds of finding the check gave before it read numbers in words in full |

## What the tests ask

- A form that is **held** is refused when the cited fact has no figure for it, passes when the fact
  has the figures the row names, is refused again when any one of them is missing, and is refused
  with a figure next to the right one. A form in words also passes when the fact's own text is the
  line.
- A form that is **said** is refused until a fact says it in words.
- A form left **open** passes with nothing behind it. It is pinned, so that it can't be closed or
  opened without this table and [`docs/limitations.md`](../../docs/limitations.md) following.
- The rows marked `places` are run through a resume build, a cover letter, form answers and the
  receipts page as well (`tests/test_build.py`, `tests/test_letter.py`).
- An ordinary line gets the findings it got from the check before it read numbers in words in full.
  Nineteen lines differ, and each says why.
  Eight are refused now: they hold a number word that was hidden by a hyphen or is an ordinal
  ("forty-hour week", "fourth-quarter"), which the check refused in digits before. Eleven true
  lines pass now that were refused: "40 per cent", "$5 Million", "three quarters of" on 75%, "more
  than two hundred" on 201, names with an apostrophe ("O'Brien", "O'Brien's", "Veterans' Hospital",
  "l'Oréal") and a name in single quotes.

## Phrases with more than one honest reading

The line passes when a cited fact backs one of the readings, and is refused when it backs none. A
reading no person would mean is no reading.

| Phrase | Readings |
|---|---|
| "three quarters of record growth", "by nearly three quarters" | three quarters of a year (3), or 75%. Four or more quarters are always a count |
| "a thirty-second pitch" | thirty seconds (30), or the thirty-second of something (32) |
| "twenty two-bedroom apartments" | 20 and 2. Not 22: after a space, a number that opens a hyphened word belongs to that word |
| "a fifth of", "by a fifth" | the fraction (20%), or the rank (5) |
| "cut it in half" | a half (0.5 or 50%), or a fact that says "halved" |
| "fourth-quarter targets" | the rank (4), or a fact that says "Q4" |
| "a couple of interns" | a fact's "a couple", or its "two" or 2 |

## What is left open, and what is read less well than a person reads

Not read, so it passes with nothing behind it:

- "one" alone ("number one"), except before "percent"; "a single", "sole", "both";
- "first", "second" and "third" as ranks ("ranked third", "a third office", "a third party");
- vague amounts and spans: "a few", "several", "many", "a handful", "a pair", "a trio", "a decade",
  "a month early", "an order of magnitude", "scores of", and bands such as "mid-teens", "high
  nineties", "top decile". "Dozens", "hundreds", "tens of", "multimillion" and the like are claim
  words, which a fact has to say;
- "double", "triple" and "halve" as plain verbs and adjectives, and "doubling", "tripling", "halving":
  only "doubled", "tripled", "trebled", "quadrupled", "quintupled" and "halved" are claim words;
- "half" before a noun ("half marathon", "half days"), and "half" and "quarter" as a span of time
  ("the first half", "each quarter", "by quarter", "in a quarter"). "A quarter" is the fraction after
  "by", before "of the", "of our", "of all" and the like, and in "in a quarter the time", and nowhere
  else ("a quarter of users", "within a quarter");
- after "by" and "in" a half and a third are amounts whatever follows ("by a third using macros", "in
  half by rewriting it"), except before a noun from a short list that makes a name of them: "by a third
  party", "by a third reviewer", "in a third language", "in half precision", "in half days". Before a
  noun that is not on it ("in a third notebook") the words are held as the fraction, until the fact
  says the same. Between "by" or "in" and the fraction a list of words is known ("slightly more than",
  "an average of", "an estimated"); any other word there ("by what we think is a third using macros")
  leaves it unread. Without "by" or "in", "a third" is read at the end of a clause and before a short list
  of words ("a third of", "a third in 2023"), and not before others ("saved a third using macros");
- "twice" and "thrice" at the end of a clause ("told twice");
- fixed phrases: a word after "zero-" ("zero-downtime"), "net-zero", "three-point", "five-star",
  "nine-to-five", "eleven-plus", "two-by-four", and a number word from two to twelve before "-way",
  "-factor", "-sided", "-phase", "-tier", "-step", "-pass", "-tailed", "-dimensional", "-pronged",
  "-sample", "-key", "-whys", "-axis", "-stroke", "-segment", "-pager", "-ring", "-colour", "-wheel"
  or "-eyes";
- digits straight after a letter of a script written with spaces, or after a full stop, which are
  mostly part of a word ("p99", "v2"): "top5" and "no.5" are not read. After a Chinese or Japanese
  character digits are read. After a small x digits are a multiple ("x40"), except in "x11", "x32",
  "x64", "x86", "x264", "x265" and "x509";
- "6 mil" and "12 MN" are 6 and 12: a thickness and a state, not millions. "5mn", "5 mn", "5bn" and
  "5MM" are millions and billions;
- a number word spelled with look-alike letters of another alphabet, a Roman numeral sign, and a circled digit
  ("⑩").

Read more strictly, or less well, than a person would:

- any other number word in a set phrase is held like its digits ("forty-hour week", "eleventh-hour",
  "five-nines", "six-figure"): the fact has to say it;
- a fraction in digits is held as its two numbers ("1/3" needs a 1 and a 3), and the first end of a
  range as written ("10-15K" needs a 10);
- raised digits are not read ("10⁶" is held as 10), a number with spaces inside is held as its parts
  ("1 200"), one group of three after a point is a decimal ("40.000" is held as 40), and "5T" and
  "1.5cr" are held as 5 and 1.5;
- a number in words is exact, and a number with an exponent too: "seven hundred and one" doesn't
  pass on 700, nor "3e1" on 25. Digits keep their rounding ("1.2M" for 1,234,000), and so do words
  after "over", "more than", "nearly", "about", "at least" and the like: they pass where the same
  number in plain digits would, within half a unit or 0.5% ("over a million" on 1,003,000, not on
  1,300,000);
- characters without width (a soft hyphen, a zero-width space) are read both as nothing and as a
  space, and the line has to pass both ways.

Names: a name is known by its capital, in every script that has them. Not checked: a name in
Georgian's everyday letters, a capital behind a letter-like mark ("ʻIolani"), and, in the middle of
a line, a name after a small-letter prefix and a hyphen ("ex-Google"): checking it would also
refuse "non-English" and "post-Series A" lines whose fact says it otherwise.

## What is looser than before

Before the last round of changes, run on 60,000 generated pairs of a line and a fact, and on 6,000
more in Chinese and Japanese, the check passed 749 pairs that the check before it read numbers in
words in full had refused. In each the fact holds the line's own number, written another way:
digits with a fraction sign or "and a half" on the figure or on the same words in the fact ("3½",
"six and a half" on 6.5); a compound in words on its figure ("fifty thousand", "eighty eight", "two
dozen", "half a million", "a quarter of a thousand"); digits with a magnitude in words ("5 hundred",
"12 dozen"); a count of quarters on the count or the fraction; a number with an exponent on its
figure; "forty nine percent" on a figure with no unit. Since then, words after "over", "more than"
and the like also pass on a figure close to them.

## Who wrote them

Claude, an AI agent, wrote both lists on 2026-12-27. The first 133 rows of `forms.yaml` were written
down before the code that reads them; the other 37 came with the reviews, after it, and so did a new
verdict on one of the first. `ordinary.yaml` came after the code too, with the verdicts of the check
before it read numbers in words in full. A second Claude session that had written none of it then
tried 181 further wordings, and an independent review ran 60,000 generated pairs and its own lists;
what they found was fixed or is listed here as open, and their ordinary lines joined the second list.
No person has reviewed them. They are
wordings someone thought of, not a sample of real resumes, so they say what the check does with
these forms and nothing about how often a form it misses turns up.
