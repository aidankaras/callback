// The browser demo's own part of the page. It runs before core/receipts/page.js and tells it whom
// to ask: the same Python as on a person's own computer, in a worker of this page.
(function () {
  "use strict";

  var LOADING =
    "The check is still loading (about 9 MB). You can type already: the answer comes by itself.";
  var GONE =
    "The check could not load in this browser, so other words can't be checked here. The resume and its facts can still be read.";

  var UNANSWERED =
    "This wording was not checked: the check did not load, or did not answer. It is still here to copy.";

  // An answer takes a few milliseconds. After this long none is coming.
  var PATIENCE = 10000;

  var box = document.querySelector(".try");
  var status = LOADING;
  var waiting = {}; // the number of a question -> who waits for its answer
  var asked = 0;
  var worker;
  var kept;
  var broken;
  var ready = new Promise(function (keep, fail) {
    kept = keep;
    broken = fail;
  });
  // The page's own script listens to it, a moment later.
  ready.catch(function () {});

  function lost(why) {
    if (status === GONE) return;
    console.warn("callback: " + why);
    status = GONE;
    box.hidden = true;
    broken(new Error(GONE));
    Object.keys(waiting).forEach(function (id) {
      waiting[id].fail(new Error(why));
    });
    waiting = {};
  }

  function wait(id) {
    // So that a wording never stands for good beside the state of an older one.
    window.setTimeout(function () {
      var one = waiting[id];
      delete waiting[id];
      if (one) one.fail(new Error("no answer"));
    }, PATIENCE);
  }

  try {
    // Started from a blob, the worker is held by this page's content policy, which lets it
    // reach this folder's address and no other. Started from its own file it would be held only
    // by a policy the host sends with that file, and a plain static host sends none.
    var from = JSON.stringify(new URL("worker.js", document.baseURI).href);
    var start = new Blob(["import " + from + ";"], { type: "text/javascript" });
    worker = new Worker(URL.createObjectURL(start), { type: "module" });
    worker.onmessage = function (event) {
      var said = event.data;
      if (said.ready) {
        status = "";
        Object.keys(waiting).forEach(wait);
        kept("The check has loaded. Change a word to see what it says.");
      } else if (said.id) {
        var one = waiting[said.id];
        delete waiting[said.id];
        if (one && said.answer) one.keep(said.answer);
        else if (one) one.fail(new Error(said.failed));
      } else {
        lost(said.failed);
      }
    };
    worker.onerror = function (event) {
      lost(event.message || "the worker did not start");
    };
  } catch (error) {
    lost(String(error));
  }

  window.receiptsChecker = {
    ask: function (line, text) {
      return new Promise(function (keep, fail) {
        if (status === GONE) {
          fail(new Error(UNANSWERED));
          return;
        }
        asked += 1;
        waiting[asked] = { keep: keep, fail: fail };
        if (!status) wait(asked);
        worker.postMessage({ id: asked, line: line, text: text });
      });
    },
    status: function () {
      return status;
    },
    ready: ready,
    gone: UNANSWERED,
    asBuilt: function (line) {
      // Nothing here was ever built by the visitor, so no line is "as built".
      return String(line) === box.dataset.at
        ? box.dataset.back
        : "This is the line as it was first written.";
    },
    since: "As first written:",
    back: "Back to the first wording",
    whose: box.dataset.whose,
    listed: ["Wordings you tried", "They stay on this page."],
  };

  // --- what to try first ---------------------------------------------------------------

  function write(wording) {
    // Types the wording into the box under the line, as a person would.
    var button = document.querySelector('.line[data-line="' + wording.line + '"]');
    if (button.getAttribute("aria-expanded") !== "true") button.click();
    var typed = document.getElementById("wording");
    typed.value = wording.text;
    typed.dispatchEvent(new Event("input"));
    return typed;
  }

  function show(part) {
    // Scrolls no further than it takes to have the part on the screen, with room for the answer
    // that is about to stand in it.
    var at = part.getBoundingClientRect();
    var under = at.bottom + 88 - window.innerHeight;
    if (at.top < 0 || under > 0) window.scrollBy(0, Math.min(at.top - 16, under));
  }

  function offerAgain(button, edit) {
    // The next step once more, under the answer to this one, when the list has scrolled away.
    var step = button.closest("li").cloneNode(true);
    var again = document.createElement("div");
    again.className = "next";
    again.append.apply(again, step.childNodes);
    again.querySelector("button").addEventListener("click", function () {
      button.click();
      // This button is gone now; the line it was about keeps the focus.
      document.querySelector('.line[aria-expanded="true"]').focus({ preventScroll: true });
    });
    edit.appendChild(again);
    return again;
  }

  box.querySelectorAll("button").forEach(function (button, at, all) {
    button.addEventListener("click", function () {
      var typed = write({ line: box.dataset.at, text: button.dataset.text });
      var old = document.querySelector(".next");
      if (old) old.remove();
      var next = all[at + 1];
      if (next) {
        // There is something to change back now.
        next.disabled = false;
        show(typed.parentNode);
        if (next.closest("li").getBoundingClientRect().top < 0) {
          var again = offerAgain(next, typed.parentNode);
          show(typed.parentNode);
          // The keyboard goes where the reader's eye now is, and Tab goes on from there.
          again.querySelector("button").focus({ preventScroll: true });
        }
      } else {
        // The last step is about the note on the line, which stands at the top of the slip. The
        // line itself keeps the focus, and on a narrow screen it stands above the slip.
        var line = document.querySelector('.line[aria-expanded="true"]');
        var top = Math.min(
          line.getBoundingClientRect().top,
          document.getElementById("slip").getBoundingClientRect().top
        );
        if (top < 0) window.scrollBy(0, top - 16);
      }
    });
  });
})();
