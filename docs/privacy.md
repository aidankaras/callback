# Privacy

What callback keeps, what Claude sees, what uses the network, and how to delete all of it.

## What is stored, and where

Everything is on your computer, in one folder: `.callback` in your home folder, or the one
`CALLBACK_HOME` names. On macOS and Linux only your account can open it. On Windows it has the
permissions of the folder it is in. The files are not encrypted.

| In that folder | What it holds |
|---|---|
| `facts.yaml` | your facts: contact details, jobs, degrees, projects, skills, and which you confirmed |
| `inbox/` | the text of the resume you imported, the facts drafted from it, saved postings |
| `outputs/` | for each job: the resume, letter, answers and reports, what you applied with, interview notes; also `passed.yaml`, a copy of the last resume document that failed nothing, and `replaced.yaml`, a draft that a build or a saved resume took the place of |
| `resume-folder.txt` | the folder your resume came from, so the finished one can go beside it |
| `profile.yaml` | your page limit and, if you set them, work authorization, degree, graduation, internship terms and which kinds of posting you want first |
| `notes.yaml` | preferences you gave ("one page always") |
| `templates/`, `briefs/` | resumes saved to reuse, and notes on how a field hires |
| `applications.yaml`, `ledger.log`, `ledger.head`, `.key` | what you applied to and what came back, and the seal that shows whether it was changed |
| `.locks/` | empty files, one for each thing two commands must not change at the same time |
| `targets.yaml`, `criteria.yaml`, `postings.json` | the companies you watch and the postings found |

One thing goes elsewhere: when you ask for a finished resume, the PDF and a short report are put
beside the resume you started from, or in the folder you name. Your own resume is only read.

callback refuses to store a fact or note that states your date of birth, age, social security number,
salary, marital status, religion, disability, race, gender or street address. It recognises the
usual wordings, not every one.

## What Claude sees

callback has no account and no server, and nothing in it calls a language model. It works inside your
own Claude Code session, so what the session reads goes to Anthropic, under your own Claude account
and its settings, like anything else you say there. That includes:

- the text of your resume, once you import it, and the posting;
- your facts, notes, drafts and the reports on them;
- each line of the finished resume with the facts behind it, once more: a second reader inside the same session, a
  subagent, looks for lines whose meaning may have changed. It uses your own Claude session and counts toward your
  plan. callback sends nothing itself: it writes the text, and keeps the answer in `outputs/`;
- your applications and what came back, when you ask about them.

**callback can't stop Claude from opening your resume file itself.** The plugin tells Claude to import it
first, so that callback screens it, but Claude Code can read any file you point it at. If Claude opens
the file directly, everything in it reaches the session, text you can't see included, whatever the
screen would have said. If the resume didn't come from you, or you aren't sure what is in it, import
it yourself before you mention it to Claude: [the line to paste](#running-callback-yourself).

If callback finds text in your PDF that a reader can't see, it says so and does not pass any of the
PDF's text to the session. A few ways of hiding text get past it: see [limitations.md](limitations.md).

## What uses the network

Importing a resume, confirming facts, checking, making the PDF and copying it use no network.
The receipts page is a page on this computer only, opened in your browser, and it sends nothing.
These do:

- **Installing and updating.** Claude Code fetches the plugin from GitHub. uv downloads Python and
  the packages callback runs on, at the first start and after an update.
- **Looking for postings, when you ask.** callback reads the public posting pages of Greenhouse, Lever,
  Ashby and Hacker News, or the one careers page you name and that site's `robots.txt`. A request
  carries the company's board name or the page's address, and says it comes from callback. It carries
  nothing about you.
- **Drafting facts from GitHub, when you ask.** It sends the username you give to GitHub's public API.

Claude may also search the web or open a page itself. That is Claude Code, not callback, under the
permissions you give it.

callback never submits an application, and has no telemetry.

## Delete all of it

Delete the `.callback` folder in your home folder, or the folder `CALLBACK_HOME` names if you set it.
That is everything callback stored. There is no undo.

callback can also empty the same folder and list each thing it removed. That is `callback delete-all`,
which you run [yourself](#running-callback-yourself): the plugin refuses it when Claude tries to.

Four things are not in that folder:

- the finished resumes and reports that were put beside your own, which are ordinary files of yours;
- the plugin itself: see "Remove" in [install.md](install.md);
- the Python that uv downloaded and its cache of packages, which uv keeps in folders of its own and shares
  with anything else you use uv for: `uv cache clean` empties the cache, `uv python list` shows
  each Python and `uv python uninstall 3.12` removes one. None of it holds anything about you;
- the conversation, which Claude Code and your Claude account keep by their own rules.

## Running callback yourself

Installing the plugin doesn't add a `callback` command to your terminal. Run `claude plugin list` to see
which version of callback you have, then paste one of these with that number in place of `<version>`.
The first screens a resume for hidden text and imports it; the second deletes everything callback stored,
without asking again.

```
uv run --locked --no-dev --project "$HOME/.claude/plugins/cache/callback/callback/<version>" callback import "<your resume.pdf>"
uv run --locked --no-dev --project "$HOME/.claude/plugins/cache/callback/callback/<version>" callback delete-all
```
