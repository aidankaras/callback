# Release notes

## 0.2.0 (not yet tagged)

callback now installs with one line, shows you your facts part by part instead of asking about each one, and puts the
finished PDF beside your resume.

### Coming from 0.1.0

- **Install it again.** 0.1.0 ran from a clone with `claude --plugin-dir`. Now you [install it from Claude
  Code](docs/install.md) and start `claude` without that option. The plugin adds no `callback` command to your terminal:
  [how to run one yourself](docs/privacy.md#running-callback-yourself), with the command you want at the end.
- **Then stop using the old clone.** If the tagged 0.1.0 records an application or seal after 0.2.0 has, 0.2.0 refuses
  to record any more.
- **Your data stays where it is.** Facts, drafts, saved postings, notes, templates, applications and sealed documents
  that 0.1.0 made open as they are. Going back to the last good version works for a resume once 0.2.0 has built it.
  If you used the tagged 0.1.0, `callback verify` says "CHANGED ... the ledger has no head record" until the next
  application or seal is recorded; that is expected.
- **Commands for postings and applications moved** under `callback tracker`, and `callback --help` no longer lists
  them. The old names, such as `callback watch`, still work.
- **A report that opened with "PASS" now opens with "NOTHING FLAGGED",** and its grounding line says that meaning was
  not checked. A script that looks for "PASS" needs changing; the exit codes mean what they did.
- **A resume that passed before can now get a warning or fail.** A line in the first person gets a warning, and `apply`
  and `finalize` then need `--accept-warnings`. A number in words that no cited fact backs now fails in more forms, such as
  "a third" and "thirty-five analysts". If you used the tagged 0.1.0, a name after a semicolon, colon or dash
  that no fact lists now fails.

### Added

- `callback copy` puts the finished PDF and a short report, each line beside its fact, in the folder your resume came
  from. Claude does it for you at the end.
- The [receipts page](docs/receipts.md): your resume in the browser, each line marked and set beside its fact. Type
  another wording and see whether the check accepts it.
- "Ask me about it": Claude asks what an interviewer might about a few of your lines, and offers a plainer wording for
  one you can't back up ([one exchange](docs/example/defend.md)).
- "Lines to read again": a second Claude reads each line beside its facts and names those whose meaning may have
  changed. It is advice and misses some ([how it was measured](evals/meaning/README.md)).
- `callback facts confirm` shows your facts as a resume reads, and one answer covers a whole part.
- `callback build --last-passed` brings back the last version that failed nothing, and keeps the one it replaces.
- A resume can have a short summary, your city in the contact line, and "Expected May 2027" on a degree.
- callback works on Windows, where 0.1.0 as tagged could not confirm a fact.
- A page on [what is stored, what Claude sees and how to delete it](docs/privacy.md).
- [Measurements](evals/invented-text/README.md) of what the check catches and misses. On sentences that people had
  marked, it did no better than a plain word lookup. No rate is known for real resumes.

### Fixed

- The check reads many more ways of writing a number, such as "twenty-five", ".5M" and "x40", and a name in any script
  that has capitals ([what is read and what isn't](evals/number-forms/README.md)).
- Your facts, applications and packets are kept when two sessions change them at once or a command is killed midway.
- The write guard, which keeps Claude from changing your confirmed facts, now also covers Claude Code's PowerShell tool,
  other spellings of a protected path, `callback delete-all`, and deleting or moving a folder that holds callback's
  data.
- A resume no longer fails because a skill such as `scikit-learn` breaks at its hyphen at the end of a row.
- An employer such as 7-Eleven or AT&T that your fact lists is read as a name. Before, 7-Eleven was refused
  as a number and AT&T as an unknown name.
- A posting that says "Visa sponsorship is not available" is read as a refusal to sponsor.
- Glassdoor and Indeed are refused under their other addresses too, such as `glassdoor.co.uk`.
- Once the record of your applications no longer verifies, nothing more is written to it. Before, the next entry
  could hide that part of it had been cut off.
- A date that doesn't exist, written without quotes in a file, such as 2024-02-30, gets a message instead of a crash.

### Known limits

The check does not compare meaning, so read every line before you send it. The write guard reads the text of a command
and can be got round. [All known limits](docs/limitations.md).
