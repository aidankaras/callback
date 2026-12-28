# callback

[![CI](https://github.com/aidankaras/callback/actions/workflows/ci.yml/badge.svg)](https://github.com/aidankaras/callback/actions/workflows/ci.yml)

callback checks the resume an AI writes for you against facts you confirmed, and refuses the draft when it finds a
number, date, known tool or name that they don't back.

It is a plugin for [Claude Code](https://code.claude.com/docs/en/setup). You give Claude your resume and a job
posting. Claude writes the draft. An ordinary program, not an AI, checks it, and you get a PDF, one page unless you ask
for more, with a report that shows each line beside the fact it rests on. The check misses changes of meaning and some
wrong numbers, so you still read every line: [what it catches and misses](#what-it-catches-and-what-it-misses).

![Recording of callback on a made-up person's resume. The person confirms their facts in a terminal. A
draft with an invented "40%" and "Kubernetes" is refused, with three things to fix. Without them nothing is
flagged, though "Migrated 14 reporting jobs" says more than its fact, "Helped with the migration of 14
reporting jobs". Claude Opus 5.6, reading as a second reader, names that line. The line is put right, and the PDF
and its report are saved.](docs/images/demo.svg)

*callback's own output on a made-up person, but for the notes after `#` and the headings over a bullet or over what to
fix, which the script that ran it added. The draft, with its invented line, was prepared for this example, and the script typed the
answers. The second reader's answer is a saved one from Claude Opus 5.6. [The same as
text](docs/images/demo.txt).*

The resume that comes out:

![The finished one-page resume of the made-up Dana Vex: experience, projects, education and
skills.](docs/images/example-resume.png)

Claude then offers you the receipts page: your resume in the browser, each line marked with what the check
and a second Claude made of it, and beside a line you choose, the fact it rests on. You can type another wording there
and see whether the check accepts it ([more on the page](docs/receipts.md)). Or say "ask me about it", and Claude asks
you what an interviewer might about a few of the lines ([one exchange](docs/example/defend.md)).

## Install

callback is free. You need Claude Code, which takes a paid Claude plan or a Console account,
[Git](https://git-scm.com/downloads) (on Windows, Git for Windows with its usual settings) and
[uv](https://docs.astral.sh/uv/), a free tool that fetches the Python callback runs on. To install uv, open a terminal
(on Windows, press Start and type PowerShell; on a Mac, open the app called Terminal) and paste one line:

- Windows (PowerShell): `winget install --id=astral-sh.uv -e`
- macOS and Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`

Then open a new terminal and start `claude`. If it asks "Trust this folder?", "No, exit" is already chosen: to trust
it, press the down arrow, then Enter. Then type:

```text
/plugin install callback --marketplace aidankaras/callback
```

If it asks "Add marketplace?", press `y`; at "Install for you (user scope)", press Enter. If the install line gives an
error, your Claude Code is probably older than 2.1.275. Quit it, run `claude update`, and try again.

Quit Claude Code and start it again. The first start downloads about 80 MB, once. Type `/mcp` to see whether callback
is connected. If it shows as failed, give the download a few minutes, then choose callback and Reconnect.
[Other messages, updating and removing](docs/install.md).

## First run

1. Put two files in one folder: your resume as a PDF (save a Word file as PDF first) and the job posting, its text
   copied into a text file. Open a terminal in that folder: on Windows, right-click an empty spot in it and choose
   "Open in Terminal"; on a Mac, right-click the folder, then Services, "New Terminal at Folder". Type `claude` and
   press Enter.
2. Ask, with your own file names:

   ```text
   Tailor my resume.pdf to the job in posting.txt
   ```

   When Claude Code asks whether callback's tools may run, allow them.
3. Claude reads your resume, may ask about things the posting wants and your resume doesn't say, and gives you one
   line to paste.
4. **The one step outside the chat:** open a second terminal (PowerShell on Windows, Terminal on macOS and Linux), in
   any folder, and paste that line. If it shows as two lines, widen Claude's window until it is one, then copy it. It
   starts with `uv run` and ends with `callback facts confirm`. It shows your facts part by part, as in the recording.
   Type `y` if a part is right, or the numbers of the lines that are wrong; those are left out. This step is yours:
   callback refuses it when Claude tries.
5. Go back to Claude and say you're done. If a fact was wrong, say what is right; you then paste the same line once
   more, and it shows only what changed. Claude writes the draft and fixes what the check refuses. The PDF and a text
   report land beside your old resume, under a name such as `Dana Vex resume acme-ml.pdf`. Your old resume stays as
   it was.
6. Read the report before you send anything. callback never submits an application.

It writes [cover letters](docs/using-callback.md#cover-letters) too, checked against your facts and the posting.

## What it catches, and what it misses

It refuses a draft with:

- a number or date that the facts behind that line don't give, such as the "40%" above;
- a tool it knows, or a name in the middle of a line, that those facts don't list;
- a claim from a fixed list of phrases, such as "led a team", "award" or "doubled", that they don't make;
- an employer, title or date that differs from your fact, or a skill you never confirmed;
- text a reader can't see, or a page whose text comes out in the wrong order when a simple program reads it.

It misses:

- **A change of meaning in ordinary words.** The program saw nothing wrong with "Migrated 14 reporting jobs", though
  the person had only helped.
- **A false fact.** It compares the draft with what you confirmed, and nothing else.
- **A right number in the wrong place.** A rounded figure passes ("1M" for 1,400,000), and so does one within
  0.5% of yours. Where a fact allows a percentage to be worked out from its figures, that percentage passes even in a
  line about something else.
- **A tool it doesn't know, or a name such as eBay,** that starts with a small letter.
- **A vague amount,** such as "over a decade of experience" or "several teams".

<!-- second-reader -->
For the first of these, a second Claude, on Opus if your plan has it, reads every line again beside its facts, and
the report lists the lines to look at. That is a model's advice: it misses changes, and it can name a line that is
fine. It was tried on 40 made-up facts, written as resume fragments like most that callback keeps, each with a line
that says more than the fact does. The program refused one of these lines. Opus 5.6 named all 39 others. Sonnet 5.6
did too in groups of 15 lines, but found 37 of 39 when each stood alone among faithful lines. These were clear cases;
real ones can be harder to see. Asked 12 times about "Migrated 14 reporting jobs" above, Opus named it every time and
Sonnet 3 times ([how it was measured](evals/meaning/README.md)).
<!-- /second-reader -->

So read the lines yourself. The report puts each one beside its fact for that.

## How well the check works

<!-- measured:headline -->
The check is good at clearly wrong numbers and swapped tools, and a plain word lookup, which only asks whether a number or a capitalised word stands in the facts, does as well there. Beyond the phrases on its list, it noticed no change of meaning.

**Made-up resume lines.** Templates turned 40 invented facts into lines, some true, some with one thing changed:

| The line | callback refused | Plain word lookup refused |
|---|---|---|
| **False:** a clearly wrong number | 40 of 40 | 40 of 40 |
| **False:** another tool | 40 of 40 | 39 of 40 |
| **False:** a claim phrase on callback's list, such as "led a team" | 320 of 320 | 0 of 320 |
| **False:** other words changed who did it, the direction, a "not" or the scope | 0 of 706 | 0 of 706 |
| **False:** a number 0.4% off | 0 of 14 | 14 of 14 |
| **True:** a rounded number, or a tool's short name | 2 of 24 | 22 of 24 |
| **True:** a percentage worked out from the fact's two numbers | 39 of 40 | 39 of 40 |

callback adds two things to the lookup: it refuses the claim phrases on its list, and it lets through most true lines with a rounded number or a tool's short name. In return it misses a number that is slightly off.

Say your fact has "from 640 to 480" and Claude writes "by 25%". callback refuses that, though it is right, unless the fact itself allows the percentage to be worked out, and Claude is told to write that rarely. Where every fact allowed it, callback refused 0 of 40 such true lines, but let through 80 of 80 false ones, which gave the right percentage for something else or swapped rise and fall.

For comparison, a small open language model, no part of callback, refused 114 of 120 lines with a changed direction, "not" or scope, 0 of 40 where only who did it changed, and 21 of 40 true percentages.

**Other text.** 20,330 sentences that language models wrote for web answers, news summaries and business descriptions, not resumes, in which people marked what was invented. Of the sentences with an invention, callback caught **19%**, the plain lookup 18%, and a rule that only counts new words 23%. As many refusals placed at random would have caught 15%. Of callback's refusals, 30% were of a sentence with a marked invention. Overall it did no better than the lookup. **Limit:** "caught" counts only inventions that are marked. The first marks miss many. A language model then picked 58% of the answers for two people to look at again; the others keep the first marks, so some inventions are probably still unmarked.
<!-- /measured -->

There is no rate for real resumes. Nor is it known how often Claude invents something without callback: in three small
test runs each way, on an earlier version, a posting asked for skills and numbers that the person's facts lacked, and
Claude put none of them in the resume, with callback or without ([those runs](evals/README.md)).

Claude wrote the invented facts and templates, knowing how the check works. callback is new: one real resume built with
it is on record, and no outside users. [The method, every table and the data](evals/invented-text/README.md).
[`scripts/check.py`](scripts/check.py) recounts the table and the rates from the saved data and fails if one differs.

## Privacy

callback keeps your facts, drafts and reports on your computer, in the folder `.callback` in your home folder. The
finished PDF and its report go beside your resume. There is no callback account, website or telemetry.

Claude does the writing, so what your session reads, your resume and facts included, goes to Anthropic under your own
Claude account. [What is stored, what Claude sees and how to delete it](docs/privacy.md).

## More

- [Every command and format](docs/using-callback.md), and [finding postings and tracking
  applications](docs/tracker.md)
- [How it works](docs/how-it-works.md) and [all known limits](docs/limitations.md)
- [Contributing](CONTRIBUTING.md)

MIT license; see [LICENSE](LICENSE).
