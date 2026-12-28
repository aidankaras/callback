# Limitations

What `callback`'s checks do and do not cover, what is not built yet, and what is out of scope
by design rather than merely unimplemented.

## What is not known

- **How often the check is right on real resumes.** The measured rates come from other kinds of text, and the resume
  bullets are built from templates ([the measurement](../evals/invented-text/README.md)).
- **How often Claude would invent something without callback.** In three small runs each way on an earlier version, a
  posting asked for skills and numbers that the facts lacked, and Claude put none of them in the resume, with callback or
  without ([evals](../evals/README.md)).
- **How complete the marks behind those rates are.** The first marks miss more than half of the sentences that the
  fuller ones mark, so some refusals they count as wrong may be right. The fuller marks came about with a language
  model's help, and probably still miss some inventions.
- **Whether callback helps anyone get an interview.** One real resume built with it is on record, and no outside users.

## What the checks cannot know

- **Whether a confirmed fact is true.** The checks hold the numbers, dates, tools and names
  in a document to facts the candidate confirmed. A fact the candidate confirmed but that is false
  passes everything.
- **Ordinary wording.** Bullets and cover-letter sentences are checked for numbers in digits and
  in words, dates, technologies, mid-sentence capitalised names and a fixed list of claim words.
  A technology is recognised by the alias table or by its spelling; one written in
  lowercase letters only and absent from the table (`xgboost`, `dbt`, `pytest`) reads as an
  ordinary word and is not checked, while `XGBoost` is. A capitalised word straight after `.`,
  `!` or `?` is taken as the start of a sentence and not checked as a name, so a bullet written
  as two sentences ("... in Python. Google adopted it") hides the second one's first word; a
  semicolon, colon or dash does not exempt the word after it. Ordinary verbs and nouns are not
  compared: "led the migration" and "helped with the migration" ground identically. How much this lets through is measured in
  `evals/invented-text/README.md`. The `style` gate adds only a fixed list of stock phrases, copying
  from a brief's exemplars, and a warning on a resume bullet with no digit and none of its cited
  facts' entities; it does not judge whether a sentence is good.
- **What "Lines to read again" misses.** Before the copy, Claude reads each line beside its facts and names the ones
  whose meaning may have changed. It is a second reader, not a check: it can miss a change, name a line that is fine, and
  answer differently the next time. It was measured only on made-up bullets with clear changes, read by Claude Sonnet 5.6
  and Opus 5.6 in sessions without tools ([every number](../evals/meaning/README.md)). Over 40 facts written as resume
  fragments, as callback mostly keeps them, Opus named all 39 overstated lines that the program lets through; Sonnet did
  too in groups of 15, but found 37 of 39 when each stood alone among five faithful lines. The other sets had mostly
  facts written as full sentences. One more line, "Migrated 14 reporting jobs" for "Helped with the migration of 14
  reporting jobs ..., moving 5 of them myself", was asked 12 times: Opus named it every time and Sonnet 3 times. In an
  earlier set of tries on that line it was 10 of 10 and 2 of 11 ([those answers](example/read-again-tries.json)). So the
  skill asks for Opus and the report names the model that read, as the session gave it; the program can't check that.
  How often other lines are missed in the same way isn't known. Changes that careful readers could argue about, other
  models, much longer resumes and the subagent the skill uses weren't measured. Expect it to name some true lines too,
  above all where a fact leaves out something the line says. The program takes only entries that quote the line and
  its fact, so text in a fact can't add an entry of its own; text written to the model there could still
  talk it out of naming one. It covers the resume, not letters or form answers.
