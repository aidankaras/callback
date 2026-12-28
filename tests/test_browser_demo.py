"""The browser demo in `browser-demo/`, as far as it can be held without a browser: the page is the
receipts page with the worked example's build in it, the check is the repository's own files, and
nothing in the folder is loaded from another site. `browser-demo/measure.mjs` tries the rest in
real browsers, a request to another address among it."""

from __future__ import annotations

import base64
import hashlib
import importlib
import io
import json
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from collections.abc import Iterator
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "browser-demo"
README = "https://github.com/aidankaras/callback#readme"
MIGRATED = "Migrated 14 reporting jobs from cron to Airflow"


def _build() -> Any:
    sys.path.insert(0, str(DEMO))
    try:
        return importlib.import_module("build")
    finally:
        sys.path.remove(str(DEMO))


build = _build()


@pytest.fixture(scope="module")
def folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The folder as built, without the runtime, which is a download."""
    out = tmp_path_factory.mktemp("built") / "out"
    out.mkdir()
    build.write_page(out)
    build.write_core(out / "core.zip")
    return out


@pytest.fixture(scope="module")
def html(folder: Path) -> str:
    return (folder / "index.html").read_text(encoding="utf-8")


def _data(html: str) -> dict[str, Any]:
    found = re.search(r'<script type="application/json" id="data">(.*?)</script>', html, re.DOTALL)
    assert found
    return json.loads(found[1])


class _Text(HTMLParser):
    """What a page shows as text, its scripts and style left out."""

    def __init__(self) -> None:
        super().__init__()
        self.said: list[str] = []
        self._quiet = False

    def handle_starttag(self, tag: str, attrs: object) -> None:
        self._quiet = tag in {"script", "style"}

    def handle_endtag(self, tag: str) -> None:
        self._quiet = False

    def handle_data(self, data: str) -> None:
        if not self._quiet:
            self.said.append(data)


def _shown(html: str) -> str:
    reader = _Text()
    reader.feed(html)
    return " ".join(" ".join(reader.said).split())


# --- the page is the receipts page, with a made-up person ---------------------------------


def test_the_page_is_the_receipts_page_with_only_the_checker_and_the_words_around_it_added(
    html: str,
) -> None:
    """One source for the style, the script and the resume. Mutation: copy `page.js` into
    `browser-demo/` and change a line there -- fails."""
    style = (ROOT / "core/receipts/page.css").read_text(encoding="utf-8")
    script = (ROOT / "core/receipts/page.js").read_text(encoding="utf-8")
    assert f"<style>{style.replace('/font/', 'font/')}" in html
    assert f"<script>{script}</script></body></html>" in html
    checker = (DEMO / "checker.js").read_text(encoding="utf-8")
    assert html.index(f"<script>{checker}</script>") < html.index(script)
    # Nothing else runs: the data is no script, and there is no third one.
    assert len(re.findall(r"<script\b", html)) == 3
    assert not list(DEMO.glob("*.html")) and not (DEMO / "page.js").exists()
    # The script asks whoever was put there, and the receipts server when nobody was.
    assert "window.receiptsChecker || {\n    ask: askServer," in script
    for name in ("ask", "status", "ready", "gone", "asBuilt", "since", "back", "whose", "listed"):
        assert f"checker.{name}" in script or f"checker\n      .{name}(" in script, name
        assert re.search(rf"^    {name}: ", checker, re.MULTILINE), name


def test_the_resume_and_its_marks_are_there_before_anything_loads(html: str) -> None:
    """They are in the HTML, from a real build of the worked example and the second reader's saved
    answer. Mutation: build without the answer -- the build stops."""
    lines = _data(html)["lines"]
    assert [x["text"] for x in lines][:2] == [
        MIGRATED,
        "Cut the review queue to 300 items using Python",
    ]
    assert [x["state"] for x in lines] == ["look", *["backed"] * 5]
    rows = re.findall(r'data-line="(\d)" data-state="(\w+)"', html)
    assert rows == [(str(x["id"]), x["state"]) for x in lines]
    shown = _shown(html)
    assert "Dana Vex" in shown and MIGRATED in shown and "One line needs a look." in shown


def test_it_says_who_this_is_that_nothing_leaves_and_what_callback_does(html: str) -> None:
    top = html[html.index('<header class="top">') : html.index("</header>")]
    lede = _shown(top.split('<p class="lede">')[1].split("</p>")[0])
    assert lede == (
        "callback has Claude write your resume for a job, then checks each line against facts you "
        "confirmed. Dana Vex is made up, and nothing you type leaves this page. "
        "Use it with your own resume ."
    )
    assert f'<a href="{README}">Use it with your own resume</a>.' in top
    # What is only true of the page on a person's own computer is not said here.
    assert not re.search(r"Ctrl-C|this computer|Your resume for|Your draft stays", _shown(html))


def test_the_second_readers_note_is_labelled_as_a_saved_answer(html: str) -> None:
    """Nothing suggests that Claude runs here. Mutation: leave the note as the receipts page has
    it, "Claude questioned this" -- fails."""
    model = json.loads((ROOT / "docs/example/read-again.json").read_text("utf-8"))["second draft"]
    assert model["model"] == "claude-opus-5-6"
    said = [n["said"] for x in _data(html)["lines"] for n in x["named"]]
    assert len(said) == 1
    assert said[0].startswith("Claude Opus 5.6 questioned this, in a saved answer: ")
    shown = _shown(html)
    assert "Its note is a saved answer of Claude Opus 5.6; Claude does not run here." in shown
    # The folded part says the same of who read the lines.
    assert "Claude Opus 5.6 read each line beside its fact, in a saved answer." in shown
    with pytest.raises(SystemExit):
        build.model_name("Opus")


def test_what_to_try_first_is_offered_and_is_what_the_check_says(html: str) -> None:
    """The two steps say what the check will do, so it is asked here. Mutation: let the first step
    write a number the check accepts -- fails."""
    top = html[html.index('<header class="top">') : html.index("</header>")]
    steps = re.findall(
        r'<button type="button" class="[^"]+" data-text="([^"]+)"( disabled)?>([^<]+)<', top
    )
    # The second has nothing to change back until the first was pressed.
    assert [x[1:] for x in steps] == [
        ("", "Change 14 to 40"),
        (" disabled", "Change it back to 14"),
    ]
    wrong, back = (x[0] for x in steps)
    assert back == MIGRATED and wrong == MIGRATED.replace("14", "40")
    assert '<section class="try" aria-labelledby="try" data-at="0" data-whose="Dana&#x27;s"' in top
    checker = (DEMO / "checker.js").read_text(encoding="utf-8")
    assert "next.disabled = false;" in checker
    # With scripts turned off neither would do anything, so neither is shown.
    assert "<noscript><style>.try { display: none; }</style></noscript><style>" in html
    page = build.shared.Page(json.dumps(_person()))
    refused = json.loads(page.check(0, wrong))
    assert refused["line"]["state"] == "refused"
    assert (
        refused["changed"] == "The check accepted 14 before. It could not match 40 to Dana's fact."
    )
    # "The check refuses nothing, though the fact says Helped with": nothing in the line as it
    # stands is refused, and the fact does say that.
    line = _data(html)["lines"][0]
    assert line["why"] == [] and line["state"] == "look"
    fact = "".join(text for text, _ in line["facts"][0]["segments"])
    assert fact.startswith("Helped with the migration of 14")
    assert (
        "The check refuses nothing, though the fact says \u201cHelped with\u201d. Only Claude's "
        "saved note questions it."
    ) in _shown(top)
    # And that stands under the box once the line is back, in place of "as it was built".
    answer = re.search(r'data-back="([^"]+)"', top)
    assert answer and unescape(answer[1]) == (
        "The check refuses nothing here: it does not compare \u201cMigrated\u201d with "
        "\u201cHelped with\u201d. Claude's saved note does."
    )
    script = (ROOT / "core/receipts/page.js").read_text(encoding="utf-8")
    assert "(!view.edited && checker.asBuilt && checker.asBuilt(line)) || said;" in script
    assert line["named"] and page.check(0, MIGRATED).count('"why": []') == 1


def test_nobody_is_told_to_do_what_only_a_person_with_a_resume_can(html: str) -> None:
    """The person here is made up: nobody has a draft, a fact of theirs or a Claude to tell.
    Mutation: keep the hint in `line.theirs`, or drop one swap from `build.SAID` -- fails."""
    page = build.shared.Page(json.dumps(_person()))
    data, told = _data(html), list[str]()
    wordings = (
        *("Led 40 people at Google with Rust", "Moved 9 jobs", "Won an award for Form 4", ""),
        *("Migrated 14 jobs in Mar 2019", "3M", "Used 7-Eleven data", "Led the migration"),
    )
    refused = 0
    for at in range(len(data["lines"])):
        for text in wordings:
            got = json.loads(page.check(at, text))
            view, real = got["line"], build.view.check(page._built, at, text)
            refused += view["state"] == "refused"
            # The check's own part is as it was: only the sentences are told of someone else.
            assert [view[k] for k in ("state", "word", "text", "edited")] == [
                real["line"][k] for k in ("state", "word", "text", "edited")
            ]
            assert view["segments"] == json.loads(json.dumps(real["line"]["segments"]))
            told += [got["changed"], *view["why"], *view["notes"], view["unread"], view["gloss"]]
            told.append(view["hint"])
    assert refused >= 20  # premise: there was something to say
    for kind in ("lines", "heads", "parts"):
        for view in data[kind]:
            told += [*view["why"], view["gloss"], view.get("hint", "")]
            told += [n["said"] for n in view.get("named", [])]
    assert any("Dana's fact" in x for x in told)
    assert [x for x in told if re.search(r"\byour\b|tell Claude|draft", x, re.I)] == []
    # What is left of "your" on the page is about the visitor.
    yours = re.findall(r"\b[Yy]our \w+(?: \w+)?", _shown(html))
    assert yours == ["your resume for", "your own resume", "your browser has"]
    # The list of what was tried, and whose facts they are, are swapped where the script says them.
    checker = (DEMO / "checker.js").read_text(encoding="utf-8")
    assert 'listed: ["Wordings you tried", "They stay on this page."],' in checker
    assert "whose: box.dataset.whose," in checker
    script = (ROOT / "core/receipts/page.js").read_text(encoding="utf-8")
    assert 'checker.whose || "Your"' in script and "checker.listed || [" in script
    assert "Nothing in your draft has changed. To use a wording, copy it, give it to" in script
    assert "Nothing in your draft" not in _shown(html)


def test_a_heading_tells_nobody_to_change_a_document(html: str) -> None:
    """Mutation: take the `replace` out of `line.theirs` -- fails."""
    assert build.view.HEADING_GLOSS.endswith(build.shared.REBUILD)
    glosses = [x["gloss"] for x in _data(html)["heads"]]
    assert glosses == [build.view.HEADING_GLOSS.removesuffix(build.shared.REBUILD)] * len(glosses)
    assert glosses and "build again" not in _shown(html)


def test_no_line_of_the_demo_is_said_to_be_as_built() -> None:
    """The reasons, the button and the answer once a line is back. Mutation: drop `since` or
    `back` from the checker, or answer "" for the other lines -- fails."""
    checker = (DEMO / "checker.js").read_text(encoding="utf-8")
    assert 'since: "As first written:",' in checker
    assert 'back: "Back to the first wording",' in checker
    assert ': "This is the line as it was first written.";' in checker
    script = (ROOT / "core/receipts/page.js").read_text(encoding="utf-8")
    assert 'checker.since || "As built:"' in script
    assert 'checker.back || "Back to the line as built"' in script


def test_the_folded_note_and_the_list_of_lines_speak_to_any_reader(html: str) -> None:
    """Both pages say these. Mutation: put either old sentence back in `page.py` -- fails."""
    shown = _shown(html)
    assert "That part is for a person to judge." in shown and "That part is yours" not in shown
    assert "Look first at:" in shown and "In the build" not in shown


def test_the_keyboard_follows_the_offer_that_is_repeated() -> None:
    """Read from the script; a browser run tries the same. Without `preventScroll` the page would
    move under the reader."""
    checker = (DEMO / "checker.js").read_text(encoding="utf-8")
    assert 'again.querySelector("button").focus({ preventScroll: true });' in checker


def test_the_last_step_keeps_the_focused_line_and_the_note_on_screen() -> None:
    """Read from the script; a browser run tries the same. Mutation: scroll by the slip's top
    alone -- on a narrow screen the line stays above the window."""
    checker = (DEMO / "checker.js").read_text(encoding="utf-8")
    assert """var top = Math.min(
          line.getBoundingClientRect().top,
          document.getElementById("slip").getBoundingClientRect().top
        );""" in checker.replace("\r\n", "\n")


_built: dict[str, Any] = {}


def _person() -> dict[str, Any]:
    return _built


@pytest.fixture(scope="module", autouse=True)
def _keep_person(folder: Path) -> Iterator[None]:  # pyright: ignore[reportUnusedFunction]
    _built.update(json.loads((folder / "person.json").read_text(encoding="utf-8")))
    yield
    _built.clear()


# --- while the check loads, and when it can't ------------------------------------------------


def test_a_wording_typed_before_the_check_is_there_is_marked_not_checked_until_its_answer() -> None:
    """Read from the scripts; a browser run tries the same. The older state never stands beside a
    wording it wasn't about, and the question is asked all the same."""
    script = (ROOT / "core/receipts/page.js").read_text(encoding="utf-8")
    at_once = "if (checker.status()) settle(line, unchecked(line, text), checker.status());"
    assert script.index(at_once) < script.index(".ask(line, text)")
    assert "else result.textContent = checker.status();" in script
    checker = (DEMO / "checker.js").read_text(encoding="utf-8")
    assert "The check is still loading" in checker and "You can type already" in checker
    # A page whose check can't load says so above the resume, and leaves the resume alone.
    assert "banner(error.message);" in script
    assert "The resume and its facts can still be read." in checker
    for way in ("worker.onerror", "lost(said.failed)", "catch (error) {\n    lost("):
        assert way in checker
    # Pyodide itself says nothing when its main file is missing: the worker listens for that.
    worker = (DEMO / "worker.js").read_text(encoding="utf-8")
    assert "fail(error);" in worker and "Promise.race([start(), broken])" in worker
    # A check that never answers leaves the wording marked as not checked, and not as it was.
    assert "var PATIENCE = 10000;" in checker and "one.fail(new Error(" in checker
    assert "Object.keys(waiting).forEach(wait);" in checker
    assert "if (!status) wait(asked);" in checker
    assert not re.search(r"localStorage|sessionStorage|indexedDB|document\.cookie", checker)
    assert "innerHTML" not in checker


