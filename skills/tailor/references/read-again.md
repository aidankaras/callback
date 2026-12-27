# Lines to read again

The gates can't see "helped build" turned into "built". You wrote the lines, so you
don't judge them either: a fresh subagent reads each one beside its facts, once your
own edits are done and before the first `copy`.

1. Call `read_again` with the job id (`callback read-again <job-id>`). It returns
   `prompt` and `asked_id`.
2. Start one new subagent, `general-purpose` and never a fork: it must not know this
   conversation. Its whole prompt is the returned `prompt`, word for word: no
   greeting, no summary, nothing about the user or the posting. Run it on
   Opus: set the subagent's `model` to `opus`, whatever this session runs on. Only if
   the user has no Opus, run it on `sonnet`, and tell the user that Sonnet read them.
   In a made-up set Sonnet found nearly every line that claims more than the person did,
   but it mostly missed another line, outside that set and asked among five faithful
   ones, that Opus names every time.
3. Call `read_again` again with its reply, word for word, as `answer`, and the
   `asked_id` that came with the prompt it answered, and as `model` the one it ran on:
   the report names it. Leave `model` out only if you don't know. Don't add, drop or
   correct a line.
   (On the command line: write the reply to a file under `inbox/` and pass it with
   `--answer <file> --asked-id <id> --model <model>`.)
4. For each line it names, compare the two quotes. Where the line says more than the
   fact, or something else, go back to the fact's own words. If you changed any line,
   `build`. If that build fails and you can't fix it, call `put_back`
   (`callback build --last-passed --job <job-id>`): it returns to the last version that
   passed, the critic's edits included, and builds it. After the last build do steps 1
   to 3 once more: a new build has no reading. Not a third time. What is still listed
   stays in the report, for the user to judge.

No subagent, or no usable answer? Go on to `copy`; the report says that the lines
weren't read. Never answer in the subagent's place.

## What to tell the user

- "Lines to read again" as the report has them, apart from what the program checked:
  each line with both quotes.
- Which model read them, when it wasn't Opus: another may miss more.
- With none: "nothing noticed; this can miss changes, so read the lines yourself".
- Each line you changed because of the list: what it said, and what it says now.

It is advice. Never call a line, or the resume, passed, verified or correct because
nothing was listed, and don't hold the copy back over it.
