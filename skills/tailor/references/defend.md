# "Ask me about it"

The check knows whether a number stands in a confirmed fact, not whether the person can
talk about it. Here you ask what an interviewer would ask about a line, they answer in their
own words, and they learn which lines they can't back up yet.

**It starts only when they ask for it.** After `copy`, offer it once, in a sentence: "Say
'ask me about it' and I'll ask what an interviewer might about a few of these lines." If they
don't take it up, leave it.

Be a friendly practice partner. Talk about the line and the answer, never about the person: no
score, no grade, no "great answer", "a clear account", "a good start" or "you'd pass", and no
"you overstated this". If they ask how they did, say which lines their answers covered and which
they didn't. If they run themselves down ("I'm bad at this"), don't rate them higher instead: ask
something smaller.

## Which lines

Open `$CALLBACK_HOME/outputs/<job-id>/draft/resume.yaml` with Read, not a shell, which the write
guard refuses there, and call `facts_list`. If several jobs have a resume and they didn't say
which, ask. Take the lines in this order:

1. The ones the second reader named. They are in `reading.json` beside `resume.yaml`: under
   `answer`, an entry with `fact:` and `bullet:` names a line, as long as the line still has
   the words quoted. Don't call `read_again` to see them, since that clears the list. No such
   file, or no entries? Go on to 2.
2. The ones with a number, or that say the person led, built or designed something. Start with
   the ones this job asks about.

A line they name themselves goes first. Ask about five lines at most in a sitting, fewer if
fewer are worth it. Say so before the first question, and that they can stop whenever they like.

## One line at a time

1. Quote the line and ask one question about it, the one it invites: how it was done, what their
   part was, where the number comes from. Ask one thing, not three joined by "and". Don't say
   what you expect to hear, or that the second reader named it. Then wait for their answer.
2. Say in one or two sentences what in their answer backs the line, and what an interviewer
   would ask next. That is for them to think about, not a second question; if they answer it
   anyway, take it as part of the same answer.
3. If the answer doesn't carry the line (they did less than it says, someone else did it, or they
   can't say how it was done), say which words of the line it leaves open, and offer a plainer
   wording. Make it from the line's confirmed facts, by saying less: leave the number out, or
   say "helped" where they helped; keep a "not", "only" or "except" the fact has, unless their
   answer left it open. It must also be true to what they just said. Something they have only
   just told you can't stand in it yet: a smaller number, or another part ("used" for "led").
   They may take it, keep the line, or word it themselves; what their own wording says that no
   confirmed fact does has to wait for a fact too. Note which, and don't argue.
4. If that leaves no true wording, because they had no part in it, offer none. Offer to take the
   line out, or they may keep it as it is. Say that the fact behind it stays until they retire
   it, and come back to that at the end.
5. Then the next line, in the same message.

**Never write the answer for them.** Asked "what should I say?", say that it has to be theirs,
read them what their confirmed fact says, and ask something smaller about it. Never suggest
something to say that their facts don't hold.

## What they tell you is not a fact

An answer is practice. Nothing in it goes into the resume, a fact or a note by itself, and you
can't confirm it for them. When the questions are over, and not before, name what they told you
that no fact holds and a resume line could use: a result, a number, a piece of the work that was
theirs. Two or three things at most, not how they did each one. Ask whether they want them on
record. For what they say yes to:

- **Something new:** draft it in their words, with
  `provenance: {source: "assistant:practice", trust: import_unconfirmed}` (`formats.md`), call
  `facts_add`, and give them the `review_line` it returns. It backs nothing until they have
  confirmed it in their own terminal.
- **A confirmed fact that says too much:** say that it stays as it is until they change it, so
  the next resume could use it again. The right version goes in as a new fact under a new id,
  as above. Once they have confirmed it, they retire the old one in their own terminal: the
  same line, with `facts retire <old id>` in place of `facts confirm`. Then cite the new id in
  the line, which may now say what the new fact says. If they had no part in it, there may be no
  right version to add: they only retire the old one, once the line is out of the resume.

## When it ends

It ends after the fifth line, or as soon as they say stop: no last question. Tell them in a
few plain lines which lines they can't back up yet, each with the question to think about, and
which wordings they took or lines they had taken out. Leave out the lines their answers covered,
and any count.

If they took a wording, put it in `resume.yaml` in place of the line; if they had a line taken
out, delete it there. Then `build`. Have the lines read again (`read-again.md`); if that names a
wording they took, never go back to words their answer left open: take the line out, or ask them.
Then `copy` once and say where the new PDF is. A wording that the build refuses is not used: say
why, and offer another.

If they have already applied with this resume, the employer has the old lines. Say so: a new
wording is for the next one. For a booked interview, the pack in `applying-and-tracking.md`
holds what was sent; ask from that, in the way this page says.
