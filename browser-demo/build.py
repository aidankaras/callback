"""Put the browser demo in one folder: the receipts page, the repository's own check, and Pyodide.

    uv run --locked python browser-demo/build.py            # into outputs/browser-demo
    uv run --locked python browser-demo/build.py --serve    # and open it on this computer

The page is `core.receipts.page`, with a made-up person. Dana Vex's facts are added, confirmed and
built here as in the worked example (`scripts/demo.py`), and the second reader's answer is the one
saved in `docs/example/`, which callback takes only for exactly these lines and facts. So every
mark on the page is a build's own.

The check is not rewritten for the browser. `core_files` follows the imports of
`core/receipts/view.py`, the module that answers the receipts page, and takes each file as it
stands in this checkout, with the data files of the packages it meets.

Pyodide runs them. It is taken from its own release, which is downloaded once (337 MB, of which
the page needs 16) and is used only if it has the checksum below. The folder needs no other site.
"""

from __future__ import annotations

import argparse
import ast
import base64
import hashlib
import importlib
import json
import re
import shutil
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from collections.abc import Mapping
from functools import partial
from html import escape
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(HERE)]

import line as shared  # noqa: E402  (after the line above, which says where these are)

from core.receipts import view  # noqa: E402
from core.receipts.page import FONTS, Place, render  # noqa: E402

START = "core.receipts.view"
PYODIDE = "314.0.8"
ARCHIVE = f"pyodide-{PYODIDE}.tar.bz2"
RELEASE = f"https://github.com/pyodide/pyodide/releases/download/{PYODIDE}/{ARCHIVE}"
SHA256 = "ce4ac9b450c22b1cee278ddda7c12ee5b83acb1f967d0675fff189be6739e574"
RUNTIME = ("pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip")
LOCK = "pyodide-lock.json"
# What `core` imports that Python doesn't bring, as Pyodide's list of packages names them.
PACKAGES = ("pydantic", "pyyaml")
# The notices of what is compiled into pydantic-core, taken from each one's own release.
RUST = "pydantic-core-rust.txt"
# Files that go beside the page as they are.
BESIDE = ("worker.js", "line.py")
OUT = ROOT / "outputs"  # git ignores it

README = "https://github.com/aidankaras/callback#readme"
# What the page may load: files of its own folder, and the scripts and style written in it. The
# worker is started from a blob, so this holds for it too (checker.js).
POLICY = (
    "default-src 'none'; script-src 'self' 'wasm-unsafe-eval' {scripts}; style-src {styles}; "
    "font-src 'self'; connect-src 'self'; worker-src 'self' blob:; base-uri 'none'; "
    "form-action 'none'"
)
# Two paragraphs: whose page this is, and what to do on it. `render` fills in the names in braces,
# and `page` the model's.
LEDE = (
    "callback has Claude write your resume for a job, then checks each line against facts you "
    "confirmed. {name} is made up, and nothing you type leaves this page. "
    '<a href="' + README + '">Use it with your own resume</a>.'
    '</p><p class="lede">'
    "{standing} Its note is a saved answer of MODEL; Claude does not run here. Choose a line to "
    "see its fact, or try other words."
)
FOOT = (
    "The check is callback's own Python code, unchanged, running in this page. "
    '<a href="licenses/index.txt">What the page is made of, and its licenses</a>'
)
# What the receipts page says, and what is true of a made-up person instead. Each stands on the
# page once; where the person's facts are named, `line.theirs` does the rest.
QUESTIONED = "Claude questioned this:"
KINDS = ("lines", "heads", "parts")
READ = "Claude Opus read each line beside its fact."
SAID = (
    (
        "could not match something in it to your fact,",
        "could not match something in it to {} fact,",
    ),
    ("against the facts you confirmed, and", "against {} confirmed facts, and"),
)
# With no script nothing on the page can be tried, so nothing is offered.
UNTRIED = "<noscript><style>.try { display: none; }</style></noscript>"

# --- the check ----------------------------------------------------------------------------


def _file(module: str) -> Path | None:
    """The file that `module` is, or `None` when it is no module of this repository."""
    path = ROOT.joinpath(*module.split("."))
    for file in (path.with_suffix(".py"), path / "__init__.py"):
        if file.is_file():
            return file
    return None