# --- nothing leaves the folder's own address --------------------------------------------------


def test_the_policy_in_the_page_allows_the_folders_own_address_and_no_other(html: str) -> None:
    """It is in the page, so that it holds on a host that sends none. Mutation: allow `https:`
    anywhere, or edit a script after its checksum was taken -- fails."""
    found = re.search(r'<meta http-equiv="Content-Security-Policy" content="([^"]+)">', html)
    assert found and html.index(found[0]) < html.index("<style>")
    policy = {rule.split()[0]: rule.split()[1:] for rule in found[1].split(";") if rule.strip()}
    assert policy["default-src"] == policy["base-uri"] == policy["form-action"] == ["'none'"]
    assert policy["connect-src"] == policy["font-src"] == ["'self'"]
    assert policy["worker-src"] == ["'self'", "blob:"]
    run = [x for x in re.findall(r"<script>(.*?)</script>", html, re.DOTALL)]
    styles = re.findall(r"<style>(.*?)</style>", html, re.DOTALL)

    def sums(texts: list[str]) -> list[str]:
        digests = (hashlib.sha256(x.encode()).digest() for x in texts)
        return [f"'sha256-{base64.b64encode(d).decode()}'" for d in digests]

    assert len(run) == 2 and len(styles) == 2  # the page's, and the one for no script
    assert policy["script-src"] == ["'self'", "'wasm-unsafe-eval'", *sums(run)]
    assert policy["style-src"] == sums(styles)
    assert set(policy) == {
        *("default-src", "script-src", "style-src", "font-src", "connect-src", "worker-src"),
        *("base-uri", "form-action"),
    }
    # A worker started from its own file would be held by no policy on a plain host.
    checker = (DEMO / "checker.js").read_text(encoding="utf-8")
    assert re.findall(r"new Worker\(([^,]+),", checker) == ["URL.createObjectURL(start)"]


