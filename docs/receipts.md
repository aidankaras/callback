# The receipts page

`callback receipts <job>` opens one page in your browser: the resume as it was last built, with
every line marked, and the fact a line rests on set beside it when you choose the line. You can
reword a line there and see what the check says as you type.

In Claude Code you don't type the command. After the resume is copied to your folder, Claude
offers the page; say yes and it opens.

```
callback receipts acme-ml-intern
```

It needs a build of that job (`callback build`). If the document or your facts have changed since,
it says so and asks you to build again: it shows what was built, not something newer. A page left
open keeps showing the build it was opened on. Once you have built again or changed a fact, it says
so when you next edit a line or reload, and stops checking; run the command again for a new page.

## What the marks mean

Each line carries its state as a word, a shape and a colour.

| Mark | Word | What it says |
|---|---|---|
| a disc, the resume's own bullet | backed | The check accepts its numbers, dates, tools and names. Its meaning is not checked. |
| a ring | look at this | Claude questioned its meaning, or the build left a note. |
| a cross | refused | The check could not match something in it to your fact, or the build refused its wording. |
| a dash | not checked | A wording you typed that the page could not check, because it had stopped, the build had changed, or the wording was longer than 2,000 characters. |

**Backed is about numbers, dates, tools and names, never about the meaning.** Take the fact "Helped
with the migration of 14 reporting jobs, moving 5 of them myself" and the line "Migrated 14
reporting jobs". The program matches 14 to the fact and marks the line backed. It cannot see that
"helped with" became "migrated". The second reader often can, and then the line is marked look at
this, with the words it questioned in both. That list can be wrong and it can miss a line
([limitations.md](limitations.md)), so a backed line is still yours to read. Above the resume the
page says which model read the lines when it was not Opus, or that nobody did: a page without a
questioned line means less then.

There is no count of lines and no percentage on the page. A resume with every line backed
is one where the program found nothing to refuse, and that is all it is.

The contact line, each heading (employer, title, place, dates) and the list of skills carry a
mark too. They are compared with your facts when the resume is built, and choosing one shows
the fact and, if the build refused it, why. They can't be reworded on the page. A failure of the
build that belongs to no line is listed above the resume, and so is a check that could not run or
that the build's report leaves out.

What the build recorded decides. The page asks the line check again, and that can add a refusal but
never take one away, so nothing on it looks better than the build's report says.

## Choosing a line

Choose a line with the mouse, or reach it with Tab and press Enter. Its fact appears beside it, or
under it in a narrow window:

- why the line was marked when it was built, if it was, in plain words;
- the fact, with every word and number the line also has lit in blue and underlined;
- under the fact, its figures and the names it lists, since a tool counts only when the fact lists
  it as used;
- the line, with the same words lit, anything the check refused under a wavy line, and the words
  Claude questioned under a dashed one, in the fact as well.

Lit words are a reading aid: the same word stands in both. They don't decide a line's state, and an
unlit word may still be in the other in another form.

## Changing a word

Type in the box under the line. The new wording is checked as you type, by the same function
`callback build` runs on each line. The page then says what that check did, and nothing about your
fact, which stands beside the line for you to read:

- "The check accepted 14 before. It could not match 40 to your fact." when you put 40 where the line
  had 14. What it accepts in the line as it now stands is said in the present: "The check accepts 5."
  A word is named whole, as the line writes it, such as 24/7 or 30 percentage points. When the check
  doesn't say which of two numbers it means, neither is named;
- a refused number comes with a hint. For a figure: "If the figure is written in your fact, tell
  Claude to record it." For a name with digits, such as 7-Eleven, S&P 500 or Form 4: "If the name is
  written in your fact, tell Claude to list it." Either way Claude adds the fact again with the figure
  or the name, and you confirm it. The page tells the two apart by how they are written, so it can
  take one for the other. "Could not match" is not "isn't there": a fact may say 24/7 or twelve and hold no
  such figure, and a tool counts only when the fact lists it as used;
- "The check accepts 30%." means that much and no more. The check also accepts a rounding, a number
  worked out from the fact's figures, a year within its dates and a tool under another name, so
  compare the two yourself;
- "The check finds nothing new. Whether it says what your fact says is for you to judge." when
  you changed other words. Turning "Migrated" into "Led the migration of" gets this answer: the
  program has nothing to say about it, in either direction.

A line Claude questioned keeps that note until you reword it. Then the page says that nobody has
read the new wording, and the line stays marked look at this. So does a line that the build refused
for its style or its place, since only a build can say whether the new wording passes. Layout and
style are checked only when the resume is built, so a new wording has not been through those either.

## The page changes nothing

It never writes to your draft or to your facts, and it keeps nothing: close the tab and your
wordings are gone. To use one, press "Copy the new wording", then give it to Claude or put it in
the document in place of the line, and build again. The build is what checks the whole page and
makes the PDF. Your new wordings are also listed together under the resume.

## Where it runs

- **On your computer only.** It listens on `127.0.0.1` and answers no other name.
- **For one browser.** The link holds a token that works once. Opened a second time, or copied
  somewhere else, it is refused; run the command again for a new one. Open it from the terminal
  or paste it into the address bar: followed from a page on another website, it is spent and
  then refused.
- **It reaches no other address.** The page carries its own style and script and takes its
  typeface from the same place. Nothing on it is loaded from the internet, and no part of your
  resume is sent anywhere.
- **Your text stays text.** A line or a fact that holds markup is shown as the characters it is.
- **It ends.** Press Ctrl-C in the terminal that started it. Left alone, it stops by itself after
  an hour without use; started by Claude, it also stops when that session ends. A wording typed
  after that is marked not checked, and can still be copied.

`--no-open` prints the link and leaves the browser alone.

## What it doesn't do

- It doesn't check meaning, and a new wording has not been read by anyone.
- The check it runs doesn't compare currencies, and a figure saved without a unit backs a count and a
  percentage alike. A wording that passes in that way is accepted without a word about it.
- It doesn't check a new wording's length on the page, its stock phrases, or the skills line:
  build for that.
- It shows one build. After you build again, run it again.
