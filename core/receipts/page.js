// The receipts page's script. It draws what the server sent and asks the server to check a
// new wording. It judges nothing: every state, mark and sentence about a fact comes from
// Python. When it gets no answer it says "not checked", and never keeps an older state
// beside a wording that state was not about.
// Resume and fact text is only ever set as text (`textContent`), never as markup.
//
// Who answers a check can be swapped, and with it the few sentences that are only true of a
// person's own resume on their own computer: a script that ran before this one may
// set `window.receiptsChecker`. The browser demo does (browser-demo/checker.js), to ask the same
// Python in a worker. It holds
//   ask(line, text)  a promise of what the server would send: { line, changed }
//   status()         what to say while it can't answer yet, or no longer can; "" when it can
//   ready            a promise that is kept once it can, with a sentence to say so, or broken
//                    if it never will, with what to say above the resume
//   gone             what to say of a wording that got no answer
//   asBuilt(line)    what to say of a line put back as it was built; "" for the usual sentence
//   since            what stands before the reasons a line came with, in place of "As built:"
//   back             the words on the button that puts a line back
//   whose            whose facts these are, in place of "Your"
//   listed           the title and the sentence over the list of new wordings
(function () {
  "use strict";

  var data = JSON.parse(document.getElementById("data").textContent);
  var spread = document.querySelector(".spread");
  var sheet = document.querySelector(".sheet");
  var slip = document.getElementById("slip");
  var changes = document.getElementById("changes");
  var wide = window.matchMedia("(min-width: 75rem)");
  var checker = window.receiptsChecker || {
    ask: askServer,
    status: function () {
      return "";
    },
  };
  var whose = checker.whose || "Your";
  var listed = checker.listed || [
    "Your new wording",
    "Nothing in your draft has changed. To use a wording, copy it, give it to Claude or put it in the document in place of the line, and build again.",
  ];
  var GONE =
    checker.gone ||
    "The page has stopped answering, so this wording was not checked. It is still here to copy. Run callback receipts again to check it.";

  var chosen = null; // the button of the line whose slip is open
  var drawn = null; // { line, redraw } for the open slip, when its line can be reworded
  var now = {}; // line id -> the view of its new wording, checked or not
  var typed = {}; // line id -> the wording as typed
  var timers = {}; // line id -> the wait before its check is sent
  var asked = {}; // line id -> its newest check; an older answer is dropped
  var whole = {}; // which facts of the open slip are shown whole, by their place in it

  function el(tag, cls, text) {
    var made = document.createElement(tag);
    if (cls) made.className = cls;
    if (text !== undefined) made.textContent = text;
    return made;
  }

  function shape() {
    // A copy of a shape already on the page, so the drawing is written once, in the HTML.
    return document.querySelector(".key .shape").cloneNode(true);
  }

  function marked(parent, segments) {
    parent.textContent = "";
    segments.forEach(function (piece) {
      if (piece[1]) parent.appendChild(el("mark", piece[1], piece[0]));
      else parent.appendChild(document.createTextNode(piece[0]));
    });
  }

  function has(view, kind) {
    function inside(segments) {
      return segments.some(function (piece) {
        return piece[1] === kind;
      });
    }
    return (
      (view.segments && inside(view.segments)) ||
      view.facts.some(function (fact) {
        return inside(fact.segments);
      })
    );
  }

  function lineOf(button) {
    return button.hasAttribute("data-line") ? +button.getAttribute("data-line") : null;
  }

  function viewOf(button) {
    if (button.hasAttribute("data-head")) return data.heads[+button.getAttribute("data-head")];
    if (button.hasAttribute("data-part")) return data.parts[+button.getAttribute("data-part")];
    var id = lineOf(button);
    return now[id] || data.lines[id];
  }

  function unchecked(line, text) {
    // A wording nobody could check: no state, no marks, nothing said of its fact.
    var built = data.lines[line];
    return {
      id: line,
      where: built.where,
      text: text,
      state: "unchecked",
      word: "not checked",
      gloss: "",
      why: [],
      notes: [],
      named: [],
      unread: "",
      edited: true,
      segments: [[text, ""]],
      facts: built.facts.map(function (fact) {
        var whole = fact.segments
          .map(function (piece) {
            return piece[0];
          })
          .join("");
        return { segments: [[whole, ""]], more: fact.more };
      }),
    };
  }

  // --- the slip ---------------------------------------------------------------------

  function stateOf(view, box) {
    box.textContent = "";
    box.setAttribute("data-state", view.state);
    box.appendChild(shape());
    box.appendChild(el("span", "", view.word));
  }

  function beside(view, box) {
    // The fact, then the line, with what they share lit in both.
    box.textContent = "";
    if (view.facts.length) {
      box.appendChild(el("p", "label", whose + (view.facts.length > 1 ? " facts" : " fact")));
    }
    view.facts.forEach(function (fact, at) {
      var text = box.appendChild(el("p", "words fact"));
      text.id = "fact" + at;
      marked(text, fact.segments);
      if (fact.more.length) box.appendChild(el("p", "more", fact.more.join(" \u00b7 ")));
    });
    if (!view.segments) return;
    box.appendChild(el("p", "label gap", view.edited ? "The line, reworded" : "The line"));
    marked(box.appendChild(el("p", "words")), view.segments);
  }

  function reasons(built, slip) {
    // Why the line is marked as it was built, right under its state. This never changes while
    // the line is reworded, so nothing under it moves.
    var said = built.why.concat(
      built.notes || [],
      (built.named || []).map(function (one) {
        return one.said;
      })
    );
    said.forEach(function (one, at) {
      var line = slip.appendChild(el("p", "reason"));
      if (!at) {
        line.appendChild(el("b", "", checker.since || "As built:"));
        line.appendChild(document.createTextNode(" "));
      }
      line.appendChild(document.createTextNode(one));
    });
    if (built.hint) slip.appendChild(el("p", "hint", built.hint));
  }

  function under(view, box) {
    // What is said of a new wording, and the legend. It stands under the box to type in, so
    // that the box stays where it is while this grows and shrinks.
    box.textContent = "";
    if (view.gloss) box.appendChild(el("p", "", view.gloss));
    // Why it is refused stands right under the box to type in, and is not said twice.
    if (view.edited) {
      view.notes.forEach(function (one) {
        box.appendChild(el("p", "", one));
      });
    }
    if (view.unread) box.appendChild(el("p", "", view.unread));
    var legend = [];
    if (has(view, "same")) legend.push("Blue: same word.");
    if (has(view, "named")) legend.push("Dashed: the words Claude questioned.");
    if (has(view, "not")) legend.push("Wavy: what the check refused.");
    if (legend.length) box.appendChild(el("p", "legend", legend.join(" ")));
    box.hidden = !box.childNodes.length;
  }

  function tell(view, box) {
    // What the check says of the wording, and once what to do about a number it refused.
    box.textContent = view.said;
    if (view.hint) box.appendChild(el("span", "hint", " " + view.hint));
  }

  function fold() {
    // A very long fact is cut short, with a button that shows the rest and hides it again.
    // Which facts are shown whole is kept while the slip is open, whatever is typed.
    slip.querySelectorAll(".words.fact").forEach(function (fact, at) {
      var next = fact.nextElementSibling;
      if (next && next.classList.contains("fold")) return;
      if (fact.scrollHeight <= fact.clientHeight + 4) return;
      var more = el("button", "plainact fold");
      more.type = "button";
      more.id = "fold" + at;
      more.setAttribute("aria-controls", fact.id);
      function show() {
        fact.classList.toggle("whole", !!whole[at]);
        more.setAttribute("aria-expanded", whole[at] ? "true" : "false");
        more.textContent = whole[at] ? "Show less" : "Show the whole fact";
      }
      more.addEventListener("click", function () {
        whole[at] = !whole[at];
        show();
        // Opened, it grows downward and stays under the pointer.
        place(whole[at]);
      });
      show();
      fact.after(more);
    });
  }

  function open(button) {
    var before = button.getBoundingClientRect().top;
    if (chosen) chosen.setAttribute("aria-expanded", "false");
    chosen = button;
    drawn = null;
    whole = {};
    button.setAttribute("aria-expanded", "true");
    slip.style.top = "";
    var view = viewOf(button);
    var line = lineOf(button);

    slip.textContent = "";
    slip.setAttribute("aria-label", "Receipt for " + view.where);
    var top = slip.appendChild(el("div", "slip-top"));
    top.appendChild(el("h2", "", view.where));
    var close = top.appendChild(el("button", "plainact", "Close"));
    close.type = "button";
    close.addEventListener("click", shut);

    var stateBox = slip.appendChild(el("p", "state"));
    var reasonBox = slip.appendChild(el("div"));
    var besideBox = slip.appendChild(el("div", "sec"));
    stateOf(view, stateBox);
    beside(view, besideBox);
    reasons(line === null ? view : data.lines[line], reasonBox);

    var result = null;
    var copyIt = null;
    var undo = null;
    if (line !== null) {
      var edit = slip.appendChild(el("div", "sec"));
      var label = edit.appendChild(el("label", "label", "Change the wording"));
      label.htmlFor = "wording";
      var box = edit.appendChild(el("textarea"));
      box.id = "wording";
      box.rows = 2;
      box.spellcheck = true;
      box.value = typed[line] !== undefined ? typed[line] : data.lines[line].text;
      result = edit.appendChild(el("p", "changed"));
      result.setAttribute("role", "status");
      result.setAttribute("aria-live", "polite");
      var acts = edit.appendChild(el("div", "acts"));
      copyIt = acts.appendChild(el("button", "act", "Copy the new wording"));
      copyIt.type = "button";
      undo = acts.appendChild(el("button", "plainact", checker.back || "Back to the line as built"));
      undo.type = "button";
      if (view.edited) tell(view, result);
      else result.textContent = checker.status();
      undo.disabled = !view.edited;
      copyIt.disabled = !view.edited || !view.text;
      box.addEventListener("input", function () {
        typed[line] = box.value;
        window.clearTimeout(timers[line]);
        timers[line] = window.setTimeout(function () {
          check(line, box.value);
        }, 120);
      });
      copyIt.addEventListener("click", function () {
        copy(box.value, result);
      });
      undo.addEventListener("click", function () {
        box.value = data.lines[line].text;
        delete typed[line];
        window.clearTimeout(timers[line]);
        // Nothing to ask: this is the line the page came with.
        check(line, box.value);
        box.focus();
      });
    }

    var underBox = slip.appendChild(el("div", "sec under"));
    under(view, underBox);

    if (line !== null) {
      drawn = {
        line: line,
        result: result,
        redraw: function (view) {
          var focused = document.activeElement && document.activeElement.id;
          stateOf(view, stateBox);
          beside(view, besideBox);
          under(view, underBox);
          tell(view, result);
          // For a screen reader, which hears this and not the mark that changed beside it.
          result.appendChild(el("span", "vh", " The line is now marked " + view.word + "."));
          undo.disabled = !view.edited;
          copyIt.disabled = !view.edited || !view.text;
          fold();
          // A fold button is drawn anew with its fact; the focus it had goes to the new one.
          if (/^fold/.test(focused || "") && document.getElementById(focused)) {
            document.getElementById(focused).focus({ preventScroll: true });
          }
          place(true);
        },
      };
    }

    button.parentNode.after(slip);
    slip.hidden = false;
    spread.classList.add("open");
    fold();
    place();
    // The slip that was open above has gone, and this line with it: put the line back where
    // the reader's eye left it. Some browsers do this themselves; not all.
    var moved = button.getBoundingClientRect().top - before;
    if (moved) window.scrollBy(0, moved);
  }

  function shut() {
    if (!chosen) return;
    var button = chosen;
    chosen = null;
    drawn = null;
    button.setAttribute("aria-expanded", "false");
    slip.hidden = true;
    spread.classList.remove("open");
    place();
    button.focus();
  }

  function place(still) {
    // Wide, the slip stands beside its line, and stays on the screen when the line scrolls
    // away, so that the page never has an empty side. `still` keeps it where it is, for when
    // it is being typed in. The page is made long enough to hold it.
    if (!chosen || !wide.matches) {
      slip.style.top = "";
      spread.style.minHeight = "";
      return;
    }
    var line = chosen.parentNode.offsetTop;
    var tall = slip.offsetHeight;
    var top = parseFloat(slip.style.top);
    if (still !== true || isNaN(top)) {
      var from = spread.getBoundingClientRect().top;
      // Where the slip touches the window's upper and lower edge, 16 px in.
      var high = 16 - from;
      var low = window.innerHeight - 16 - tall - from;
      // One taller than the window stays put until its start or its end would leave it.
      top =
        high <= low
          ? Math.max(high, Math.min(line, low))
          : Math.max(low, Math.min(isNaN(top) ? line : top, high));
      // Never past the end of what stands beside it, which would make the page longer.
      var last = changes.hidden ? sheet : changes;
      top = Math.max(0, Math.min(top, Math.max(line, last.offsetTop + last.offsetHeight - tall)));
      slip.style.top = top + "px";
    }
    var hair = line - top + 16;
    slip.style.setProperty("--hair", hair + "px");
    slip.classList.toggle("apart", hair < 0 || hair > tall);
    spread.style.minHeight = top + tall + 40 + "px";
  }

  // --- checking a new wording ---------------------------------------------------------

  function check(line, text) {
    var mine = (asked[line] = (asked[line] || 0) + 1);
    if (text.trim().split(/\s+/).join(" ") === data.lines[line].text) {
      // The line as it was built is what the page came with, whether or not it still answers.
      settle(line, data.lines[line], "This is the line as it was built.");
      return;
    }
    if (Array.from(text).length > data.longest) {
      // Said here, and not cut short: a wording cut in silence would be judged as another.
      settle(line, unchecked(line, text), data.too_long);
      return;
    }
    // Not to be answered yet: said at once, so that no older state stands beside this wording.
    if (checker.status()) settle(line, unchecked(line, text), checker.status());
    checker
      .ask(line, text)
      .then(function (got) {
        if (mine !== asked[line]) return;
        if (got.stale) {
          banner(got.stale);
          settle(line, unchecked(line, text), got.stale);
        } else {
          settle(line, got.line, got.changed);
        }
      })
      .catch(function () {
        if (mine === asked[line]) settle(line, unchecked(line, text), GONE);
      });
  }

  function askServer(line, text) {
    return fetch("/check", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      cache: "no-store",
      body: JSON.stringify({ line: line, text: text }),
    }).then(function (answer) {
      if (answer.status === 409) {
        return answer.json().then(function (got) {
          return { stale: got.stale };
        });
      }
      if (!answer.ok) throw new Error("refused");
      return answer.json();
    });
  }

  function untouched(said) {
    // For the open line, while it stands as it was built: a reworded one has its own answer.
    if (drawn && !now[drawn.line]) drawn.result.textContent = said;
  }

  function banner(said) {
    // The notice a reload would show above the resume. It is read out where the wording was
    // typed, so it is no alert here.
    var box = document.querySelector(".stale");
    if (!box) {
      box = el("p", "stale");
      document.querySelector("h1").after(box);
    }
    box.textContent = said;
  }

  function settle(line, view, said) {
    view.said = (!view.edited && checker.asBuilt && checker.asBuilt(line)) || said;
    if (view.edited) now[line] = view;
    else delete now[line];
    onSheet(line, view);
    listChanges();
    if (drawn && drawn.line === line) drawn.redraw(view);
  }

  function onSheet(line, view) {
    // The resume shows the wording as it now stands, and its state.
    var button = document.getElementById("l" + line);
    var text = button.querySelector(".text");
    text.textContent = view.text;
    if (view.edited) {
      text.appendChild(document.createTextNode(" "));
      text.appendChild(el("span", "tag", "new wording"));
    }
    button.setAttribute("data-state", view.state);
    button.querySelector(".word").textContent = view.word;
  }

  function copy(text, say) {
    var back = document.activeElement;
    function done(ok) {
      say.textContent = ok ? "Copied." : "It could not be copied from here: select the wording and copy it yourself.";
      // Wherever the attempt left the focus, it goes back to the button that was pressed.
      if (back && back.focus) back.focus();
    }
    function byHand() {
      var holder = document.body.appendChild(el("textarea", "vh"));
      holder.value = text;
      holder.select();
      var ok = false;
      try {
        ok = document.execCommand("copy");
      } catch (error) {
        ok = false;
      }
      holder.remove();
      done(ok);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () {
        done(true);
      }, byHand);
    } else {
      byHand();
    }
  }

  // --- the new wordings, under the resume ----------------------------------------------

  function listChanges() {
    var ids = Object.keys(now)
      .filter(function (id) {
        return now[id].text.trim();
      })
      .sort(function (a, b) {
        return a - b;
      });
    changes.textContent = "";
    changes.hidden = !ids.length;
    if (!ids.length) return;
    var title = changes.appendChild(el("h2", "", listed[0]));
    title.id = "changes-title";
    changes.appendChild(el("p", "said", listed[1]));
    var said = changes.appendChild(el("p", "copied"));
    said.setAttribute("role", "status");
    var list = changes.appendChild(el("ul"));
    ids.forEach(function (id) {
      var view = now[id];
      var item = list.appendChild(el("li"));
      var state = item.appendChild(el("p", "state"));
      state.setAttribute("data-state", view.state);
      state.appendChild(shape());
      state.appendChild(el("span", "", view.where + ": " + view.word));
      item.appendChild(el("p", "words", view.text));
      var one = item.appendChild(el("button", "plainact", "Copy this wording"));
      one.type = "button";
      one.addEventListener("click", function () {
        copy(view.text, said);
      });
    });
    if (ids.length > 1) {
      var all = changes.appendChild(el("button", "act", "Copy all of them"));
      all.type = "button";
      all.addEventListener("click", function () {
        copy(
          ids
            .map(function (id) {
              return now[id].where + ": " + now[id].text;
            })
            .join("\n"),
          said
        );
      });
    }
  }

  // --- start ------------------------------------------------------------------------

  document.querySelectorAll(".line").forEach(function (button) {
    button.addEventListener("click", function () {
      if (chosen === button) shut();
      else open(button);
    });
  });
  document.querySelectorAll(".first a").forEach(function (link) {
    link.addEventListener("click", function (event) {
      var button = document.getElementById(link.getAttribute("href").slice(1));
      if (!button) return;
      event.preventDefault();
      open(button);
      button.focus();
      button.scrollIntoView({ block: "center" });
    });
  });
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && chosen) shut();
  });
  if (wide.addEventListener) wide.addEventListener("change", place);
  window.addEventListener("resize", function () {
    if (chosen) fold();
    place();
  });
  window.addEventListener("scroll", place, { passive: true });
  // The resume's own typeface moves every line a little when it arrives.
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(place);

  // The first line that asks for a look is open from the start, so the page shows at once
  // what a receipt is. Focus stays where the browser put it.
  var first =
    document.querySelector('.line[data-state="refused"]') ||
    document.querySelector('.line[data-state="look"]') ||
    document.querySelector(".line[data-line]");
  if (first) open(first);
  if (checker.ready) {
    checker.ready.then(untouched, function (error) {
      banner(error.message);
      untouched(checker.status());
    });
  }
})();
