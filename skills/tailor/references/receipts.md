# The receipts page

After `copy`, offer it once, in a sentence: a page on their own computer that shows
each line of the resume beside the fact it cites, where they can reword a line and
see it checked again as they type. Open it only if they want it.

1. Call `receipts` with the job id (`callback receipts <job-id>`). It serves the last
   build and opens the page in their browser. If `opened` is false, give them `url`:
   it works once, so don't open it yourself.
2. Say what the three marks mean, in these words. **Backed**: the check accepts the
   line's numbers, dates, tools and names against its fact, never the meaning, which
   nothing checks. **Look at this**: the subagent questioned the line's meaning, or the
   build left a note on it. **Refused**: the check could not match something in the line
   to its fact, or the build refused its wording.
3. The page writes nothing: not the draft, not a fact. When they bring a wording back,
   put it in the document in place of the line, `build`, and have the lines read again
   (`read-again.md`): a wording they typed has been read by nobody. Then `copy`.
4. The page tells them to ask you to record a number that the check could not match, or
   a name it belongs to (7-Eleven, S&P 500, Form 4), if the fact's text has it. The page
   doesn't say which of the two it is: read the fact and judge. If it is there, a
   confirmed fact is still never edited: add it again under a new id, with a figure in
   `numbers` and a name in `entities`, spelled as the text spells it; never a name's
   digits in `numbers` (`formats.md`). They confirm the new one and retire the old one
   in their own terminal; then cite the new id and `build`. If it isn't there, say so
   and change the line.

A line the page shows as backed is not one you may call true or checked for meaning.
It stops after an hour without use, or when the session ends; a second call for the
same job replaces the first page.