- **What a resume line can say that the check doesn't read.** These pass with nothing behind them,
  and resumes say them often:
  - a span of time said with "a" or "an": "over a decade of experience", "a month early", "an hour a
    day";
  - "ranked first", "number one", and "second" and "third" as ranks ("1st" and "3rd" are held);
  - "several", "a few", "many", "most of", "the majority of";
  - a band: "top quartile", "top third", "mid-teens";
  - "a third" or "a quarter" without "by" before most words: "saved a third using macros", "a quarter of users";
  - a claim word with "'s" on it: "the award's prize money";
  - a name at the start of a sentence ("Google engineers used the tool"), a name in small letters
    ("eBay", "adidas"), and a name after a small-letter prefix and a hyphen ("ex-Google");
  - a name in a script without capitals: Chinese, Japanese, Korean, Arabic, Hebrew, Hindi, Thai;
  - a number word in a language other than English ("veinte", "五百万").

  What is read as a number: digits with a magnitude or a sign (`.5M`, `5bn`, `x40`, `1e6`, `½`), and
  words ("twenty-five", "a twenty-person team", "two and a half", "a dozen", "a third", "ranked
  fifth", "fivefold", "twice as fast"). A number in words passes when a cited fact has that amount in
  `numbers`, with a unit that fits ("fifty percent" on no count of things, "twenty engineers" on no
  percentage), or says the same number in the same kind of words. A fraction also passes on a
  percentage ("a third" on 33%). A number in digits still needs an entry in `numbers`. Where words
  have more than one honest reading, one backed reading is enough: "three quarters of" is 75% or
  three, "a thirty-second pitch" is 30 or 32. A few set phrases with a number word are held like
  their digits and can be refused though true, until the fact says them: "forty-hour week",
  "eleventh-hour", "five-nines".
  [`evals/number-forms/README.md`](../evals/number-forms/README.md) lists the forms that were tried,
  whether each is read, held or left open, and why. Others may pass unread.
- **Which occurrence of a value a claim means.** Numbers match by value against the cited facts,
  not by position, and a number matches any cited value that rounds to it at its last printed
  digit: "1.2M" passes for 1,234,000, and so does "1M" for 1,400,000. A figure within 0.5% of a cited one matches too.
  Where a fact declares that a percentage may be worked out from two of its figures (`derived`, which the skill writes
  rarely), that percentage matches whatever it is said about, and with the direction reversed. Where it doesn't, a
  worked-out percentage is refused, a right one too, unless the fact happens to hold the same number. A quantity recorded with a percent unit cannot back a plain count, but a quantity
  recorded with no unit can back either.
- **Whether a saved posting is the real one.** A cover letter's claims about the employer are held
  to the posting saved in `inbox/<job>.md`. `callback postings take` writes the text a board's API
  returned, but the file can be edited afterwards, and a posting pasted in by hand is trusted as it
  is: neither can be told from a genuine one.
- **Every way to describe the candidate indirectly.** An employer sentence may not use first-person
  words, the candidate's name, or a fixed list of referents and relationship verbs ("applicant",
  "she", "interviewed", "hired"); a relationship with the reader ("met", "referred", "suggested")
  must be stated in a cited fact. Both are word lists, so a paraphrase outside them is not seen.

## Guards that are defence in depth, not containment