def test_nothing_in_the_folder_is_loaded_from_another_site(folder: Path, html: str) -> None:
    """Mutation: load Pyodide from a CDN -- fails."""
    links = re.findall(r'\b(?:href|src)="([^"#][^"]*)"', html)
    assert links == [README, "licenses/index.txt"]
    own = re.sub(r'<script type="application/json".*?</script>', "", html, flags=re.DOTALL)
    assert re.findall(r"https?://[^\s\"']+", own) == [README]
    assert set(re.findall(r"url\(([^)]*)\)", own)) == {
        '"font/regular.otf"',
        '"font/bold.otf"',
        '"font/italic.otf"',
    }
    for name in build.BESIDE:
        assert not re.search(r"\w+://|[\"'(]//", (folder / name).read_text("utf-8")), name
    worker = (folder / "worker.js").read_text(encoding="utf-8")
    loaded = re.findall(r'(?:from |file\(|beside\()"([^"]+)"', worker)
    assert loaded == [
        *("./pyodide/pyodide.mjs", "./pyodide/", "./core.zip", "./line.py", "./person.json"),
    ]
    # The page asks for the packages the build brings.
    asked = re.search(r"packages: (\[[^\]]*\])", worker)
    assert asked and tuple(json.loads(asked[1])) == build.PACKAGES


