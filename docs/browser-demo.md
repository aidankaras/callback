# The browser demo

The [receipts page](receipts.md) for anyone to try, with nothing installed: the made-up Dana Vex's
resume, each line beside its fact, and the real check answering when a word is changed. It is a
folder of files that any static host can serve. Nothing typed on it is sent anywhere.

## Build it and look at it

```
uv run --locked python browser-demo/build.py --serve
```

This makes `outputs/browser-demo/`, which git ignores, and prints an address on your computer to
open. The first time it downloads the release of [Pyodide](https://pyodide.org), Python for the
browser (337 MB, kept in `outputs/`), and uses it only if it has the checksum written in the script.
Without `--serve` it only builds. An existing folder is never written over: delete it first, or
name another with `--out`.

## Put it on a host

Upload the folder as it is, at the top of a site or below it. The host has to use HTTPS and send
`.js` and `.mjs` as `text/javascript`; most do. If it also compresses `.wasm`, the first visit is
9 MB in place of 17. Opening `index.html` from disk does not work, because browsers start no worker
from there.

## What is in it

- **The page** is the one `callback receipts` serves, from the same HTML, style and script
  (`core/receipts/`). Only who answers a check differs: there a server, here a worker in the page.
- **The check** is this repository's own Python, unchanged. The resume's marks come from a real build
  of the worked example, and the note on its first line is a saved answer of Claude Opus 5.6. Claude
  does not run on the page. A few sentences are the demo's own, since nobody there has a draft or a
  Claude to give it to: it says "Dana's fact" for "your fact", and leaves out the advice to have a
  number recorded.
- **Nothing leaves it.** The page carries a content policy that lets it and its worker reach the
  folder's own address and no other.
- **Licenses** of everything in the folder are in `licenses/`, listed in `licenses/index.txt`: the
  runtime, what is built into it, the packages, and the Rust code compiled into one of them. The build
  stops when a package brings Rust code whose notice is missing.

What was measured, and how to measure it again: [browser-demo/NOTES.md](../browser-demo/NOTES.md).