def core_files(start: str = START) -> list[Path]:
    """Every file of `core` that importing `start` runs, and the data files beside a package."""
    waiting, modules = [start], set[str]()
    files: set[Path] = set()
    while waiting:
        module = waiting.pop()
        if module in modules or module.split(".")[0] != "core":
            continue
        modules.add(module)
        file = _file(module)
        if file is None:
            continue  # a name taken from a module, not a module
        files.add(file)
        if "." in module:
            waiting.append(module.rpartition(".")[0])
        if file.name == "__init__.py":
            files.update(p for p in file.parent.iterdir() if p.is_file() and p.suffix != ".pyc")
            files -= {p for p in file.parent.glob("*.py") if p != file and not _met(p, modules)}
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                waiting += [name.name for name in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                waiting += [node.module, *(f"{node.module}.{name.name}" for name in node.names)]
    return sorted(files)


def _met(file: Path, modules: set[str]) -> bool:
    return ".".join(file.relative_to(ROOT).with_suffix("").parts) in modules


def write_core(to: Path) -> list[Path]:
    """`core_files`, byte for byte, as one zip: one request in place of forty."""
    files = core_files()
    with zipfile.ZipFile(to, "w", zipfile.ZIP_DEFLATED) as packed:
        for file in files:
            # A fixed date, so that the same files give the same zip.
            entry = zipfile.ZipInfo(file.relative_to(ROOT).as_posix(), (1980, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            packed.writestr(entry, file.read_bytes())
    return files


# --- the page -----------------------------------------------------------------------------


def dana() -> tuple[view.Built, dict[str, Any], str]:
    """The worked example's second draft, built and read again as `scripts/demo.py` does it;
    what the receipts page shows of it; and the model whose saved answer is on it."""
    example = importlib.import_module("demo")
    scratch = Path(tempfile.mkdtemp(prefix="callback-browser-demo-")).resolve()
    try:
        with example.data_home(scratch / "home"):
            example.review(scratch)
            draft, document = example.DRAFT.read_text(encoding="utf-8"), scratch / "resume.yaml"
            kept = "\n".join(x for x in draft.splitlines() if "Kubernetes" not in x) + "\n"
            document.write_text(kept, encoding="utf-8")
            code, _, out = example.build(scratch, document)
            if code != 0:
                raise SystemExit(f"the worked example was refused:\n{out}")
            example.reading(scratch, "second draft", None)
            built = view.load(example.JOB)
            saved = json.loads(example.ANSWERS.read_text(encoding="utf-8"))
            return built, view.page_data(built), model_name(saved["second draft"]["model"])
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def model_name(model: str) -> str:
    """`claude-opus-5-6` as a person writes it."""
    match = re.fullmatch(r"claude-([a-z]+)-(\d+)-(\d+)", model)
    if match is None:
        raise SystemExit(f"which model is {model!r}?")
    return f"Claude {match[1].title()} {match[2]}.{match[3]}"


def tries(at: int, text: str, whose: str) -> str:
    """The two things to try on line `at`: a number the check refuses, and then the line as it
    stands, which says more than its fact in words the check doesn't compare. The second waits
    for the first. Beside them, for `checker.js`: whose facts these are, and what to say once the
    line is back."""
    wrong = text.replace("14", "40")
    if wrong == text or not text.startswith("Migrated "):
        raise SystemExit(f"the example's line has changed, and what to try with it: {text!r}")
    back = (
        "The check refuses nothing here: it does not compare \u201cMigrated\u201d with "
        "\u201cHelped with\u201d. Claude's saved note does."
    )
    return (
        f'<section class="try" aria-labelledby="try" data-at="{at}" data-whose="{escape(whose)}" '
        f'data-back="{escape(back)}"><h2 id="try">Try this first</h2><ol><li>'
        f'<button type="button" class="act" data-text="{escape(wrong)}">Change 14 to 40</button>'
        "<span>The check can't match 40 to the fact, and refuses the line.</span></li><li>"
        f'<button type="button" class="act second" data-text="{escape(text)}" disabled>'
        "Change it back to 14</button><span>The check refuses nothing, though the fact says "
        "\u201cHelped with\u201d. Only Claude's saved note questions it.</span></li></ol></section>"
    )


def _hashes(tag: str, html: str) -> str:
    """The checksums by which the policy knows the scripts, or the style, written in the page."""
    return " ".join(
        f"'sha256-{base64.b64encode(hashlib.sha256(inside.encode()).digest()).decode()}'"
        for inside in re.findall(rf"<{tag}>(.*?)</{tag}>", html, re.DOTALL)
    )


def page(built: view.Built, data: Mapping[str, Any], model: str) -> str:
    """The receipts page of `built`, for a folder of files. `model` is who questioned a line."""
    whose = shared.whose(built.doc.identity.name)
    said = f"{model} questioned this, in a saved answer:"
    # Where the note itself stands, it says whose it is and that it was saved.
    lines = [
        {
            **one,
            "named": [{**n, "said": n["said"].replace(QUESTIONED, said)} for n in one["named"]],
        }
        for one in data["lines"]
    ]
    questioned = [one for one in lines if one["named"]]
    if len(questioned) != 1 or QUESTIONED in json.dumps(lines) or READ not in data["reading"]:
        raise SystemExit("the example has one line that Claude questioned, and its note says so")
    read = f"{model} read each line beside its fact, in a saved answer."
    views = {**data, "lines": lines}
    shown = {
        **data,
        **{kind: [shared.theirs(v, whose) for v in views[kind]] for kind in KINDS},
        "reading": data["reading"].replace(READ, read),
    }
    place = Place(
        title="Try callback: each line of a resume, beside its fact",
        lede=LEDE.replace("MODEL", model),
        foot=FOOT,
        fonts="font/",
        head="{policy}" + UNTRIED,
        under=tries(questioned[0]["id"], questioned[0]["text"], whose),
        style=(HERE / "demo.css").read_text(encoding="utf-8"),
        script=(HERE / "checker.js").read_text(encoding="utf-8"),
    )
    html = render(built.doc, shown, "", place).replace(' nonce=""', "")
    for yours, theirs in SAID:
        if html.count(yours) != 1:
            raise SystemExit(f"the receipts page no longer says {yours!r}")
        html = html.replace(yours, theirs.format(whose))
    policy = POLICY.format(scripts=_hashes("script", html), styles=_hashes("style", html))
    meta = f'<meta http-equiv="Content-Security-Policy" content="{policy}">'
    return html.replace("{policy}", meta, 1)


def write_page(out: Path) -> None:
    """Everything but the check's files and the runtime."""
    built, data, model = dana()
    (out / "index.html").write_text(page(built, data, model), encoding="utf-8", newline="\n")
    person = json.dumps(shared.packed(built), ensure_ascii=False)
    (out / "person.json").write_text(person, encoding="utf-8", newline="\n")
    for name in BESIDE:
        shutil.copyfile(HERE / name, out / name)
    (out / "font").mkdir()
    for name, font in FONTS.items():
        shutil.copyfile(font, out / "font" / name)
    shutil.copytree(HERE / "licenses", out / "licenses")
    shutil.copyfile(ROOT / "LICENSE", out / "licenses" / "callback.txt")
    font_license = FONTS["regular.otf"].with_name("OFL.txt")
    shutil.copyfile(font_license, out / "licenses" / "libertinus-serif.txt")


# --- the runtime --------------------------------------------------------------------------


def download(to: Path) -> Path:
    """Pyodide's release, fetched unless it is there already."""
    if not to.is_file():
        print(f"downloading {RELEASE} (337 MB) to {to}", flush=True)
        to.parent.mkdir(parents=True, exist_ok=True)
        part = to.with_name(f"{to.name}.part")
        with urllib.request.urlopen(RELEASE) as got, part.open("wb") as file:
            shutil.copyfileobj(got, file, 1 << 20)
        part.replace(to)
    return to


def unpack(archive: Path, to: Path, sha256: str = SHA256) -> None:
    """The runtime, and the packages in `PACKAGES` with what they need, out of the release."""
    with archive.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != sha256:
            raise SystemExit(f"{archive} is not Pyodide's release {PYODIDE}: delete it and retry")
    to.mkdir()
    wanted: dict[str, str] = {}  # a package's file, and its checksum in Pyodide's list
    left = {*RUNTIME, LOCK}
    # Read once from start to end, as it comes: going back in it would mean unpacking it again.
    with tarfile.open(archive, "r|bz2") as release:
        for entry in release:
            name = entry.name.rpartition("/")[2]
            if name not in left or (file := release.extractfile(entry)) is None:
                continue
            left.discard(name)
            content = file.read()
            if name == LOCK:
                lock = _only_needed(json.loads(content))
                content = json.dumps(lock).encode()
                wanted = {p["file_name"]: p["sha256"] for p in lock["packages"].values()}
                left |= set(wanted)
            elif name in wanted and hashlib.sha256(content).hexdigest() != wanted[name]:
                raise SystemExit(f"{name} is not the file Pyodide's list names")
            (to / name).write_bytes(content)
            if not left:
                break
    if left:
        raise SystemExit(f"the release has no {', '.join(sorted(left))} after its {LOCK}")


def _only_needed(lock: dict[str, Any]) -> dict[str, Any]:
    """Pyodide's list of packages, cut to `PACKAGES` and what they depend on."""
    waiting, needed = list(PACKAGES), dict[str, Any]()
    while waiting:
        name = waiting.pop().lower().replace("_", "-")
        if name not in needed:
            needed[name] = lock["packages"][name]
            waiting += needed[name]["depends"]
    return {**lock, "packages": dict(sorted(needed.items()))}


def rust_named(licenses: Path) -> set[str]:
    """The packages whose notices `RUST` holds: they stand between two lines of equals signs."""
    text = (licenses / RUST).read_text(encoding="utf-8")
    heads = re.findall(r"^={80}\n([^=]+?)\n={80}$", text, re.MULTILINE)
    return {name for head in heads for name in " ".join(head.split()).split(", ")}


def write_package_licenses(runtime: Path, to: Path) -> None:
    """Each package's own license, out of the package, under its name. A package compiled from
    Rust lists the packages inside it, and each of those must have its notice in `RUST`."""
    packages = json.loads((runtime / LOCK).read_text(encoding="utf-8"))["packages"]
    for name, package in packages.items():
        with zipfile.ZipFile(runtime / package["file_name"]) as wheel:
            texts = [n for n in wheel.namelist() if re.search(r"\.dist-info/licenses/[^/]+$", n)]
            if not texts:
                raise SystemExit(f"{package['file_name']} holds no license")
            (to / f"{name}.txt").write_bytes(b"\n\n".join(wheel.read(n) for n in texts))
            lists = [n for n in wheel.namelist() if n.endswith(".cyclonedx.json")]
            inside = {
                f"{part['name']} {part['version']}"
                for n in lists
                for part in json.loads(wheel.read(n))["components"]
            }
        if missing := inside - rust_named(to):
            raise SystemExit(f"{RUST} has no notice of {', '.join(sorted(missing))}")


# --- the folder ---------------------------------------------------------------------------


class _Static(SimpleHTTPRequestHandler):
    # Python asks Windows what a .js file is, and may be told that it is plain text.
    extensions_map = {  # noqa: RUF012  (as the class it extends has it)
        **SimpleHTTPRequestHandler.extensions_map,
        ".js": "text/javascript",
        ".mjs": "text/javascript",
        ".wasm": "application/wasm",
        ".txt": "text/plain; charset=utf-8",
    }

    def log_message(self, format: str, *args: object) -> None: ...


class _Server(ThreadingHTTPServer):
    # A browser asks for a dozen files at once; Python's own 5 would have some refused.
    request_queue_size = 64


def serve(folder: Path) -> None:
    with _Server(("127.0.0.1", 0), partial(_Static, directory=str(folder))) as server:
        print(f"http://127.0.0.1:{server.server_address[1]}/ (Ctrl-C stops it)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


def build(out: Path, archive: Path, sha256: str = SHA256) -> list[Path]:
    """The whole folder, or none: `out` is taken away again if anything goes wrong, so that the
    next run doesn't find half of one. The release comes first, since it can be the wrong one."""
    out.mkdir(parents=True)
    try:
        unpack(archive, out / "pyodide", sha256)
        write_page(out)
        write_package_licenses(out / "pyodide", out / "licenses")
        return write_core(out / "core.zip")
    except BaseException:
        shutil.rmtree(out)
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--out", type=Path, default=OUT / "browser-demo", help="a new folder")
    parser.add_argument("--pyodide", type=Path, default=OUT / ARCHIVE, help="the release's archive")
    parser.add_argument("--serve", action="store_true", help="serve it on this computer")
    args = parser.parse_args()
    out: Path = args.out
    if out.exists():
        parser.error(f"{out} exists already: delete it, or name another folder with --out")
    files = build(out, download(args.pyodide))
    weight = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    print(f"{len(files)} files of core, {weight / 1e6:.1f} MB in all, in {out}")
    if args.serve:
        serve(out)


if __name__ == "__main__":
    main()