def test_nothing_of_this_computer_is_in_the_folder(folder: Path) -> None:
    """The example is built in a temporary folder, whose path holds the account's name."""
    for file in folder.rglob("*"):
        if file.is_file() and file.suffix in {".html", ".json", ".js", ".py"}:
            text = file.read_text(encoding="utf-8")
            assert str(Path.home()) not in text and "callback-browser-demo-" not in text, file
            assert not re.search(r"[A-Za-z]:\\\\|/(?:home|Users|tmp)/", text), file


# --- licenses ---------------------------------------------------------------------------------


def test_every_license_in_the_folder_is_named_and_every_one_named_is_there(
    folder: Path, tmp_path: Path
) -> None:
    """Mutation: leave a file out of `licenses/`, or a line out of its index -- fails."""
    runtime, licenses = tmp_path / "out", tmp_path / "licenses"
    shutil.copytree(folder / "licenses", licenses)
    archive, sha256 = _release(tmp_path / "release.tar.bz2")
    build.unpack(archive, runtime, sha256)
    build.write_package_licenses(runtime, licenses)
    index = (licenses / "index.txt").read_text(encoding="utf-8")
    named = set(re.findall(r"  ([\w-]+\.txt)$", index, re.MULTILINE))
    assert {p.name for p in licenses.iterdir()} == named | {"index.txt"}
    assert (licenses / "pydantic-core.txt").read_text(encoding="utf-8") == "of pydantic-core"
    assert f"Pyodide {build.PYODIDE}" in index
    hacl = (licenses / "hacl.txt").read_text(encoding="utf-8")
    assert "Copyright (c) 2022-2023 HACL* Contributors" in hacl and "Permission is hereby" in hacl
    assert "Mozilla Public License Version 2.0" in (licenses / "pyodide.txt").read_text("utf-8")


