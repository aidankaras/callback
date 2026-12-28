# What the browser demo was measured to do

[docs/browser-demo.md](../docs/browser-demo.md) says how to build and serve it. These numbers are from
one Windows laptop on 2026-12-27, with [Pyodide](https://pyodide.org) 314.0.8 (Python 3.14.2).

**Same answers as Python here.** The questions the test suite asks the check were asked again in
the page: 15,252 different ones, over 3,014 wordings. Verdict, findings and everything the page is
sent were compared with Python 3.12.16: 0 differences in Chromium 159, Firefox 159 and WebKit 27.2.
With two answers falsified, the comparison finds both.

One gap is known. Python 3.14 knows the letters that are new in Unicode 16 and 3.12 doesn't, so a
line that is nothing but such a letter is refused as empty here and backed there.

| | Chromium | Firefox | WebKit |
|---|---|---|---|
| Resume on screen, first visit | 0.1 s | 0.1 s | 0.1 s |
| First answer, first visit (middle of 3) | 2.7 s | 3.3 s | 2.8 s |
| First answer, later visit (middle of 3) | 2.3 s | 3.1 s | 3.0 s |
| First answer, first visit at 4 Mbit/s (1 load) | 24 s | 24 s | 24 s |

All but the last row are without network delay: the files came from the same machine. One check
takes about 3 ms. WebKit is Playwright's build for Windows, not Safari itself, and no phone was tried;
a phone will be slower.

**Weight.** 9.3 MB to load with gzip, in 19 requests, all to the folder's own address. On disk 16.9 MB.

**Nothing leaves.** With a plain host that sends no policy, the page and its worker each tried to
reach a second address that answers anyone. In all three browsers the attempt failed and the
address heard nothing. The worker is started from a blob for this: only then does the page's own
policy hold for it.

**One stand-in.** The receipts view imports the PDF gates for their names, and Pyodide has no
pdfplumber, pypdf or typst. `line.py` gives those names an empty module that fails when used. Checking
a line never uses it.

**A checker that reads the page while it loads** finds words that are gone a moment later, since "still
loading" becomes "has loaded". To hold the page still, copy the folder and put one line in the
copy's `worker.js`: `postMessage({ ready: true });` for a page that has loaded, or
`onmessage = () => {};` for one that is still loading.

To measure again, `record_pairs.py` and `measure.mjs` each say at the top how to run them.