- **The write guard** refuses an assistant's writes to the fact store, the application record,
  sealed documents and itself. For Bash, it resolves the paths a command names, after `cd`,
  `pushd` and `-C`, and with `~`, `$HOME` and `$CALLBACK_HOME` expanded. It does not catch a path a
  command builds at run time: from another variable, `find`, an encoded string, or a script it runs.
  The same holds for the commands only the candidate may run: the guard reads the words
  `facts confirm`, `facts retire` and `notes activate` in a command's text, whatever the space
  between them, and cannot read them in a command that assembles them, as in `V=retire` followed
  by `callback facts $V`, or that splits one with quotes.
  It also refuses `callback delete-all`, and a command that removes, moves or copies over a
  directory above the data home (`rm -rf ~`). It compares file names without case and, on
  Windows, folds `\\?\` and `\\localhost\C$` spellings to the drive path. Claude Code's
  PowerShell tool is read through the same rules after `$env:` paths and backslashes are
  rewritten, and is refused outright if it names a protected file anywhere; PowerShell has more
  ways to reach a path than those rules model, so it is the weaker of the two. Still not caught:
  a symlink made earlier in the same command and written through, a `cd` that `CDPATH`
  redirects, and anything run from a script file.
  The rule about directories above the data home sees through what stands before a command
  (`nice -n 5`, `sudo -u x`, `env A=1`, `timeout 5`, stacks of them) and reads the text after
  `bash -c` and `eval`. It does not catch a command inside a quoted substitution or in backticks
  (`echo "$(mv ~ x)"`), one handed as a single quoted word to anything else (`watch 'mv ~ x'`, `trap`,
  an alias) or quoted as `$'...'`, one that `git` runs (`git submodule foreach ...`), one that gets the
  directory from another command (`echo ~ | xargs rm -rf`, `Get-ChildItem ~ | Remove-Item`), one a shell
  reads as input (`bash <<< 'rm -rf ~'`), or a move or delete by a program whose words it doesn't know
  (`perl`, `python3 -c`, `rclone purge ~`, `npx rimraf ~`, `git -C ~ clean`). What `docker` and `ssh`
  run is not judged. A command of many hundreds of lines after several `cd`s can take longer than the
  hook's 10 seconds, and older versions of Claude Code then let it run. That rule
  also refuses some harmless commands, accepted as the price of closing `rm -rf ~`:
  `tar czf backup.tgz ~`, `chmod -R u+w ~`, and `find ~ ... -exec ...` even when the command it
  runs only reads (`-exec` can run anything, and the guard does not judge what). So is a program it
  doesn't know that is given a word such as `cp` or `move` and then such a directory
  (`aws s3 cp ~ ...`, PowerShell's `try { Copy-Item a ~ } catch { }`), an option it doesn't know on
  `sudo` and the like, a copy or move into such a directory with a redirect after it, whose file it takes
  for the target (`mv a ~ > log`, `xargs -n1 cp -t ~ < list`), and what a remote shell other than `ssh`
  runs (`vagrant ssh -c "rm -rf ~"`). In PowerShell, where `*` also matches names that start with a dot,
  `Remove-Item *` from the home folder is refused because it would take the data home with it.
  It guards against accidental writes, not a determined process.
  A command that finds its files while it runs is not caught either: `find ~ -name facts.yaml |
  xargs sed -i s/a/b/` names no path the guard can resolve, and neither does a loop over a listing.
  It also refuses writes to the records of what callback found in a draft (`report.json`, `reading.json`,
  `letter-report.json`, `answers-report.json`); a folder copied over a draft, records and all, is not caught.
- **The write guard with no Python** follows a much shorter rule. If you have facts on file, or it can't
  tell, it refuses every write and every command. If you have none yet, it refuses only a call
  whose text holds "callback", the name of the folder `CALLBACK_HOME` gives, or an escape that could spell
  one. Until uv is installed and there is a first fact, that leaves open a call that reaches callback's
  empty folder or the plugin's own files without naming either: through a wildcard (`.call*`), a
  variable, a link, a script, a delete of a folder above them, or a name the shell puts together: split
  by a line break or an empty variable (`.callb$@ack`), or with a letter escaped (`$'\x63allback'`). Someone could plant a facts file or a changed
  plugin that way before you start, so read what `callback facts confirm` shows you, as always.
- **The careers-page reader** refuses a host that resolves to a private, loopback or link-local
  address, but checks the address before connecting and the connection resolves the name again, so
  a host whose DNS answer changes in between (DNS rebinding) is not caught. It reads only the
  page's JSON-LD, which the employer can make say anything; `validThrough` catches a posting the
  employer has closed, not one it has simply left up.
- **Confirmation needs a terminal, and a terminal can be faked.** `callback facts confirm` reads
  from `/dev/tty` (on Windows, the console, `CONIN$`), so a process without one cannot confirm a
  fact; but `script` or `unbuffer` gives a child process a pseudo-terminal, under which it can, and
  on Windows a program can write key presses into its own console's input. A child of the
  assistant's own shell on Windows usually shares the session's console, so it can open `CONIN$`;
  what it reads there is still only what is typed at the keyboard. The write guard refuses any Bash command
  that names `facts confirm` other than a search or `git` (so `script -qc`, `bash -c`, `watch`,
  `find -exec` and the rest are all refused, at the cost of a harmless `timeout grep`). A phrase
  split across words, or a script written to a file and then run, is not caught. That stops an
  assistant confirming by accident or on a posting's instruction. It does not stop a program
  written to get round it, and anyone at the candidate's own terminal can confirm.
- **The hidden-content screen** reads colour, size, position, rendering mode and Unicode from the PDF
  and follows form XObjects. It does not measure pixels. The module docstring of
  `core/checks/hidden.py` lists the remaining channels (zero opacity, clipping, a colour-matched box,
  CMYK conversion bias). Anything it cannot judge, such as a pattern fill or an unreadable
  background, fails rather than passes.

- **The ledger proves order and completeness against its own head, not against time.** A
  changed, removed or reordered entry breaks the chain, and entries removed from the end no longer
  match the signed `ledger.head`. Every write checks both first and refuses to extend a ledger
  that does not verify, so a later `apply`, `refresh`, `void` or seal cannot sign over a cut.
  Restoring an earlier copy of both files together reads as an intact, shorter ledger, and
  anyone who can read `.key` can write valid entries.

## Not built yet

- **Watching boards other than Greenhouse, Lever and Ashby.** A careers page can be resolved one
  URL at a time from its `schema.org/JobPosting` data, but not watched for new postings: listing
  pages rarely carry that data, which search engines read from each posting's own page. Workday
  forbids automated access. Checked 2026-09-22 and not read: SmartRecruiters' and Recruitee's
  posting APIs, whose `robots.txt` disallows every agent (SmartRecruiters allows only LinkedIn's
  crawler), and Workable's job-widget endpoint, which did not return JSON to a plain client.
  Aggregator APIs are not read.
- **Research about an employer.** A cover letter may say about the company only what the posting
  says.
- **A browser interface for all of it.** The receipts page shows one built resume beside its facts;
  everything else runs from the terminal or a Claude Code session. A local dashboard
  that captures the posting being viewed and lists the files ready to submit is not built.
- **Discovery from job-alert emails.** Alert emails that LinkedIn or Handshake send to the
  candidate's own mailbox, resolved to the employer's own posting where possible, are not read.
  Reading those sites' pages stays a non-goal (below).

## Explicit non-goals

- No automated submission to any platform, and no browser automation that clicks submit. Every major
  application platform either requires the employer's own credentials to post an application or
  forbids automation. `callback apply` builds a packet and the candidate submits it.
- No scraping of job boards whose terms forbid it (LinkedIn, Indeed, Handshake, Workday,
  Glassdoor), no evasion of anti-bot measures, and no credential storage.
- No attempt to evade or test against AI-generated-text detectors.
- No claim of compatibility with any named applicant-tracking system. The parseability check
  proves a document is structurally unambiguous to a naive extractor, nothing more.
- No at-rest encryption of locally stored data. Files are `0600` and directories `0700` under
  `$CALLBACK_HOME`.

## Known constraints

- **The finished resume leaves the data folder.** `callback copy` writes the PDF and its report, on request, beside the
  resume you imported or in the folder you name. They are ordinary files there, with that folder's permissions, and
  `callback delete-all` doesn't remove them.

- The sensitive-attribute screen on fact storage is a heuristic refusal of self-attributed protected
  attributes (for example "I am married", "Date of birth: ..."), not a general PII classifier. It may
  refuse legitimate text that happens to match; rephrase the fact rather than bypass the check.
- **A summary's first word may be a name nothing backs.** A capital there says nothing, so the check
  goes by two short lists: it refuses well-known employers and schools, names your other facts give, and
  words spelled like a name (`LinkedIn`, `eBay`, `x.AI`), and it passes common opening words. Each part of a
  hyphened word is judged by itself (`ex-Google`). Any other capitalised word is named in the report for
  you to look at, and so is a well-known name in small letters (`google`); a lesser-known one in small
  letters is not. A bullet's first word is not checked at all.
- **A name that starts with a small letter is checked only as a summary's first word.** Anywhere else,
  "worked with eBay" passes with no fact behind it.
- **A name that could be an amount passes in two spellings only.** With a cited fact that lists `3M`, a line may say
  "3M's", or the name with a company word right after it: "3M Company", "3M Co." or "3M Corporation". Anywhere else, "at
  3M" and "3M engineer" included, it is refused as a quantity, and the message says what to write instead: "3M Company"
  where a fact gives it as an employer, otherwise the line without the digits or the name. A currency sign or a hyphen
  beside it makes it an amount, but "usd 3M Company" and "$(3M Company)" pass. The same
  goes for `2K`, `10x`, `5GHz` and any other digits with letters joined to them, unless the letters follow a hyphen and
  open with a capital, or are three or more in capitals and small letters, and are no measure the program knows. A
  listed name that is a number and separate words, such as `5 Guys`, `10x Genomics` or `12 People`, never excuses its
  number. `7-Eleven`, `23andMe`, `1Password`, `8-K` and `AT&T` can't be amounts and pass anywhere, spelled as the fact
  spells them. A listed name with an ampersand and a digit (`R&D 100`) counts only where the fact's text holds it too. A
  listed word that joins a number to a common noun (`500-Bed`, `6-Figure`, `100Clients`) looks like `7-Eleven` and
  passes, so don't list one.
- **The first-person note goes by a few forms.** The report points out I, me, my and myself. After a capitalised word
  an I may be a numeral ("Calculus I"), so there it counts only where a line opens as in "In Python I wrote" or "At
  Google I built". Missed: "a tool in Python I wrote", "I Dockerized", "I, with 2 others", "My Python tool", "My"
  after a full stop, and we, our and mine. After a course that comes in numbered parts ("In Calculus I graded ...") or
  another word ending like one ("In Logistics I ran ...") nothing is said, though the line may mean the person.
  Pointed out for nothing: such a course or another numbered name the program doesn't know ("In Data Structures I held
  ...", "In EPA Region I ..."), some numerals after a small letter ("collagen I in", "chapter I essays") and a few
  names ("my.cnf"). It is a warning and refuses nothing.
- **Only the skill's instructions keep Claude from raising your page limit.** A resume document can't change it, but the
  `page_limit` tool can, and no program asks you first. `callback profile` shows the limit.
- **A resume's summary may join facts from different jobs.** A bullet may cite only its own entry's
  facts; a sentence of the summary stands under no entry and may cite any confirmed fact, so a figure
  from one job beside the name of another is not refused.
- Section titles come from a fixed list, and a cover letter's courtesy sentences from a short fixed
  set. An unusual but legitimate title or sentence is refused rather than guessed about.