def test_the_build_stops_when_a_package_brings_rust_code_without_its_notice(tmp_path: Path) -> None:
    """Pyodide's next release may bring another set. Mutation: don't compare them -- fails."""
    licenses = DEMO / "licenses"
    named = build.rust_named(licenses)
    # 85 in pydantic-core's own list, then Rust's library, some of it in two versions.
    assert {"regex 1.12.2", "pyo3 0.26.0", "icu_normalizer_data 1.5.0", "Rust 1.97.1"} <= named
    assert len(named) == 98
    text = (licenses / build.RUST).read_text(encoding="utf-8")
    assert "UNICODE LICENSE V3" in text and "Copyright (c) The Rust Project Contributors" in text
    shutil.copytree(licenses, tmp_path / "licenses")
    for inside, stops in (("regex 1.12.2", False), ("regex 1.99.0", True)):
        out = tmp_path / inside
        build.unpack(*_unpacked(tmp_path, out, inside))
        if stops:
            with pytest.raises(SystemExit, match=r"no notice of regex 1\.99\.0"):
                build.write_package_licenses(out, tmp_path / "licenses")
        else:
            build.write_package_licenses(out, tmp_path / "licenses")


def _unpacked(folder: Path, out: Path, inside: str) -> tuple[Path, Path, str]:
    archive, sha256 = _release(folder / f"{inside}.tar.bz2", rust=inside)
    return archive, out, sha256


# --- the check --------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def packed(tmp_path_factory: pytest.TempPathFactory) -> Path:
    to = tmp_path_factory.mktemp("demo") / "core.zip"
    build.write_core(to)
    return to


def test_the_page_is_given_the_repositorys_own_files_byte_for_byte(packed: Path) -> None:
    """Mutation: change a byte on the way into the zip -- fails."""
    with zipfile.ZipFile(packed) as inside:
        names = inside.namelist()
        assert {
            "core/checks/grounding.py",
            "core/checks/numbers.py",
            "core/aliases/table.yaml",
            "core/receipts/view.py",
        } <= set(names)
        assert all(name.startswith("core/") for name in names)
        for name in names:
            assert inside.read(name) == (ROOT / name).read_bytes(), name


def test_the_files_in_the_zip_are_enough_to_check_a_line(packed: Path, tmp_path: Path) -> None:
    """As in the page: only the zip's files, and no PDF library. Mutation: leave one file out of
    the zip -- the import fails."""
    with zipfile.ZipFile(packed) as inside:
        inside.extractall(tmp_path)
    (tmp_path / "line.py").write_bytes((DEMO / "line.py").read_bytes())
    fact = {
        "id": "airflow",
        "kind": "experience_detail",
        "text": "Helped with the migration of 14 reporting jobs from cron to Airflow",
        "entities": ["Airflow"],
        "numbers": {"jobs": {"value": 14}},
        "provenance": {"source": "onboarding_answer", "trust": "user_confirmed"},
    }
    asked = {"text": "Migrated 40 reporting jobs from cron to Airflow", "facts": [fact]}
    script = (
        "import sys; sys.path.insert(0, sys.argv[1]); import line; line.without_pdf()\n"
        "said = line.answer_json(sys.argv[2])\n"
        "import core.receipts.view as view; print(view.__file__); print(said)"
    )
    ran = subprocess.run(
        [sys.executable, "-I", "-c", script, str(tmp_path), json.dumps(asked)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert ran.returncode == 0, ran.stderr
    where, said = ran.stdout.splitlines()
    assert Path(where).is_relative_to(tmp_path)  # premise: not the checkout's own files
    answer = json.loads(said)["answer"]
    assert answer["verdict"] == "fail"
    assert answer["findings"] == [
        ["unresolved_number", "'40' is not derivable from the cited facts"]
    ]
    assert answer["page"]["line"]["state"] == "refused"


def test_the_browser_is_told_what_the_receipts_server_would_say(folder: Path) -> None:
    """The build the page's Python is given answers as the build itself does, but for whose facts
    it speaks of. Mutation: leave the second reader's entries out of `line.packed` -- the first
    wording differs."""
    built, data, _ = build.dana()
    page = build.shared.Page((folder / "person.json").read_text(encoding="utf-8"))
    for at, one in enumerate(data["lines"]):
        for text in (one["text"], "Led 40 people at Google", one["text"] + " in 2031", ""):
            here = json.loads(json.dumps(build.view.check(built, at, text)))
            here["line"] = build.shared.theirs(here["line"], "Dana's")
            here["changed"] = here["changed"].replace("your fact", "Dana's fact")
            assert json.loads(page.check(at, text)) == here, (at, text)


# --- the runtime ------------------------------------------------------------------------------


def _release(
    to: Path, *, changed: str = "", without: str = "", rust: str = "regex 1.12.2"
) -> tuple[Path, str]:
    """A made-up release: its real names, in the order it has them, and a few bytes in each. The
    archive and its checksum. `rust` is what pydantic-core says is compiled into it."""
    needs = {
        "annotated-types": [],
        "numpy": [],
        "typing-inspection": ["typing-extensions"],
        "pydantic": ["typing-extensions", "pydantic_core", "annotated-types", "typing-inspection"],
        "pyyaml": [],
        "typing-extensions": [],
        "pydantic-core": [],
    }
    wheels: dict[str, bytes] = {}
    for name in needs:
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as wheel:
            wheel.writestr(f"{name}-1.dist-info/licenses/LICENSE", f"of {name}")
            if name == "pydantic-core":
                part = dict(zip(("name", "version"), rust.split(), strict=True))
                parts = json.dumps({"components": [part]})
                wheel.writestr(f"{name}-1.dist-info/sboms/{name}.cyclonedx.json", parts)
        wheels[f"{name}.whl"] = packed.getvalue()
    lock = {
        "info": {},
        "packages": {
            name: {
                "file_name": f"{name}.whl",
                "sha256": hashlib.sha256(wheels[f"{name}.whl"]).hexdigest(),
                "depends": depends,
            }
            for name, depends in needs.items()
        },
    }
    files = {build.LOCK: json.dumps(lock).encode(), **wheels}
    files |= {name: name.encode() for name in build.RUNTIME}
    if changed:
        files[changed] = b"something else"
    files.pop(without, None)
    with tarfile.open(to, "w:bz2") as archive:
        for name, content in files.items():
            entry = tarfile.TarInfo(f"pyodide/{name}")
            entry.size = len(content)
            archive.addfile(entry, io.BytesIO(content))
    return to, hashlib.sha256(to.read_bytes()).hexdigest()


def test_the_build_takes_the_runtime_the_packages_it_needs_and_no_others(tmp_path: Path) -> None:
    archive, sha256 = _release(tmp_path / "release.tar.bz2")
    build.unpack(archive, tmp_path / "out", sha256)
    lock = json.loads((tmp_path / "out" / build.LOCK).read_text(encoding="utf-8"))
    assert set(lock["packages"]) == {
        *("annotated-types", "pydantic", "pydantic-core", "pyyaml"),
        *("typing-extensions", "typing-inspection"),
    }
    wheels = {p["file_name"] for p in lock["packages"].values()}
    assert {p.name for p in (tmp_path / "out").iterdir()} == {*build.RUNTIME, build.LOCK, *wheels}


def test_the_build_refuses_any_archive_but_the_release_it_names(tmp_path: Path) -> None:
    """Its address and its checksum are both in the script. Mutation: skip the checksum -- fails."""
    archive, sha256 = _release(tmp_path / "release.tar.bz2")
    with pytest.raises(SystemExit, match=r"is not Pyodide's release"):
        build.unpack(archive, tmp_path / "one")
    assert not (tmp_path / "one").exists() and sha256 != build.SHA256
    assert re.fullmatch(r"[0-9a-f]{64}", build.SHA256)
    assert (
        "https://github.com/pyodide/pyodide/releases/download/"
        f"{build.PYODIDE}/pyodide-{build.PYODIDE}.tar.bz2"
    ) == build.RELEASE
    archive, sha256 = _release(tmp_path / "changed.tar.bz2", changed="pyyaml.whl")
    with pytest.raises(SystemExit, match=r"pyyaml\.whl is not the file"):
        build.unpack(archive, tmp_path / "two", sha256)
    archive, sha256 = _release(tmp_path / "short.tar.bz2", without="pyodide.asm.wasm")
    with pytest.raises(SystemExit, match=r"has no pyodide\.asm\.wasm"):
        build.unpack(archive, tmp_path / "three", sha256)


def test_a_build_that_fails_leaves_no_folder_behind(tmp_path: Path) -> None:
    """The next run would refuse to write over it. Mutation: drop the `rmtree` -- fails."""
    archive, _ = _release(tmp_path / "release.tar.bz2")
    out = tmp_path / "site"
    with pytest.raises(SystemExit, match=r"is not Pyodide's release"):
        build.build(out, archive)
    assert not out.exists()
    archive, sha256 = _release(tmp_path / "new.tar.bz2", rust="regex 1.99.0")
    with pytest.raises(SystemExit, match="no notice of"):  # after the page was written
        build.build(out, archive, sha256)
    assert not out.exists()
    archive, sha256 = _release(tmp_path / "good.tar.bz2")
    assert build.build(out, archive, sha256) and (out / "index.html").is_file()


def test_only_the_weekly_run_and_a_run_by_hand_download_the_runtime() -> None:
    """337 MB on every push, and a red mark when the download is slow. Mutation: drop the
    step's `if` -- fails."""
    ci = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    steps = [s for job in ci["jobs"].values() for s in job["steps"]]
    builds = [s for s in steps if "browser-demo" in s.get("run", "")]
    assert [s["if"] for s in builds] == [
        "github.event_name == 'schedule' || github.event_name == 'workflow_dispatch'"
    ]


def test_the_built_folder_is_never_committed() -> None:
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "outputs/" in ignored and ROOT / "outputs" == build.OUT
