"""The receipts page: the real server, started for a made-up person.

Every test here asks the server over a real connection to 127.0.0.1, as a browser
would. The suite's guard against network use is replaced, for this file, by one that lets a
test reach that address and nothing else.
"""

from __future__ import annotations

import _thread
import ast
import hashlib
import http.client
import json
import re
import shutil
import socket
import struct
import sys
import time
import tomllib
from collections.abc import Iterator
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, cast

import pytest

from core import receipts
from core.buildcmd import build
from core.checks.grounding import check_bullet
from core.cli import main
from core.meaning import ask, take
from core.paths import ensure_home
from core.profile.models import (
    Dates,
    Derivation,
    Fact,
    FactKind,
    Identity,
    Provenance,
    Quantity,
    Trust,
)
from core.profile.store import load_facts, save_facts
from core.receipts import Receipts, server, view
from core.receipts.page import FONTS, KEY, contact_line, render
from core.receipts.view import (
    GLOSS,
    MAX_WORDING,
    NOT_BUILT,
    NOT_READ,
    REBUILT,
    RECORD_IT,
    REFUSED_BEFORE,
    SAME,
    STALE,
    TOO_LONG,
    judge,
    load,
)
from core.resume.io import dump_doc
from core.resume.models import Bullet, Entry, ResumeDoc, Section
from tests.test_write_guard import slowness, within

ROOT = Path(__file__).resolve().parent.parent
JOB = "harborline-intern"
# On and no wait, in the shape each system wants it.
RESET = struct.pack("hh" if sys.platform == "win32" else "ii", 1, 0)
YES = Provenance(source="onboarding_answer", trust=Trust.USER_CONFIRMED)
AIRFLOW = (
    "Helped with the migration of 14 reporting jobs from cron to Airflow, moving 5 of them myself"
)
MIGRATED = "Migrated 14 reporting jobs from cron to Airflow"
# Text that would run as markup anywhere it was not treated as text.
HOSTILE = 'Fixed <img src=x onerror=alert(1)> & "quoted" </script><script>alert(2)</script> pages'


def _detail(fid: str, parent: str, text: str, names: list[str], **figures: float) -> Fact:
    return Fact(
        id=fid,
        kind=FactKind.EXPERIENCE_DETAIL,
        parent=parent,
        text=text,
        entities=names,
        numbers={k: Quantity(value=v) for k, v in figures.items()},
        provenance=YES,
    )


def maya_facts() -> dict[str, Fact]:
    """Maya Okafor, who does not exist: a student with one internship behind her."""
    facts = [
        Fact(
            id="contact",
            kind=FactKind.LINKS,
            text="Maya Okafor, maya.okafor@example.com, github.com/mayaokafor-example",
            location="Columbus, OH",
            entities=["Maya Okafor", "maya.okafor@example.com", "github.com/mayaokafor-example"],
            provenance=YES,
        ),
        Fact(
            id="intern",
            kind=FactKind.EXPERIENCE,
            text="Software Intern at Tallgrass Logistics",
            organization="Tallgrass Logistics",
            title="Software Intern",
            location="Columbus, OH",
            entities=["Tallgrass Logistics"],
            dates=Dates(start="2026-06", end="2026-08"),
            provenance=YES,
        ),
        _detail("airflow", "intern", AIRFLOW, ["Airflow"], jobs=14, moved=5),
        _detail(
            "coverage",
            "intern",
            "Wrote Python tests that raised coverage of the billing module from 52% to 81%",
            ["Python"],
            before=52,
            after=81,
        ),
        _detail(
            "query",
            "intern",
            "Fixed a slow PostgreSQL query, cutting the nightly report from 40 minutes to 6 "
            "minutes",
            ["PostgreSQL"],
            before=40,
            after=6,
        ),
        _detail("hostile", "intern", HOSTILE, []),
        Fact(
            id="desk",
            kind=FactKind.EXPERIENCE,
            text="Help Desk Assistant at Ridgeline State University",
            organization="Ridgeline State University",
            title="Help Desk Assistant",
            location="Columbus, OH",
            entities=["Ridgeline State University"],
            dates=Dates(start="2024-09", end="2026-05"),
            provenance=YES,
        ),
        _detail(
            "tickets",
            "desk",
            "Answered about 25 tickets a week from students and staff",
            [],
            tickets=25,
        ),
        _detail(
            "guide",
            "desk",
            "Wrote a setup guide for the campus VPN used by new student workers",
            ["VPN"],
        ),
        Fact(
            id="bus",
            kind=FactKind.PROJECT,
            text="Bus Tracker",
            organization="Bus Tracker",
            entities=["Bus Tracker"],
            provenance=YES,
        ),
        _detail(
            "app",
            "bus",
            "Built a web app in Flask and React that shows live campus bus positions",
            ["Flask", "React"],
        ),
        _detail(
            "fair",
            "bus",
            "Presented the app at the spring project fair to about 60 visitors",
            [],
            visitors=60,
        ),
        *(
            Fact(
                id=f"sk-{name.lower()}",
                kind=FactKind.SKILL,
                text=name,
                entities=[name],
                provenance=YES,
            )
            for name in ("Python", "PostgreSQL", "Airflow", "Flask", "React")
        ),
    ]
    return {f.id: f for f in facts}


def maya_doc(first: str = MIGRATED, sources: tuple[str, ...] = ("airflow",)) -> ResumeDoc:
    """Her resume for a backend internship. `first` is the line the tests reword."""
    return ResumeDoc(
        identity=Identity(
            name="Maya Okafor",
            email="maya.okafor@example.com",
            location="Columbus, OH",
            links=["github.com/mayaokafor-example"],
        ),
        sections=[
            Section(
                title="Experience",
                entries=[
                    Entry(
                        heading="Tallgrass Logistics",
                        subheading="Software Intern",
                        location="Columbus, OH",
                        start="Jun 2026",
                        end="Aug 2026",
                        sources=["intern"],
                        bullets=[
                            Bullet(text=first, sources=list(sources)),
                            Bullet(
                                text="Raised test coverage of the billing module from 52% to 81% "
                                "with Python tests",
                                sources=["coverage"],
                            ),
                            Bullet(
                                text="Cut the nightly report from 40 minutes to 6 minutes by "
                                "fixing a slow PostgreSQL query",
                                sources=["query"],
                            ),
                        ],
                    ),
                    Entry(
                        heading="Ridgeline State University",
                        subheading="Help Desk Assistant",
                        location="Columbus, OH",
                        start="Sep 2024",
                        end="May 2026",
                        sources=["desk"],
                        bullets=[
                            Bullet(
                                text="Answered about 25 tickets a week from students and staff",
                                sources=["tickets"],
                            ),
                            Bullet(
                                text="Wrote a setup guide for the campus VPN used by new student "
                                "workers",
                                sources=["guide"],
                            ),
                        ],
                    ),
                ],
            ),
            Section(
                title="Projects",
                entries=[
                    Entry(
                        heading="Bus Tracker",
                        sources=["bus"],
                        bullets=[
                            Bullet(
                                text="Built a web app in Flask and React that shows live campus "
                                "bus positions",
                                sources=["app"],
                            ),
                            Bullet(
                                text="Presented the app at the spring project fair to about 60 "
                                "visitors",
                                sources=["fair"],
                            ),
                        ],
                    )
                ],
            ),
            Section(title="Skills", skills=["Python", "PostgreSQL", "Airflow", "Flask", "React"]),
        ],
    )


def read_by_claude(job: str, lines: int) -> None:
    """Save the answer a second session gave: it names the first line, and nothing else."""
    answer = (
        '1 | who | fact: "Helped with the migration" | bullet: "Migrated" | She helped; the '
        "line says she did it.\n"
    ) + "".join(f"{n} | no change seen\n" for n in range(2, lines + 1))
    take(job, answer, ask(job).id, "opus")


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> list[object]:  # pyright: ignore[reportUnusedFunction]
    """In place of the suite's guard: a test may reach 127.0.0.1, where the page is served,
    and no other address. Every address tried is kept, for the test that reads them."""
    reached: list[object] = []
    real_connect = socket.socket.connect

    def guarded(self: socket.socket, address: object) -> None:
        reached.append(address)
        if isinstance(address, tuple) and cast("tuple[object, ...]", address)[0] == "127.0.0.1":
            real_connect(self, cast("tuple[str, int]", address))
            return
        raise RuntimeError(f"tests may not open network connections (tried {address!r})")

    monkeypatch.setattr(socket.socket, "connect", guarded)
    return reached


@pytest.fixture(scope="module")
def built_once(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A data home holding Maya's facts, her resume built, and Claude's reading of it."""
    home = tmp_path_factory.mktemp("maya") / "cb"
    patch = pytest.MonkeyPatch()
    patch.setenv("CALLBACK_HOME", str(home))
    try:
        ensure_home()
        save_facts(maya_facts())
        document = home / "inbox" / "resume.yaml"
        document.write_text(dump_doc(maya_doc()), encoding="utf-8")
        result = build(document, JOB)
        assert result.report.verdict in {"pass", "warn"}, result.report
        read_by_claude(JOB, len(maya_doc().statements()))
    finally:
        patch.undo()
    return home


@pytest.fixture
def home(built_once: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A copy of that home for one test, so none sees what another did."""
    home = tmp_path / "cb"
    shutil.copytree(built_once, home)
    monkeypatch.setenv("CALLBACK_HOME", str(home))
    return home


@pytest.fixture
def page(home: Path) -> Iterator[Receipts]:
    serving = receipts.start(JOB)
    yield serving
    serving.stop()


def _rebuilt(home: Path, doc: ResumeDoc) -> None:
    document = home / "inbox" / "resume.yaml"
    document.write_text(dump_doc(doc), encoding="utf-8")
    build(document, JOB)


Answer = tuple[int, dict[str, str], bytes]


def request(
    page: Receipts,
    method: str,
    path: str,
    *,
    cookie: str | None = None,
    host: str | None = None,
    origin: str | None = None,
    body: bytes | None = None,
    kind: str = "application/json",
) -> Answer:
    """One request to the page, with exactly the headers given."""
    headers = {"Host": host or f"127.0.0.1:{page.port}"}
    if cookie:
        headers["Cookie"] = cookie
    if origin:
        headers["Origin"] = origin
    if body is not None:
        headers["Content-Type"] = kind
    connection = http.client.HTTPConnection("127.0.0.1", page.port, timeout=10)
    try:
        connection.request(method, path, body=body, headers=headers)
        answer = connection.getresponse()
        return answer.status, {k.lower(): v for k, v in answer.getheaders()}, answer.read()
    finally:
        connection.close()


def enter(page: Receipts) -> str:
    """Use the link as a browser does, and return the cookie it is given."""
    status, headers, _ = request(page, "GET", page.url.split(str(page.port), 1)[1])
    assert status == 303 and headers["location"] == "/", (status, headers)
    return headers["set-cookie"].split(";")[0]


def html_of(page: Receipts, cookie: str) -> str:
    status, _, body = request(page, "GET", "/", cookie=cookie)
    assert status == 200
    return body.decode("utf-8")


def data_of(html: str) -> dict[str, Any]:
    found = re.search(r'<script type="application/json" id="data">(.*?)</script>', html, re.DOTALL)
    assert found
    return cast("dict[str, Any]", json.loads(found[1]))


def check(page: Receipts, cookie: str, line: int, text: str) -> dict[str, Any]:
    status, headers, body = request(
        page,
        "POST",
        "/check",
        cookie=cookie,
        origin=f"http://127.0.0.1:{page.port}",
        body=json.dumps({"line": line, "text": text}).encode(),
    )
    assert status == 200 and headers["content-type"] == "application/json", (status, body)
    return cast("dict[str, Any]", json.loads(body))


class _Lines(HTMLParser):
    """The lines of the resume as the page marks them up: each button, its state and its text."""

    def __init__(self) -> None:
        super().__init__()
        self.lines: list[dict[str, Any]] = []
        self._open: dict[str, Any] | None = None
        self._in: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        given = dict(attrs)
        classes = (given.get("class") or "").split()
        if tag == "button" and "line" in classes:
            self._open = {
                "state": given.get("data-state"),
                "id": given.get("id"),
                "expanded": given.get("aria-expanded"),
                "text": "",
                "word": "",
                "shapes": 0,
            }
        elif self._open is not None and tag == "span" and classes[:1] in (["text"], ["word"]):
            self._in = classes[0]
        elif self._open is not None and tag == "span" and classes == ["vh"]:
            # The comma a screen reader hears between a line and its state ends the text.
            self._in = None
        elif self._open is not None and tag in ("circle", "path"):
            self._open["shapes"] += 1

    def handle_endtag(self, tag: str) -> None:
        if tag == "button" and self._open is not None:
            self.lines.append(self._open)
            self._open = None
        elif tag == "span" and self._in == "word":
            self._in = None

    def handle_data(self, data: str) -> None:
        if self._open is not None and self._in:
            self._open[self._in] += data


def lines_of(html: str) -> list[dict[str, Any]]:
    parser = _Lines()
    parser.feed(html)
    return parser.lines


def kinds(segments: list[list[str]], kind: str) -> list[str]:
    return [text for text, k in segments if k == kind]


def closed(port: int) -> bool:
    try:
        socket.create_connection(("127.0.0.1", port), timeout=2).close()
    except OSError:
        return True
    return False


# --- (1) the last build, as a page ---------------------------------------------------


def test_it_serves_the_last_build_with_every_line_marked_in_a_word_and_a_shape(
    page: Receipts,
) -> None:
    """Mutation: drop the word from `_row`, or give every line one state -- fails."""
    assert page.address == "127.0.0.1" and page.url.startswith(f"http://127.0.0.1:{page.port}/?t=")
    html = html_of(page, enter(page))
    lines = [x for x in lines_of(html) if x["id"].startswith("l")]
    assert [x["text"] for x in lines] == [b.text for _, b in maya_doc().statements()]
    # Claude named the first; the program refused none.
    assert [x["state"] for x in lines] == ["look", *["backed"] * 6]
    assert [x["word"] for x in lines] == ["look at this", *["backed"] * 6]
    # Each carries the drawing of all three shapes; the style sheet shows the one for its state.
    assert all(x["shapes"] == 4 and x["expanded"] == "false" for x in lines)
    style = (ROOT / "core/receipts/page.css").read_text(encoding="utf-8")
    assert ".shape > * {\n  display: none;\n}" in style
    for state in ("backed", "look", "refused", "unchecked"):
        assert f'[data-state="{state}"] > .shape .s-{state}' in style
    # The word in the margin takes the state's colour, over the grey it has otherwise.
    for state in ("look", "refused"):
        assert f'.line[data-state="{state}"] > .word,\n.state[data-state="{state}"]' in style
    parts = [x for x in lines_of(html) if x["id"].startswith("p")]
    assert [(x["state"], x["word"]) for x in parts] == [("backed", "backed")] * 2
    assert "maya.okafor@example.com" in parts[0]["text"] and "PostgreSQL" in parts[1]["text"]
    heads = [x for x in lines_of(html) if x["id"].startswith("h")]
    assert [x["state"] for x in heads] == ["backed"] * 3
    # As the report opens, and never "nothing was flagged" over a line Claude named.
    assert (
        f"Your resume for <b>{JOB}</b>. One line needs a look. Choose a line to see its "
        "fact, or try other words. Your draft stays as it is."
    ) in html
    assert (
        "Tallgrass Logistics" in heads[0]["text"] and "Jun 2026 \u2013 Aug 2026" in heads[0]["text"]
    )


def test_backed_is_said_to_mean_numbers_dates_tools_and_names_never_the_meaning(
    page: Receipts,
) -> None:
    html = html_of(page, enter(page))
    top = html[html.index('<header class="top">') : html.index("</header>")]
    said = dict(KEY)["backed"]
    assert said == (
        "The check accepts its numbers, dates, tools and names. Its meaning is not checked."
    )
    # Once, in plain sight: in the key above the resume, not inside what is folded away.
    assert top.count(said) == 1 and said not in top[top.index("<details>") :]
    backed = data_of(html)["lines"][1]
    assert backed["state"] == "backed"
    assert (
        backed["gloss"] == GLOSS["backed"] == "The meaning is not checked: read the two together."
    )
    # Opus read these lines, so nothing more is said of the reader up there.
    assert 'class="reader"' not in html


def test_there_is_no_score_and_nothing_is_called_verified(page: Receipts) -> None:
    """What callback says above the resume counts nothing: no tally of lines, no share. And
    no word of the page or its script promises more than the check does."""
    html = html_of(page, enter(page))
    top = re.sub(
        r"<[^>]+>", " ", html[html.index('<header class="top">') : html.index("</header>")]
    )
    assert not re.search(
        r"\d+\s*(?:of|out of|/)\s*\d+|\d\s*%|\d+ (?:lines?|backed|refused|marked)", top
    ), top
    said = html + json.dumps(check(page, enter_again(page), 0, MIGRATED.replace("14", "40")))
    for source in ("page.css", "page.js", "page.py", "view.py", "server.py"):
        said += (ROOT / "core/receipts" / source).read_text(encoding="utf-8")
    assert (
        re.findall(
            r".{0,30}(?:verif|\bscores?\b|\bscored\b|\bproven\b|\bpercent of\b).{0,30}", said, re.I
        )
        == []
    )


def enter_again(page: Receipts) -> str:
    """The cookie of a page already entered: the link works once, so it is read off the server."""
    served = page._server  # pyright: ignore[reportPrivateUsage]
    return f"{served.cookie}={served.session}"


def test_a_chosen_line_has_its_fact_with_what_they_share_lit_in_both(page: Receipts) -> None:
    """Mutation: light nothing in the fact -- fails. What the line left out stays unlit:
    that is what a reader comes to see."""
    line = data_of(html_of(page, enter(page)))["lines"][0]
    assert line["where"] == "Tallgrass Logistics, line 1"
    assert "".join(t for t, _ in line["segments"]) == MIGRATED
    assert {"14", "reporting", "jobs", "cron", "Airflow"} <= set(kinds(line["segments"], "same"))
    (fact,) = line["facts"]
    assert "".join(t for t, _ in fact["segments"]) == AIRFLOW
    lit = kinds(fact["segments"], "same")
    assert {"14", "reporting", "jobs", "cron", "Airflow"} <= set(lit)
    assert "5" not in lit and "myself" not in lit and "migration" not in lit
    # The words Claude quoted are marked in both, apart from what is merely shared.
    assert kinds(line["segments"], "named") == ["Migrated"]
    assert kinds(fact["segments"], "named") == ["Helped with the migration"]
    assert fact["more"] == [
        "figures: jobs: 14; moved: 5",
        "names as used: Airflow",
    ]


def test_a_heading_shows_the_fact_it_was_compared_with(page: Receipts) -> None:
    head = data_of(html_of(page, enter(page)))["heads"][0]
    assert head["where"] == "Tallgrass Logistics, heading" and head["state"] == "backed"
    assert head["facts"][0]["segments"] == [
        [
            "employer: Tallgrass Logistics | title: Software Intern | place: Columbus, OH | "
            "dates: Jun 2026 to Aug 2026",
            "",
        ]
    ]


def test_the_page_marks_a_line_as_the_build_did(home: Path) -> None:
    """One checker: for every line, built or refused, the page's findings are the ones the
    build wrote down. Mutation: judge a line with anything but `check_bullet` -- fails."""
    _rebuilt(home, maya_doc("Cut reporting costs 40% by moving 14 jobs to Kubernetes"))
    built = load(JOB)
    record = json.loads((home / "outputs" / JOB / "draft" / "report.json").read_text("utf-8"))
    (grounding,) = [o for o in record["outcomes"] if o["gate"] == "grounding"]
    assert grounding["verdict"] == "fail"  # premise: the build refused a line
    mine = [
        f"{label}: {kind}: {detail}"
        for at, (label, _) in enumerate(built.doc.statements())
        for kind, detail in judge(built, at, built.doc.statements()[at][1].text)
    ]
    assert mine == grounding["findings"] and len(mine) >= 2
    serving = receipts.start(JOB)
    try:
        html = html_of(serving, enter(serving))
    finally:
        serving.stop()
    first = data_of(html)["lines"][0]
    assert first["state"] == "refused" and first["word"] == "refused"
    assert kinds(first["segments"], "not") == ["40%", "Kubernetes"]
    assert "One line was refused." in html and 'data-state="refused"' in html
    assert first["why"] == ["The check could not match 40% or \u201cKubernetes\u201d to your fact."]
    assert first["hint"] == RECORD_IT


# --- (2) a new wording is checked at once ----------------------------------------------


def test_a_reworded_line_is_checked_within_half_a_second_and_told_what_changed(
    page: Receipts,
) -> None:
    """Mutation: answer from the page's own memory, or with another checker -- fails: the
    answer is `check_bullet`'s, word for word."""
    cookie = enter(page)
    wording = MIGRATED.replace("14", "40")
    started = time.perf_counter()
    answer = check(page, cookie, 0, wording)
    assert within(time.perf_counter() - started, 0.5)
    assert answer["changed"] == "The check accepted 14 before. It could not match 40 to your fact."
    line = answer["line"]
    assert line["state"] == "refused" and line["edited"] and line["text"] == wording
    _, findings = check_bullet(wording, [maya_facts()["airflow"]])
    assert [f.detail for f in findings] == ["'40' is not derivable from the cited facts"]
    assert judge(load(JOB), 0, wording) == [(str(f.kind), f.detail) for f in findings]
    assert line["why"] == ["The check could not match 40 to your fact."]  # the same, plainly
    assert line["hint"] == RECORD_IT
    assert kinds(line["segments"], "not") == ["40"]
    assert "14" not in kinds(line["facts"][0]["segments"], "same")


@pytest.mark.parametrize(
    ("wording", "said", "state"),
    [
        ("Moved 5 of 14 reporting jobs from cron to Airflow", "The check accepts 5.", "look"),
        (
            "Led the migration of 14 reporting jobs from cron to Airflow",
            SAME,
            "look",
        ),
        (
            "Migrated 14 reporting jobs from cron to Kubernetes",
            "The check accepted \u201cAirflow\u201d before. "
            "It could not match \u201cKubernetes\u201d to your fact.",
            "refused",
        ),
        (
            "Migrated reporting jobs from cron to Airflow",
            SAME,
            "look",
        ),
        (
            "Was promoted after migrating 14 reporting jobs from cron to Airflow",
            "The check could not match \u201cpromoted\u201d to your fact.",
            "refused",
        ),
    ],
)
def test_what_changed_is_said_for_each_kind_of_change(
    page: Receipts, wording: str, said: str, state: str
) -> None:
    answer = check(page, enter(page), 0, wording)
    assert (answer["changed"], answer["line"]["state"]) == (said, state)


def test_a_year_within_the_dates_is_accepted_and_nothing_more_is_said(home: Path) -> None:
    """A year passes when it lies within the fact's dates, which the fact's words don't show."""
    facts = load_facts()
    dated = facts["tickets"].model_copy(update={"dates": Dates(start="2024-09", end="2026-05")})
    save_facts({**facts, "tickets": dated})
    _rebuilt(home, maya_doc())
    serving = receipts.start(JOB)
    try:
        cookie = enter(serving)
        year = check(serving, cookie, 3, "Answered about 25 tickets a week in 2025")
        both = check(serving, cookie, 3, "Answered about 25 tickets a week in 2025 for 300 staff")
    finally:
        serving.stop()
    assert year["line"]["state"] == "backed"  # premise: the check lets the year through
    assert year["changed"] == "The check accepts 2025."
    assert both["changed"] == "The check accepts 2025. It could not match 300 to your fact."


def test_two_pages_in_one_browser_keep_their_own_cookies(home: Path) -> None:
    """A browser keeps cookies by host, whatever the port. Mutation: one cookie name -- the
    second page's cookie replaces the first's, and the first is refused."""
    one, two = receipts.start(JOB), receipts.start(JOB)
    try:
        jar = "; ".join([enter(one), enter(two)])
        assert request(one, "GET", "/", cookie=jar)[0] == 200
        assert request(two, "GET", "/", cookie=jar)[0] == 200
        assert jar.split("=")[0] != jar.split("; ")[1].split("=")[0]
    finally:
        one.stop()
        two.stop()


def test_a_line_that_was_refused_says_when_it_no_longer_is(home: Path) -> None:
    _rebuilt(home, maya_doc("Migrated 40 reporting jobs from cron to Airflow"))
    serving = receipts.start(JOB)
    try:
        answer = check(serving, enter(serving), 0, MIGRATED)
    finally:
        serving.stop()
    assert answer["changed"] == "The check accepts 14. The check refuses nothing in the line now."
    assert answer["line"]["state"] == "backed" and answer["line"]["why"] == []


# --- a line Claude named ----------------------------------------------------------------


def test_a_named_line_keeps_its_note_until_it_is_reworded(page: Receipts) -> None:
    """Mutation: keep the note on the new wording, or call the new wording backed -- fails."""
    cookie = enter(page)
    built = data_of(html_of(page, cookie))["lines"][0]
    (note,) = built["named"]
    assert note["said"] == (
        "Claude questioned this: who did the work, or how large your part was. It can be wrong."
    )
    assert (note["fact_says"], note["line_says"]) == ("Helped with the migration", "Migrated")
    assert built["state"] == "look" and built["unread"] == ""

    reworded = check(page, cookie, 0, "Helped migrate 14 reporting jobs from cron to Airflow")[
        "line"
    ]
    assert reworded["named"] == [] and reworded["state"] == "look"
    assert reworded["unread"] == f"Claude questioned the old wording. {NOT_READ}"
    assert NOT_READ == "Nobody has read this one."
    assert kinds(reworded["segments"], "named") == []

    # A line nobody named says the same of a new wording, and that it was not built.
    other = check(page, cookie, 3, "Answered about 25 tickets a week")["line"]
    assert other["state"] == "backed" and other["unread"] == NOT_BUILT
    assert NOT_BUILT.startswith("Nobody has read this wording, and it has not been built")

    # Typed back as it was built, it is the line Claude read, and the note stands again.
    back = check(page, cookie, 0, f"  {MIGRATED} ")
    assert back["line"]["named"] == built["named"] and not back["line"]["edited"]
    assert back["changed"] == "This is the line as it was built."


# --- (3) the page never writes --------------------------------------------------------


def _everything(home: Path) -> dict[str, tuple[str, int]]:
    files = [p for p in sorted(home.rglob("*")) if p.is_file()]
    return {
        p.relative_to(home).as_posix(): (
            hashlib.sha256(p.read_bytes()).hexdigest(),
            p.stat().st_mtime_ns,
        )
        for p in files
    }


def test_nothing_in_the_data_home_is_written(home: Path) -> None:
    """Not the draft, not a record of the visit. Mutation: save a wording anywhere under the
    data home -- fails."""
    before = _everything(home)
    assert f"outputs/{JOB}/draft/resume.yaml" in before
    serving = receipts.start(JOB)
    try:
        cookie = enter(serving)
        html = html_of(serving, cookie)
        for at in range(7):
            check(serving, cookie, at, "Rewrote 99 things in Rust")
        assert request(serving, "GET", "/font/regular.otf", cookie=cookie)[0] == 200
    finally:
        serving.stop()
    assert _everything(home) == before
    assert "Your draft stays as it is." in html
    script = (ROOT / "core/receipts/page.js").read_text(encoding="utf-8")
    assert "Copy the new wording" in script and "navigator.clipboard.writeText" in script
    # The wording lives in the page alone: the script keeps nothing in the browser either.
    assert not re.search(r"localStorage|sessionStorage|indexedDB|document\.cookie", script)


# --- (4) safe by construction ---------------------------------------------------------


def test_the_link_works_once_and_nothing_answers_without_it(page: Receipts) -> None:
    """Mutation: let the token be used twice, or serve the page without the cookie -- fails."""
    link = page.url.split(str(page.port), 1)[1]
    assert request(page, "GET", "/")[0] == 403
    assert request(page, "GET", "/?t=wrong")[0] == 403
    assert request(page, "GET", "/font/regular.otf")[0] == 403
    assert request(page, "GET", "/", cookie=f"{server.COOKIE}_{page.port}=guess")[0] == 403
    cookie = enter(page)  # a wrong guess did not spend it
    status, _, body = request(page, "GET", link)
    assert status == 403 and b"has been used" in body and b"Maya" not in body
    assert request(page, "GET", "/", cookie=cookie)[0] == 200
    origin = f"http://127.0.0.1:{page.port}"
    asked = json.dumps({"line": 0, "text": "x"}).encode()
    assert request(page, "POST", "/check", origin=origin, body=asked)[0] == 403
    assert request(page, "POST", "/check", cookie=cookie, origin=origin, body=asked)[0] == 200
    assert request(page, "GET", "/elsewhere", cookie=cookie)[0] == 404
    assert request(page, "POST", "/", cookie=cookie, origin=origin, body=asked)[0] == 404


@pytest.mark.parametrize(
    "host", ["localhost:{port}", "evil.example:{port}", "127.0.0.1", "evil.example"]
)
def test_a_request_under_any_other_host_name_is_refused(page: Receipts, host: str) -> None:
    """A page elsewhere can point its own name at 127.0.0.1 and have the browser ask in that
    name. Mutation: drop the `Host` check -- fails."""
    cookie = enter(page)
    named = host.format(port=page.port)
    origin = f"http://127.0.0.1:{page.port}"
    asked = json.dumps({"line": 0, "text": "x"}).encode()
    for answer in (
        request(page, "GET", "/", cookie=cookie, host=named),
        request(page, "GET", page.url.split(str(page.port), 1)[1], host=named),
        request(page, "POST", "/check", cookie=cookie, host=named, origin=origin, body=asked),
    ):
        assert answer[0] == 403 and b"Maya" not in answer[2] and b"reporting" not in answer[2]


@pytest.mark.parametrize("origin", [None, "http://evil.example", "http://127.0.0.1:1", "null"])
def test_a_check_from_anywhere_but_the_page_is_refused(page: Receipts, origin: str | None) -> None:
    cookie = enter(page)
    asked = json.dumps({"line": 0, "text": "x"}).encode()
    assert request(page, "POST", "/check", cookie=cookie, origin=origin, body=asked)[0] == 403


def test_a_refusal_is_heard_even_when_the_body_was_not_wanted(
    page: Receipts, capsys: pytest.CaptureFixture[str]
) -> None:
    """A server that closes over an unread body resets the connection, and Windows may then
    drop the answer. The body comes late here, as it does over a slow connection. Mutation:
    don't read it -- the client is cut off in some of these."""
    body = b"x" * 40_000
    head = f"POST /check HTTP/1.1\r\nHost: 127.0.0.1:{page.port}\r\nContent-Length: {len(body)}"
    for _ in range(10):
        with socket.create_connection(("127.0.0.1", page.port), timeout=5) as link:
            link.sendall(f"{head}\r\n\r\n".encode())
            time.sleep(0.02)
            link.sendall(body)
            assert b" 403 " in link.recv(4096)
    # A length of thousands of digits is no number to Python, and no reason to fall over.
    with socket.create_connection(("127.0.0.1", page.port), timeout=5) as link:
        link.sendall(f"{head}{'0' * 5000}\r\n\r\nx".encode())
        assert b" 403 " in link.recv(4096)
        link.shutdown(socket.SHUT_WR)
        while link.recv(4096):  # until the server has let go, and has said what it will
            pass
    assert capsys.readouterr().err == ""


def test_a_client_that_hangs_up_on_its_answer_leaves_no_traceback(
    page: Receipts, capsys: pytest.CaptureFixture[str]
) -> None:
    """The server is still reading the body it refused when the connection is reset. Mutation:
    let the error through -- a traceback in the person's terminal."""
    head = f"POST /check HTTP/1.1\r\nHost: 127.0.0.1:{page.port}\r\nContent-Length: 40000"
    for _ in range(3):
        with socket.create_connection(("127.0.0.1", page.port), timeout=5) as link:
            link.sendall(f"{head}\r\n\r\nx".encode())
            assert b" 403 " in link.recv(4096)
            # Closed at once and not in turn, which resets it.
            link.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, RESET)
    time.sleep(0.3)
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize(
    ("body", "kind"),
    [
        (b'{"line": 0, "text": "x"}', "text/plain"),
        (b"not json", "application/json"),
        (b'{"line": 99, "text": "x"}', "application/json"),
        (b'{"line": -1, "text": "x"}', "application/json"),
        (b'{"line": true, "text": "x"}', "application/json"),
        (b'{"line": 0, "text": 7}', "application/json"),
        (b'{"line": 0}', "application/json"),
        (json.dumps({"line": 0, "text": "x" * 2001}).encode(), "application/json"),
        (json.dumps({"line": 0, "text": "x" * 20000}).encode(), "application/json"),
        (b'{"line": 0, "text": ' + b"[" * 6000 + b"]" * 6000 + b"}", "application/json"),
    ],
)
def test_a_check_that_is_not_one_is_refused(page: Receipts, body: bytes, kind: str) -> None:
    cookie = enter(page)
    origin = f"http://127.0.0.1:{page.port}"
    status, _, _ = request(
        page, "POST", "/check", cookie=cookie, origin=origin, body=body, kind=kind
    )
    assert status == 400
    assert check(page, cookie, 0, MIGRATED)["line"]["state"] == "look"  # and it still answers


def test_the_page_asks_nothing_of_any_other_address(
    page: Receipts, _no_network: list[object]
) -> None:
    """Its style, script and typeface are its own. Mutation: link a font or a script from
    anywhere -- fails here, and the content policy would stop the browser."""
    cookie = enter(page)
    status, headers, body = request(page, "GET", "/", cookie=cookie)
    html = body.decode("utf-8")
    nonce = re.search(r'<script nonce="([\w-]+)">', html)
    assert status == 200 and nonce
    assert headers["content-security-policy"] == (
        f"default-src 'none'; script-src 'nonce-{nonce[1]}'; style-src 'nonce-{nonce[1]}'; "
        "font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; "
        "frame-ancestors 'none'"
    )
    assert headers["referrer-policy"] == "no-referrer" and headers["cache-control"] == "no-store"
    assert headers["x-content-type-options"] == "nosniff" and headers["x-frame-options"] == "DENY"
    # A different nonce each time, so a script that learnt one cannot use it.
    assert nonce[1] not in html_of(page, cookie)
    # Without the data, which is the person's own text and may hold an address of theirs.
    own = re.sub(
        r'<script type="application/json" id="data">.*?</script>', "", html, flags=re.DOTALL
    )
    own = own.replace("github.com/mayaokafor-example", "")
    assert not re.search(
        r"https?:|//[\w.]|@import|\bsrc=|\bhref=(?!\"#)|<link|<iframe|<img|<form", own
    )
    assert set(re.findall(r"url\(([^)]*)\)", own)) == {f'"/font/{name}"' for name in FONTS}
    assert re.findall(r"fetch\(([^,)]*)", own) == ['"/check"']
    for name in FONTS:
        status, headers, font = request(page, "GET", f"/font/{name}", cookie=cookie)
        assert status == 200 and headers["content-type"] == "font/otf" and font[:4] == b"OTTO"
    assert {a[0] for a in cast("list[tuple[str, int]]", _no_network)} == {"127.0.0.1"}
    for source in ("server.py", "page.py", "view.py"):
        code = (ROOT / "core/receipts" / source).read_text(encoding="utf-8")
        assert not re.search(r"urllib\.request|http\.client|import (?:socket|requests|httpx)", code)


def test_resume_and_fact_text_is_only_ever_shown_as_text(home: Path) -> None:
    """A line and a fact that are markup to anything that reads them as markup. Mutation:
    drop one `escape` in `page.py`, or embed the data unescaped -- fails."""
    _rebuilt(home, maya_doc(HOSTILE, ("hostile",)))
    serving = receipts.start(JOB)
    try:
        cookie = enter(serving)
        html = html_of(serving, cookie)
        answer = request(
            serving,
            "POST",
            "/check",
            cookie=cookie,
            origin=f"http://127.0.0.1:{serving.port}",
            body=json.dumps({"line": 0, "text": HOSTILE + "<b>"}).encode(),
        )
    finally:
        serving.stop()
    assert (
        "<img" not in html and "alert(2)</script>" not in html and "onerror=alert(1)>" not in html
    )
    assert (
        "Fixed &lt;img src=x onerror=alert(1)&gt; &amp; &quot;quoted&quot; &lt;/script&gt;" in html
    )
    # Two scripts and no more: the data, which runs as nothing, and the page's own.
    assert len(re.findall(r"<script\b", html)) == 2 == len(re.findall(r"</script>", html))
    data = data_of(html)
    assert data["lines"][0]["text"] == HOSTILE
    assert "".join(t for t, _ in data["lines"][0]["facts"][0]["segments"]) == HOSTILE
    embedded = html[html.index('id="data">') : html.rindex("<script nonce")]
    assert "<" not in embedded[len('id="data">') : embedded.rindex("</script>")]
    # An answer is JSON and says so, with sniffing off: a browser shown it draws nothing.
    assert answer[1]["content-type"] == "application/json"
    assert answer[1]["x-content-type-options"] == "nosniff"
    assert json.loads(answer[2])["line"]["text"] == HOSTILE + "<b>"
    script = (ROOT / "core/receipts/page.js").read_text(encoding="utf-8")
    assert not re.search(
        r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function|DOMParser"
        r"|createContextualFragment|setAttribute\(\s*[\"']on|srcdoc",
        script,
    )
    assert script.count("textContent") >= 10


def test_it_stops_by_itself_when_nobody_has_asked_for_a_while(home: Path) -> None:
    """An hour, in the program; a second here, longer on a slow computer. Mutation: never end it
    -- this waits and fails. A request counts as use only from the browser the link was opened
    in."""
    assert receipts.QUIET_SECONDS == 3600.0
    quiet = slowness()
    serving = receipts.start(JOB, quiet=quiet)
    port = serving.port
    cookie = enter(serving)
    began = time.monotonic()
    while time.monotonic() - began < 1.6 * quiet:
        assert request(serving, "GET", "/", cookie=cookie)[0] == 200  # in use: it stays
        time.sleep(0.3)
    began = time.monotonic()
    while True:
        try:
            # A stranger knocking, several times a second, does not keep it open.
            assert request(serving, "GET", "/")[0] == 403
        except OSError:
            break
        assert time.monotonic() - began < 4 * quiet, "still serving, long after its last use"
        time.sleep(0.2)
    assert serving.wait() == "quiet" and closed(port)


def test_the_page_says_how_it_ends_whoever_started_it(page: Receipts) -> None:
    """Claude's own page ends with Claude Code, where nobody can press Ctrl-C."""
    foot = html_of(page, enter(page)).split('<footer class="foot">')[1]
    assert "If Claude opened it, it stops when you quit Claude Code" in foot
    assert "if you ran the command yourself, with Ctrl-C in that terminal" in foot
    assert "after an hour without use" in foot


def test_ctrl_c_stops_it(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """`serve` is what the command runs. The link is opened, read, and then Ctrl-C arrives as
    it does in a terminal: as a KeyboardInterrupt in the main thread."""
    said: list[str] = []
    seen: list[tuple[int, int]] = []

    def opened(url: str) -> None:
        port = int(url.split(":")[2].split("/")[0])
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        connection.request("GET", url.split(str(port), 1)[1])
        seen.append((connection.getresponse().status, port))
        connection.close()
        _thread.interrupt_main()

    assert server.serve(JOB, opener=opened, say=said.append) == "stopped"
    ((status, port),) = seen
    assert status == 303 and closed(port)
    assert said[0].startswith(f"receipts for {JOB}: http://127.0.0.1:{port}/?t=")
    assert "This computer only" in said[1] and "Ctrl-C" in said[1] and "60 minutes" in said[1]
    assert said[-1] == "stopped."


# --- (5) a keyboard, a narrow window, light and dark, a screen reader ------------------


def test_every_line_is_a_button_and_a_change_is_announced(page: Receipts) -> None:
    """A button is reached by Tab and worked by Enter or Space, and a screen reader says
    its text, then its state. What a check found is put where it is read out."""
    html = html_of(page, enter(page))
    rows = re.findall(
        r'<div class="row">(<button type="button" class="line (?:line|head|part|part contact)".*?'
        r"</button>)</div>",
        html,
    )
    assert len(rows) == 12  # seven lines, three headings, the contact line, the skills
    for row in rows:
        assert re.search(
            r'<span class="text">.+</span><span class="vh">, </span>'
            r'<span class="word">(backed|look at this)</span>',
            row,
        )
        assert 'aria-expanded="false"' in row and 'aria-hidden="true"' in row
    assert (
        '<html lang="en">' in html
        and 'name="viewport" content="width=device-width, initial-scale=1"' in html
    )
    assert "user-scalable" not in html and "maximum-scale" not in html
    script = (ROOT / "core/receipts/page.js").read_text(encoding="utf-8")
    assert (
        'setAttribute("role", "status")' in script
        and 'setAttribute("aria-live", "polite")' in script
    )
    assert 'event.key === "Escape"' in script and "label.htmlFor" in script
    style = (ROOT / "core/receipts/page.css").read_text(encoding="utf-8")
    assert ":focus-visible" in style and "prefers-reduced-motion" in style
    assert "@media (max-width: 43.75rem)" in style and "prefers-color-scheme: dark" in style


def _luminance(colour: str) -> float:
    parts = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(one: str, other: str) -> float:
    high, low = sorted((_luminance(one), _luminance(other)), reverse=True)
    return (high + 0.05) / (low + 0.05)


# Every pair of text and ground the style sheet puts together.
_PAIRS = [
    (text, ground)
    for text in ("ink", "quiet", "accent", "look", "refused")
    for ground in ("desk", "paper", "slip", "chosen")
] + [("ink", "lit"), ("ink", "lit-look"), ("on-accent", "accent")]


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_every_text_stands_out_from_its_ground(theme: str) -> None:
    """4.5 to 1, the mark for text (WCAG 1.4.3), in both themes. Premise: black on white
    is 21. Mutation: lighten `--quiet` -- fails."""
    assert round(_contrast("#000000", "#ffffff"), 2) == 21.0
    style = (ROOT / "core/receipts/page.css").read_text(encoding="utf-8")
    light, dark = style.split("@media (prefers-color-scheme: dark)", 1)
    block = light if theme == "light" else dark.split("@font-face", 1)[0]
    colours = dict(re.findall(r"--([a-z-]+): (#[0-9a-f]{6});", block))
    assert len(colours) == 13, colours
    low = {
        f"{text} on {ground}": round(_contrast(colours[text], colours[ground]), 2)
        for text, ground in _PAIRS
        if _contrast(colours[text], colours[ground]) < 4.5
    }
    assert low == {}
    # Every colour the style sheet uses is one of these: none is written in beside them.
    rest = style.replace(light.split(":root", 1)[1].split("}", 1)[0], "").replace(block, "")
    assert not re.search(r"#[0-9a-f]{3,8}\b|rgb\(|hsl\(", rest.split("@font-face", 1)[1])


# --- (6) nothing new to install --------------------------------------------------------

# What `core/receipts` imports from Python itself.
STANDARD = {"collections", "contextlib", "dataclasses", "datetime", "hashlib", "html"} | {
    "http",
    "json",
    "pathlib",
    "re",
    "secrets",
    "threading",
    "time",
    "typing",
    "urllib",
    "webbrowser",
}


def test_the_page_needs_nothing_that_was_not_already_installed() -> None:
    """The standard library serves it. Mutation: add a web framework -- fails."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    names = {re.split(r"[<>=!~ ]", d, maxsplit=1)[0] for d in project["project"]["dependencies"]}
    assert names == {"pydantic", "pyyaml", "typst", "pdfplumber", "pypdf", "mcp"}
    for source in (ROOT / "core/receipts").glob("*.py"):
        imported = re.findall(
            r"^(?:from|import) ([a-z_]+)", source.read_text("utf-8"), re.MULTILINE
        )
        assert set(imported) <= STANDARD | {"__future__", "core"}, source.name


# --- the command, the tool and the skill ------------------------------------------------


def test_the_command_says_where_the_page_is_and_what_is_wrong_when_it_cannot_be(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(server, "QUIET_SECONDS", 0.4)
    assert main(["receipts", JOB, "--no-open"]) == 0
    said = capsys.readouterr().out.splitlines()
    assert re.fullmatch(rf"receipts for {JOB}: http://127\.0\.0\.1:\d+/\?t=[\w-]{{40,}}", said[0])
    assert said[-1].startswith("stopped after")

    assert main(["receipts", "no-such-job", "--no-open"]) == 3
    assert (
        "no resume has been built for this job yet: run `callback build` first"
        in capsys.readouterr().err
    )
    assert main(["receipts", "../x", "--no-open"]) == 3
    assert "no job is called" in capsys.readouterr().err

    draft = home / "outputs" / JOB / "draft" / "resume.yaml"
    draft.write_text(draft.read_text("utf-8").replace("14", "15"), encoding="utf-8")
    assert main(["receipts", JOB, "--no-open"]) == 3
    assert (
        "resume.yaml has changed since it was built: run `callback build` again"
        in capsys.readouterr().err
    )


def test_facts_changed_since_the_build_are_not_shown_as_what_was_checked(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    facts = load_facts()
    save_facts({k: v for k, v in facts.items() if k != "sk-react"})
    assert main(["receipts", JOB, "--no-open"]) == 3
    assert "the facts have changed since the resume was built" in capsys.readouterr().err


def test_the_tool_serves_the_page_and_a_second_call_ends_the_first(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from core.mcp_server import receipts as tool

    first = cast("dict[str, Any]", tool(JOB, open_browser=False))
    assert first["opened"] is False and "an hour without use" in first["stops"]
    port = int(first["url"].split(":")[2].split("/")[0])
    assert not closed(port)
    second = cast("dict[str, Any]", tool(JOB, open_browser=False))
    assert closed(port) and second["url"] != first["url"]

    def opened(url: str) -> bool:
        return url.startswith("http://127.0.0.1:")

    # Once the browser has it, the link is not handed on to the session as well.
    monkeypatch.setattr("webbrowser.open", opened)
    third = cast("dict[str, Any]", tool(JOB))
    assert third["opened"] is True and third["url"] is None
    from core.mcp_server import _RECEIPTS  # pyright: ignore[reportPrivateUsage]

    _RECEIPTS.pop(JOB).stop()


def test_the_skill_offers_the_page_after_the_copy() -> None:
    skill = " ".join((ROOT / "skills/tailor/SKILL.md").read_text(encoding="utf-8").split())
    page = " ".join((ROOT / "skills/tailor/references/receipts.md").read_text("utf-8").split())
    assert skill.index("`copy` once") < skill.index("receipts.md")
    assert "`receipts`" in page and "`callback receipts <job-id>`" in page
    assert "numbers, dates, tools and names" in page and "never the meaning" in page
    assert "writes nothing" in page and "build" in page


def test_the_line_under_the_name_is_the_one_the_pdf_prints() -> None:
    from core.render.typst import _contact_line  # pyright: ignore[reportPrivateUsage]

    doc = maya_doc()
    assert "  |  ".join(contact_line(doc)) == _contact_line(doc)
    with_phone = doc.model_copy(
        update={"identity": doc.identity.model_copy(update={"phone": "(614) 555-0142"})}
    )
    assert "  |  ".join(contact_line(with_phone)) == _contact_line(with_phone)


# --- what the page says of a wording is what the check did ------------------------------


def rows_facts() -> dict[str, Fact]:
    """Maya's facts, and seven more whose numbers and names sit in awkward places: a figure
    in the text and not recorded, a tool named and not used, a year that is a date."""

    def detail(fid: str, text: str, names: tuple[str, ...] = (), **more: Any) -> Fact:
        return Fact(
            id=fid,
            kind=FactKind.EXPERIENCE_DETAIL,
            parent="intern",
            text=text,
            entities=list(names),
            provenance=YES,
            **more,
        )

    cut = Derivation.model_validate(
        {"label": "cut", "op": "pct_change", "from": ["before", "after"]}
    )
    extra = [
        detail("parts", "Tested 200 parts on the bench", numbers={"parts": Quantity(value=200)}),
        detail(
            "closed",
            "Closed 40 tickets in the first month",
            numbers={"tickets": Quantity(value=40)},
        ),
        detail(
            "rows",
            "Loaded 1.2M rows in 2025",
            numbers={"rows": Quantity(value=1200000)},
            dates=Dates(start="2024-06", end="2026-08"),
        ),
        detail(
            "bill",
            "Cut the monthly bill from $50 to $30 and closed 40 tickets",
            numbers={
                "before": Quantity(value=50),
                "after": Quantity(value=30),
                "tickets": Quantity(value=40, unit="tickets"),
            },
            derived=[cut],
        ),
        detail("pages", "Wrote 12 help pages for new staff"),
        detail("aws", "Moved the billing service off AWS to new hosting"),
        detail("reports", "Built reports for 3M Company", ("3M Company",)),
    ]
    return {**maya_facts(), **{f.id: f for f in extra}}


ROWS = [
    ("Tested 200 parts on the bench", "parts"),
    ("Closed 40 tickets in the first month", "closed"),
    ("Loaded 1.2M rows in 2025", "rows"),
    ("Cut the monthly bill from $50 to $30", "bill"),
    ("Wrote help pages for new staff", "pages"),
    ("Moved the billing service to new hosting", "aws"),
    ("Built 3M Company reports", "reports"),
]


def rows_doc() -> ResumeDoc:
    doc = maya_doc()
    doc.sections[0].entries[0].bullets[:] = [Bullet(text=t, sources=[s]) for t, s in ROWS]
    return doc


@pytest.fixture(scope="module")
def rows_once(tmp_path_factory: pytest.TempPathFactory) -> Path:
    home = tmp_path_factory.mktemp("rows") / "cb"
    patch = pytest.MonkeyPatch()
    patch.setenv("CALLBACK_HOME", str(home))
    try:
        ensure_home()
        save_facts(rows_facts())
        document = home / "inbox" / "resume.yaml"
        document.write_text(dump_doc(rows_doc()), encoding="utf-8")
        assert build(document, JOB).report.verdict in {"pass", "warn"}
    finally:
        patch.undo()
    return home


@pytest.fixture
def rows(rows_once: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> view.Built:
    """That build, loaded, in a data home of the test's own. Nobody has read its lines."""
    home = tmp_path / "cb"
    shutil.copytree(rows_once, home)
    monkeypatch.setenv("CALLBACK_HOME", str(home))
    return view.load(JOB)


@pytest.mark.parametrize(
    ("line", "wording", "said"),
    [
        (0, "Tested boards covering 200GHz parts", "The check accepts 200GHz."),
        (
            1,
            "Closed 40K tickets",
            "The check accepted 40 before. It could not match 40K to your fact.",
        ),
        (2, "Loaded 1.2M rows in 2024", "The check accepts 2024."),
        (0, "Tested boards covering 201 parts", "The check accepts 201."),
        (3, "Cut the bill 40%", "The check accepts 40%."),
        (4, "Wrote 12 help pages", "The check could not match 12 to your fact."),
        (
            5,
            "Moved the billing service off AWS",
            "The check could not match \u201cAWS\u201d to your fact.",
        ),
        (
            2,
            "Loaded 1.2M rows, 2025 of them",
            "The check could not match 2025 to your fact.",
        ),
        # Accepted as a year and refused as a count: the finding doesn't say which.
        (
            2,
            "Loaded 1.2M rows in 2025, 2025 of them",
            "The check could not match a number in this line to your fact.",
        ),
        (
            6,
            "Built 3M reports",
            "The check can't use 3M as written here: it reads as an "
            'amount, so for the name write "3M Company" or "3M\'s".',
        ),
        (0, "Tested 200\u200b parts on the bench", SAME),
        (0, "", "The line is empty."),
        (
            2,
            "Loaded 1.2M rows in January 2020",
            "The check accepted 2025 before. It could not match 2020 to your fact. The check could "
            "not match January 2020 to your fact's dates, Jun 2024 to Aug 2026.",
        ),
    ],
)
def test_the_first_reviews_inputs_are_told_as_the_check_judged_them(
    rows: view.Built, line: int, wording: str, said: str
) -> None:
    assert view.check(rows, line, wording)["changed"] == said


def sweep_facts() -> dict[str, Fact]:
    """Maya's facts, and eight whose numbers are easy to mistake for one another: units, a
    percentage, three currencies, K and M, commas, a year, a range, a figure nobody recorded."""

    def detail(
        fid: str,
        text: str,
        names: list[str],
        figures: dict[str, float | tuple[float, str]],
        **more: Any,
    ) -> Fact:
        numbers: dict[str, Quantity] = {}
        for label, figure in figures.items():
            value, unit = figure if isinstance(figure, tuple) else (figure, None)
            numbers[label] = Quantity(value=value, unit=unit)
        return _detail(fid, "intern", text, names).model_copy(update={"numbers": numbers, **more})

    cut = Derivation.model_validate(
        {"label": "cut", "op": "pct_change", "from": ["before", "after"]}
    )
    extra = [
        detail(
            "bytes",
            "Trimmed 1,234,000 rows to 2.5M bytes in 2025 for Acme",
            ["PostgreSQL"],
            {"rows": 1234000, "bytes": 2500000},
            dates=Dates(start="2024-06", end="2026-08"),
        ),
        detail(
            "balance",
            "Moved the balance from $50 to $30 and closed 40 tickets",
            ["Python"],
            {"before": 50, "after": 30, "tickets": (40, "tickets")},
            derived=[cut],
        ),
        detail(
            "churn",
            "Handled 10-15 calls a day at 7.5% churn for 3M Company with SHA-256",
            ["3M Company", "SHA-256"],
            {"low": 10, "high": 15, "churn": (7.5, "%")},
        ),
        detail(
            "money",
            "Tested 200 parts, saved \u00a312K, then \u20ac900 more",
            [],
            {"parts": 200, "saved": (12000, "GBP"), "more": (900, "EUR")},
        ),
        detail(
            "weeks",
            "Raised coverage from 52% to 81% over 14 weeks",
            ["Python"],
            {"from": 52, "to": (81, "%"), "weeks": (14, "weeks")},
        ),
        detail("loose", "Wrote 12 help pages for 200+ staff and moved 1.2M files off AWS", [], {}),
        detail(
            "points",
            "Cut churn by 30% and ran 24/7 support over a 14-week project",
            [],
            {"churn": (30, "%")},
        ),
        detail(
            "twelve",
            "Trained twelve volunteers, ran 3 workshops, raised 5-10k euros and won 1st place",
            [],
            {"workshops": 3},
        ),
    ]
    return {**maya_facts(), **{f.id: f for f in extra}}


SWEEP = [
    ("Trimmed 1,234,000 rows", ("bytes",)),
    ("Moved the balance from $50 to $30", ("balance",)),
    ("Handled 15 calls a day", ("churn",)),
    ("Tested 200 parts", ("money",)),
    ("Raised coverage to 81%", ("weeks",)),
    ("Wrote help pages for staff", ("loose",)),
    (MIGRATED, ("airflow",)),
    ("Handled 15 calls and 1,234,000 rows", ("churn", "bytes")),
    ("Cut churn", ("points",)),
    ("Ran 3 workshops", ("twelve",)),
]


def sweep_doc() -> ResumeDoc:
    doc = maya_doc()
    doc.sections[0].entries[0].bullets[:] = [Bullet(text=t, sources=list(s)) for t, s in SWEEP]
    return doc


@pytest.fixture(scope="module")
def sweep_once(tmp_path_factory: pytest.TempPathFactory) -> Path:
    home = tmp_path_factory.mktemp("sweep") / "cb"
    patch = pytest.MonkeyPatch()
    patch.setenv("CALLBACK_HOME", str(home))
    try:
        ensure_home()
        save_facts(sweep_facts())
        document = home / "inbox" / "resume.yaml"
        document.write_text(dump_doc(sweep_doc()), encoding="utf-8")
        assert build(document, JOB).report.verdict in {"pass", "warn"}
    finally:
        patch.undo()
    return home


@pytest.fixture
def sweep(sweep_once: Path, monkeypatch: pytest.MonkeyPatch) -> view.Built:
    monkeypatch.setenv("CALLBACK_HOME", str(sweep_once))
    return view.load(JOB)


_NO = "The check could not match {} to your fact."


@pytest.mark.parametrize(
    ("line", "wording", "said"),
    [
        # The second review's.
        (1, "Cut it by 30%", "The check accepts 30%."),
        (1, "Cut it by 40%", "The check accepts 40%."),
        (1, "Moved \u00a330 things", "The check accepts \u00a330."),
        (1, "Moved \u20ac50 things", "The check accepts \u20ac50."),
        (3, "Built a report covering $200 parts", "The check accepts $200."),
        (6, "Migrated 14% of jobs", "The check accepts 14%."),
        (
            0,
            "Moved 234 things",
            "The check accepted 1,234,000 before. It could not match 234 to your fact.",
        ),
        (
            0,
            "Moved 1 things",
            "The check accepted 1,234,000 before. It could not match 1 to your fact.",
        ),
        (
            0,
            "Moved 2 things",
            "The check accepted 1,234,000 before. It could not match 2 to your fact.",
        ),
        (
            0,
            "Moved 1,234 things",
            "The check accepted 1,234,000 before. It could not match 1,234 to your fact.",
        ),
        (2, "Handled 7 calls", "The check accepted 15 before. It could not match 7 to your fact."),
        # The third review's: a word is named whole.
        (8, "Cut churn by 30 percentage points", "The check accepts 30 percentage points."),
        (8, "Cut churn by 29 percentage points", _NO.format("29 percentage points")),
        (8, "Cut churn by a 29-percentage-point margin", _NO.format("29-percentage-point")),
        (8, "Ran 24/7 support", _NO.format("24/7")),
        (8, "Took 14 weeks", _NO.format("14")),
        (8, "Took a 14-week sprint", _NO.format("14-week")),
        (
            9,
            "Trained 12 volunteers and ran 3 workshops",
            "The check could not match 12 to your fact.",
        ),
        (9, "Won 1st place", "The check accepted 3 before. It could not match 1st to your fact."),
        (
            9,
            "Raised 5-10k euros",
            "The check accepted 3 before. It could not match 5-10k to your fact.",
        ),
        (9, "Grew 3 lists 2x", "The check could not match 2x to your fact."),
        # And more of their kind.
        (8, "Raised $5 trillion", _NO.format("$5 trillion")),
        (8, "Served 10 000 users", _NO.format("10 000")),
        (0, "Hashed rows in C++ and C", _NO.format("\u201cC++\u201d or \u201cC\u201d")),
        (
            6,
            "Moved cron/Kubernetes jobs",
            "The check accepted \u201cAirflow\u201d before. It could not "
            "match \u201cKubernetes\u201d to your fact.",
        ),
        (2, "Hashed with SHA-256", "The check accepts \u201cSHA-256\u201d."),
        (
            7,
            "Handled 15 calls and 99 rows",
            "The check accepted 1,234,000 before. It could not match 99 to your facts.",
        ),
    ],
)
def test_a_refused_word_is_named_whole_and_nothing_is_said_of_the_fact(
    sweep: view.Built, line: int, wording: str, said: str
) -> None:
    """The second and third review's inputs: each once came with a sentence about the fact
    that was false. Mutation: name a word as the finding does, "24" for "24/7" -- fails."""
    assert view.check(sweep, line, wording)["changed"] == said


@pytest.mark.parametrize(
    ("line", "wording", "hint"),
    [
        *(
            (8, wording, RECORD_IT)
            for wording in (
                *("Ran it 40 times", "Saved US$30", "Saved $30K", "Ran 24/7 support"),
                *("Moved Airflow 40 times", "Got LSAT 170", "Raised CHF 500", "Kept a GPA 3.9"),
                *("Trained twelve volunteers", "Sent 5GHz links", "Ran it in January 2020"),
                *("Sold tape to 7-Eleven", "Sold tape to 7-eleven", "Tracked the S&P 500"),
                *("Filed Form 4 papers", "Wrote C++17", "Knew Office 2019"),
            )
        ),
        (8, "Moved jobs to Kubernetes", ""),
        (8, "Moved jobs to S3", ""),
        (8, "Was promoted", ""),
        # The check says itself how to write this one.
        (2, "Built 3M reports", ""),
    ],
)
def test_any_number_that_was_refused_has_the_one_hint_and_nothing_else_has(
    sweep: view.Built, line: int, wording: str, hint: str
) -> None:
    """It doesn't say whether the number is a figure or part of a name: spelling can't tell
    "Airflow 40 times" from "Form 4 papers". Mutation: hint at every refusal -- fails."""
    shown = view.check(sweep, line, wording)["line"]
    assert (shown["state"], shown["hint"]) == ("refused", hint)


def test_a_name_that_a_fact_lists_already_is_not_to_be_listed(home: Path) -> None:
    """The check refuses it because the fact's text doesn't say it, and listing changes nothing.
    One that the text says and nobody listed is a name, by the check's own word."""
    facts = load_facts()
    listed = facts["tickets"].model_copy(update={"entities": ["Form 4"]})
    said = facts["airflow"].model_copy(update={"text": f"{AIRFLOW} for 7-Eleven"})
    save_facts({**facts, "tickets": listed, "airflow": said})
    _rebuilt(home, maya_doc())
    built = view.load(JOB)
    assert view.check(built, 3, "Answered tickets on Form 4")["line"]["hint"] == ""
    assert view.check(built, 0, f"{MIGRATED} at 7-Eleven")["line"]["hint"] == RECORD_IT


@pytest.mark.parametrize(
    ("line", "wording", "said"),
    [
        # Of what the line had: gone, and still there.
        (
            1,
            "Moved the balance from $50 to $31",
            "The check accepted $30 before. It could not match $31 to your fact.",
        ),
        (
            1,
            "Moved $50 million, not $30",
            "The check accepted $50 before. It could not match $50 million to your fact.",
        ),
        (
            6,
            "Migrated 5 jobs from cron to Kubernetes",
            "The check accepted \u201cAirflow\u201d before. It accepts 5. It could not match "
            "\u201cKubernetes\u201d to your fact.",
        ),
    ],
)
def test_a_word_taken_out_is_spoken_of_in_the_past(
    sweep: view.Built, line: int, wording: str, said: str
) -> None:
    """Mutation: say "accepts" of every word -- the second and third fail."""
    assert view.check(sweep, line, wording)["changed"] == said


@pytest.mark.parametrize(
    "piece",
    [
        "12,15,18,22,",
        "1,",
        "1 2 3 4 5 ",
        "6 k,",
        "a/b/c 24/7 ",
        "100 200 300 ",
        "Jan 2020 ",
        "Aa ",
        "Cut costs 12%, 15%, 18% and 22% in 2024, 2025 and 2026, ",
    ],
)
def test_the_longest_wording_is_answered_within_half_a_second(page: Receipts, piece: str) -> None:
    """The best of three, over the real connection, so that a busy computer fails nothing.
    Mutation: look for the word's edges anew for each number -- the first takes over a minute."""
    cookie, wording = enter(page), (piece * MAX_WORDING)[:MAX_WORDING]
    took: list[float] = []
    while len(took) < 3 and (not took or min(took) >= 0.5):
        started = time.perf_counter()
        assert check(page, cookie, 0, wording)["line"]["state"] == "refused"
        took.append(time.perf_counter() - started)
    assert min(took) < 0.5


def test_a_wording_longer_than_the_page_takes_is_refused_in_a_plain_sentence(
    page: Receipts,
) -> None:
    """The box used to cut a paste short without a word. Now the script says why it wasn't
    checked, and so does the server to anyone who asks it."""
    cookie = enter(page)
    data = data_of(html_of(page, cookie))
    assert (data["longest"], data["too_long"]) == (MAX_WORDING, TOO_LONG)
    assert TOO_LONG.startswith("This wording was not checked: it is longer than the 2,000 char")
    body = json.dumps({"line": 0, "text": "x" * (MAX_WORDING + 1)}).encode()
    origin = f"http://127.0.0.1:{page.port}"
    status, _, answer = request(page, "POST", "/check", cookie=cookie, origin=origin, body=body)
    assert (status, answer.decode().strip()) == (400, TOO_LONG)
    script = (ROOT / "core/receipts/page.js").read_text(encoding="utf-8")
    assert "maxLength" not in script
    assert "settle(line, unchecked(line, text), data.too_long)" in script


# Any sentence that would say of a word that the fact has it, or hasn't.
_OF_THE_FACT = re.compile(
    r"\b(?:in|from) your (?:contact |confirmed )?facts?\b|cited facts?\b|\(fact says|found no\b",
    re.I,
)
# All that the page says of a wording. A sentence that is none of these fails the sweep.
_SAYS = re.compile(
    r"The check accepted (?P<before>.+) before"
    r"|(?:The check|It) accepts (?P<accepts>.+)"
    r"|(?:The check|It) could not match (?P<refuses>.+) to your facts?"
    r"|The check could not match (?P<month>\w+ \d{4}) to your fact(?:'s|s') dates, .+"
    r"|The check can't use (?P<use>.+?) as written here: .+"
    r"|The check finds nothing new|Whether it says what your fact says is for you to judge"
    r"|The check refuses nothing in the line now|The line is empty"
)


def _unhinted(hint: str) -> str:
    """`hint` without the page's one. It says what to do *if* the fact has the number or
    the name, and so nothing of whether it has; no other sentence is let by."""
    return hint.replace(RECORD_IT, "")


def _named(listed: str) -> list[str]:
    return [x.strip("\u201c\u201d") for x in re.split(r", | and | or ", listed)]


def _whole_in(word: str, text: str) -> bool:
    """Whether `text` writes `word` with only a space, a slash or punctuation round it."""
    edge = r"""[\s.,;:!?()/"'\u200b\u2019]"""
    return re.search(rf"(?:^|{edge}){re.escape(word)}(?:$|{edge})", text) is not None


# Units, percentages, three currencies, K and M, groups of digits out of longer numbers,
# years, ranges, roundings.
_NUMBERS = [
    *("0", "1", "2", "7", "7.5", "7.5%", "8%", "10", "12", "14", "14%", "15", "15%", "30", "30%"),
    *("$30", "\u00a330", "\u20ac30", "40", "40%", "$40", "40K", "50", "$50", "\u20ac50", "50K"),
    *("52", "52%", "81", "81%", "81.2%", "200", "200+", "$200", "200%", "234", "000", "1,234"),
    *("1234", "1,234,000", "1234000", "1.2M", "1.23M", "1.234M", "1,200,000", "2.5M", "2.5K"),
    *("2,500,000", "12K", "\u00a312K", "$12K", "\u00a312,000", "12,000", "900", "\u20ac900"),
    *("$900", "256", "3M", "2019", "2024", "2025", "2026", "10-15", "14-15", "-5"),
]
_FRAMES = (
    "Moved {} things",
    "Cut it by {}",
    "Worked in {} on it",
    "Went from {} up",
    "Sent {}GHz links",
    "Ran {} million rows",
    "Kept {} percent",
    "Built a {}-part plan (with {})",
)
_WORDINGS = [frame.replace("{}", number) for frame in _FRAMES for number in _NUMBERS] + [
    *("", "!!", "Moved twelve rows", "Moved fifty rows", "Moved forty files", "Doubled it"),
    *("Used PostgreSQL", "Used Postgres", "Used python", "Moved off AWS", "Used Kubernetes"),
    *("Hashed with SHA-256", "Hashed with SHA-512", "Worked for 3M Company", "Sold 3M\u2019s tape"),
    *("Worked for ACME", "Worked for Acme", "Worked at Tallgrass Logistics", "Met Google"),
    *("Ran in Jan 2020", "Ran in July 2025", "Ran in 2025 with 2025 rows", "Moved 14\u200b jobs"),
    *("Led a team at Google", "Was promoted", "Moved cron/Airflow", "Moved Airflow-based jobs"),
]


@pytest.mark.parametrize("line", range(len(SWEEP)))
def test_over_a_sweep_of_wordings_the_page_reports_the_check_and_no_more(
    sweep: view.Built, line: int
) -> None:
    """Some 500 wordings a line. The state is `check_bullet`'s; a refusal always has a reason;
    every sentence is one of the few the page has; and each word it names stands whole in the
    line, refused when the check's findings hold it and accepted when they don't. Mutation:
    say "accepts" of a refused number, or leave a reason out -- fails."""
    built_text, facts = SWEEP[line][0], [sweep_facts()[s] for s in SWEEP[line][1]]
    tried = refused = 0
    for wording in _WORDINGS:
        answer = view.check(sweep, line, wording)
        shown, said = answer["line"], cast("str", answer["changed"])
        if not shown["edited"]:
            continue
        tried += 1
        findings = [f.detail for f in check_bullet(wording, facts)[1]]
        tokens = [m[2] for d in findings if (m := re.match(r"(?:claim )?(['\"])(.+?)\1", d))]
        where = (wording, said, findings)
        assert (shown["state"] == "refused") == bool(findings) == bool(shown["why"]), where
        refused += bool(findings)
        assert "U+" not in said and not _OF_THE_FACT.search(f"{said} {_unhinted(shown['hint'])}"), (
            where
        )
        numbers = [d for d in findings if "is not derivable" in d and "reads as an amount" not in d]
        assert bool(shown["hint"]) <= bool(numbers), where
        # The line's reasons are the sentence under the box, word for word.
        for why in shown["why"]:
            assert why in said or why.replace("The check could", "It could") in said, where
        told: list[str] = []
        for sentence in re.split(r"(?<=[^.][.])\s+(?=The |It |Whether )", said):
            found = _SAYS.fullmatch(sentence.removesuffix("."))
            assert found, (sentence, *where)
            for word in _named(found["accepts"]) if found["accepts"] else []:
                assert _whole_in(word, wording), (word, *where)
                assert word not in tokens, (word, *where)
            for word in _named(found["before"]) if found["before"] else []:
                assert _whole_in(word, built_text), (word, *where)
            for word in _named(found["refuses"]) if found["refuses"] else []:
                if word != "a number in this line":
                    assert _whole_in(word, wording), (word, *where)
                    assert any(t in word for t in tokens), (word, *where)
                told.append(word)
            told += [x for x in (found["month"], found["use"]) if x]
        assert bool(findings) == bool(told) or said == "The line is empty.", where
    assert tried >= 400 and refused >= 60, (tried, refused)


def test_no_text_the_page_can_show_says_that_a_word_is_in_a_fact(
    home: Path, sweep: view.Built
) -> None:
    """Three rounds of such sentences were false in three ways, so there are none. Read from
    the strings of the page's own code, and from pages whose build refused every kind of thing.
    Mutation: write "is in your fact" anywhere -- fails."""
    own: list[str] = []
    for source in ("view.py", "page.py", "server.py"):
        tree = ast.parse((ROOT / "core/receipts" / source).read_text(encoding="utf-8"))
        notes = {
            id(n.body[0].value)
            for n in ast.walk(tree)
            if isinstance(n, ast.Module | ast.ClassDef | ast.FunctionDef)
            and isinstance(n.body[0], ast.Expr)
        }
        own += [
            n.value
            for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in notes
        ]
    script = (ROOT / "core/receipts/page.js").read_text(encoding="utf-8")
    own += re.findall(r'"([^"\n]*)"', re.sub(r"(?m)//.*$", "", script))
    assert len(own) > 300  # premise: the strings were found
    of_it = [x for x in own if re.search(r"\b(?:in|from) your (?:\w+ )?facts?\b", x)]
    assert of_it == [RECORD_IT]

    doc = maya_doc("Awarded for moving 40 jobs to Kubernetes with Google in Jan 2020")
    doc = doc.model_copy(
        update={"identity": doc.identity.model_copy(update={"email": "maya@wrong.example"})}
    )
    doc.summary.append(Bullet(text="Backend student who wrote Python tests", sources=["coverage"]))
    doc.sections[0].entries[0].subheading = "Chief Engineer"
    doc.sections[0].entries[1].heading = "Elsewhere"
    doc.sections[-1] = Section(title="Skills", skills=["Python", "Kubernetes"])
    _rebuilt(home, doc)
    data = view.page_data(view.load(JOB))
    shown = [
        text
        for kind in ("lines", "heads", "parts")
        for v in data[kind]
        for text in (*v["why"], *v.get("notes", []), _unhinted(v.get("hint", "")), v["gloss"])
    ]
    assert sum(v["state"] == "refused" for k in ("lines", "heads", "parts") for v in data[k]) >= 5
    assert [x for x in [*shown, *data["failed"], data["standing"]] if _OF_THE_FACT.search(x)] == []
    heads = [v["why"] for v in data["heads"][:2]]
    assert heads == [
        ["The check could not match the title to the fact behind this heading."],
        ["The check could not match the name Elsewhere to the fact behind this heading."],
    ]


def _record_of(home: Path) -> dict[str, Any]:
    report = home / "outputs" / JOB / "draft" / "report.json"
    return cast("dict[str, Any]", json.loads(report.read_text("utf-8")))


def _with_record(home: Path, gate: str, verdict: str, findings: list[str]) -> dict[str, Any]:
    """The page of a build whose record says this of one gate."""
    record = _record_of(home)
    for outcome in record["outcomes"]:
        if outcome["gate"] == gate:
            outcome.update(verdict=verdict, findings=findings)
    record["verdict"] = verdict
    report = home / "outputs" / JOB / "draft" / "report.json"
    report.write_text(json.dumps(record), encoding="utf-8")
    return view.page_data(view.load(JOB))


def test_a_failed_style_check_stays_failed_when_its_brief_has_changed(home: Path) -> None:
    """The build failed on a phrase of the brief. The phrase then leaves the brief, and the
    brief its folder. Mutation: ask the style check again which findings fail -- the line
    turns "look at this"."""
    brief = home / "briefs" / "backend.yaml"
    brief.parent.mkdir(exist_ok=True)
    source = {"id": "a", "url": "https://example.com/x", "fetched_at": "2026-12-20T00:00:00Z"}
    source |= {"publisher": "Example", "title": "Hiring backend engineers", "kind": "employer"}
    held: dict[str, Any] = {
        "field": "backend",
        "built_at": "2026-12-20T00:00:00Z",
        "sources": [source],
        "phrases_to_avoid": ["swiftly"],
    }
    brief.write_text(json.dumps(held), encoding="utf-8")
    doc = maya_doc("Swiftly moved 14 reporting jobs from cron to Airflow")
    doc.brief = "backend"
    _rebuilt(home, doc)
    (style,) = [o for o in _record_of(home)["outcomes"] if o["gate"] == "style"]
    assert style["verdict"] == "fail" and "swiftly" in style["findings"][0].casefold()  # premise

    def stands() -> None:
        data = view.page_data(view.load(JOB))
        assert (
            data["lines"][0]["state"] == "refused" and data["standing"] == "One line was refused."
        )
        assert "swiftly" in data["lines"][0]["notes"][0].casefold()

    stands()
    brief.write_text(json.dumps({**held, "phrases_to_avoid": []}), encoding="utf-8")
    stands()
    brief.unlink()
    stands()
    # Reworded, the line is never simply backed: only a build can lift that refusal.
    again = view.check(view.load(JOB), 0, MIGRATED)["line"]
    assert again["state"] == "look" and again["notes"] == [REFUSED_BEFORE]


@pytest.mark.parametrize("gate", ["grounding", "claims", "roundtrip", "hidden", "skills", "style"])
def test_a_check_that_could_not_run_is_never_passed_over(home: Path, gate: str) -> None:
    """Its error stands in the open, above the resume. Mutation: leave it in the folded
    details, or say that nothing was refused -- fails."""
    data = _with_record(home, gate, "fail", ["gate raised ValueError: it broke"])
    (said,) = data["failed"]
    assert said.endswith("could not run, which counts as failed: ValueError: it broke")
    assert data["standing"] == "The build failed on something that is no one line."
    html = render(maya_doc(), data, "n")
    top = html[html.index('<header class="top">') : html.index("<details>")]
    assert "<span>The build failed on this:</span>" in top and said in top
    # The same for a failure with nothing said of it, and for a word no gate should use.
    for verdict in ("fail", "unheard-of"):
        (silent,) = _with_record(home, gate, verdict, [])["failed"]
        assert silent.endswith("failed, and the build does not say on what.")


def test_a_refusal_on_record_outlives_a_check_that_no_longer_finds_it(home: Path) -> None:
    """The record says the line check refused line 1; asked again, it refuses nothing.
    Mutation: judge the line as built by asking again alone -- it turns "backed"."""
    label = maya_doc().statements()[1][0]
    found = f"{label}: unresolved_number: '81%' is not derivable from the cited facts"
    data = _with_record(home, "grounding", "fail", [found])
    line = data["lines"][1]
    assert line["state"] == "refused" and data["failed"] == []
    assert line["why"] == ["The check could not match 81% to your fact."]
    again = view.check(view.load(JOB), 1, "Raised test coverage of the billing module to 81%")
    assert again["line"]["state"] == "look" and again["line"]["notes"] == [REFUSED_BEFORE]


@pytest.mark.parametrize(
    "skill", ["Kubernetes", 'It\'s "K" 8s', "Tab\\ular", "two  spaces", "C' is", "caf\u00e9 x"]
)
def test_a_refused_skill_is_marked_whatever_its_name_holds(home: Path, skill: str) -> None:
    """Mutation: read the name out of the finding with a pattern -- a quote cuts it short,
    and the page says that nothing was refused."""
    doc = maya_doc()
    doc.sections[-1] = Section(title="Skills", skills=["Python", skill])
    _rebuilt(home, doc)
    assert _record_of(home)["verdict"] == "fail"  # premise
    data = view.page_data(view.load(JOB))
    assert data["parts"][1]["state"] == "refused"
    assert "could not match the skill" in data["parts"][1]["why"][0]
    assert "refused" in data["standing"]


def test_a_failure_with_no_place_goes_to_the_open_list(home: Path) -> None:
    """Whatever a gate says that names nothing on the page. Mutation: drop it, or fold it
    away -- fails."""
    for gate, finding in [
        ("claims", "skill 'Rust' is backed by no confirmed fact"),
        ("claims", "identity phone '555-0100' is not an entity of any confirmed links fact"),
        ("claims", "entry 1 (Tallgrass Logistics): bullet 99 is odd"),
        ("claims", "entry 9 (Elsewhere): header cites no fact"),
        ("grounding", "document has no bullets to ground"),
        ("hidden", "white_text: 3 characters"),
        ("style", "something new: a rule this page has not heard of"),
    ]:
        data = _with_record(home, gate, "fail", [finding])
        assert data["failed"] == [finding], (gate, finding)
        assert data["standing"] == "The build failed on something that is no one line."
        _with_record(home, gate, "pass", [])


def test_nothing_was_refused_is_said_only_of_a_record_without_a_failure(home: Path) -> None:
    said = "Nothing was refused or questioned. That does not make it true."
    _rebuilt(home, maya_doc())  # a new build has no reading, so no line is questioned
    assert view.page_data(view.load(JOB))["standing"] == said
    record = _record_of(home)
    record["verdict"] = "fail"  # and not one gate says why
    report = home / "outputs" / JOB / "draft" / "report.json"
    report.write_text(json.dumps(record), encoding="utf-8")
    data = view.page_data(view.load(JOB))
    assert data["standing"] != said and data["failed"] == [
        "The build failed, and does not say on what."
    ]


def test_what_was_read_is_said_without_pointing_at_a_list_that_is_not_there(
    page: Receipts,
) -> None:
    said = data_of(html_of(page, enter(page)))["reading"]
    assert said == (
        "Claude Opus read each line beside its fact. It can be wrong, and it can miss changes."
    )
    take(JOB, "".join(f"{n} | no change seen\n" for n in range(1, 8)), ask(JOB).id, "sonnet")
    nothing = view.page_data(view.load(JOB))["reading"]
    assert nothing.endswith(
        " It questioned nothing. It can miss changes, so read the lines yourself."
    )


def test_a_report_that_leaves_out_a_check_or_says_nothing_is_not_read_as_a_pass(
    home: Path,
) -> None:
    """Mutation: go by the report's own "pass" -- the page says that nothing was refused."""
    report = home / "outputs" / JOB / "draft" / "report.json"
    whole = _record_of(home)
    for left in ([], [o for o in whole["outcomes"] if o["gate"] != "style"]):
        report.write_text(json.dumps({**whole, "outcomes": left}), encoding="utf-8")
        data = view.page_data(view.load(JOB))
        assert len(data["failed"]) == 7 - len(left)
        assert data["failed"][-1] == "The build's report leaves out the check of the wording."
        assert data["standing"] == "The build failed on something that is no one line."
    report.write_text(json.dumps(whole), encoding="utf-8")
    # An empty finding is no blank bullet.
    for gate in ("claims", "style", "grounding"):
        (said,) = _with_record(home, gate, "fail", ["", "  "])["failed"]
        assert said.endswith("failed, and the build does not say on what.")
        _with_record(home, gate, "pass", [])
    label = maya_doc().statements()[1][0]
    line = _with_record(home, "grounding", "fail", [f"{label}: "])["lines"][1]
    assert line["why"] == ["The check refused this line and does not say why."]


def test_the_reason_stands_under_the_state_and_a_long_fact_stays_open() -> None:
    """Read from the script; a browser run tries the same. The reason a line was marked is
    drawn once, from the line as built, above everything that moves while typing."""
    script = (ROOT / "core/receipts/page.js").read_text(encoding="utf-8")
    assert "reasons(line === null ? view : data.lines[line], reasonBox)" in script
    assert script.index("var reasonBox = slip") < script.index("var besideBox = slip")
    assert '"As built:"' in script
    for part in ('"aria-controls"', '"aria-expanded", whole[at]', '"Show less"', "whole = {}"):
        assert part in script
    assert "more.remove()" not in script
    # The slip stays on the screen when its line scrolls away, and still while it is typed in.
    assert 'window.addEventListener("scroll", place' in script and "place(true)" in script
    assert "document.fonts.ready.then(place)" in script


def test_a_warning_beside_a_failure_marks_its_own_line_only(home: Path) -> None:
    """The style check fails on a stock phrase in one line and only warns about another's
    first word. Mutation: take "failed" from the whole check -- the summary turns refused."""
    doc = maya_doc()
    doc.summary.append(Bullet(text="Backend student who wrote Python tests", sources=["coverage"]))
    doc.sections[0].entries[0].bullets[1] = Bullet(
        text="Results-driven team player who raised test coverage from 52% to 81%",
        sources=["coverage"],
    )
    _rebuilt(home, doc)
    record = json.loads((home / "outputs" / JOB / "draft" / "report.json").read_text("utf-8"))
    (style,) = [o for o in record["outcomes"] if o["gate"] == "style"]
    assert style["verdict"] == "fail" and len(style["findings"]) >= 2  # premise: both kinds
    data = view.page_data(view.load(JOB))
    summary, stock = data["lines"][0], data["lines"][2]
    assert summary["state"] == "look" and "may be a name" in summary["notes"][0]
    assert stock["state"] == "refused" and stock["why"] == []
    assert "The build refuses the stock phrase \u201cteam player\u201d." in stock["notes"]
    assert data["standing"] == "One line was refused."

    # The note on a sentence's first word is the build's, and a new wording keeps it.
    again = view.check(view.load(JOB), 0, "Backend student who wrote Python tests.")["line"]
    assert again["state"] == "look"
    assert again["notes"] == [
        "It opens with \u201cBackend\u201d, which may be a name. If it is one, take it out or "
        "cite the fact that states it."
    ]
    plain_start = view.check(view.load(JOB), 0, "Wrote Python tests as a student")["line"]
    assert plain_start["notes"] == [] and plain_start["state"] == "backed"


def test_a_failed_contact_line_and_skill_are_marked_and_pointed_at(home: Path) -> None:
    """What the build refused that is no line of prose stands open, on the part of the page
    it is about. Mutation: leave such findings in the folded details -- fails."""
    doc = maya_doc()
    doc = doc.model_copy(
        update={"identity": doc.identity.model_copy(update={"email": "maya@wrong.example"})}
    )
    doc.sections[-1] = Section(title="Skills", skills=["Python", "Kubernetes"])
    doc.sections[1] = doc.sections[1].model_copy(update={"title": "Things I Made"})
    _rebuilt(home, doc)
    serving = receipts.start(JOB)
    try:
        html = html_of(serving, enter(serving))
    finally:
        serving.stop()
    data = data_of(html)
    contact, skills = data["parts"]
    assert contact["where"] == "Contact line" and contact["state"] == "refused"
    assert contact["why"] == [
        "The check could not match the email maya@wrong.example to your contact fact."
    ]
    assert "Maya Okafor" in "".join(t for t, _ in contact["facts"][0]["segments"])
    assert skills["where"] == "Skills, the list" and skills["state"] == "refused"
    assert skills["why"][0] == (
        "The check could not match the skill Kubernetes to your confirmed facts."
    )
    top = html[html.index('<header class="top">') : html.index("<details>")]
    assert "Some lines were refused." in top
    assert '<a href="#p0" data-state="refused">Contact line</a> (refused)' in top
    assert '<a href="#p1" data-state="refused">Skills, the list</a> (refused)' in top
    # A failure that names no line is said above the resume, not folded away.
    title = "The section title \u201cThings I Made\u201d is not one callback knows."
    assert data["failed"] == [title]
    assert f"<span>The build also failed on this:</span></p><ul><li>{title}</li></ul>" in top
    parts = [x for x in lines_of(html) if x["id"].startswith("p")]
    assert [(x["state"], x["word"]) for x in parts] == [("refused", "refused")] * 2


def test_a_heading_is_not_refused_for_what_one_of_its_lines_cites(home: Path) -> None:
    """Mutation: hang every finding that opens with the entry's name on its heading."""
    _rebuilt(home, maya_doc(MIGRATED, ("tickets",)))
    data = view.page_data(view.load(JOB))
    assert data["heads"][0]["state"] == "backed" and data["heads"][0]["why"] == []
    first = data["lines"][0]
    assert first["state"] == "refused"
    assert "It cites a fact that does not belong to this entry." in first["notes"]


def test_a_page_left_open_says_when_the_build_or_the_facts_have_moved_on(
    page: Receipts, home: Path
) -> None:
    """Mutation: go on answering from the build the page was opened on -- fails."""
    cookie = enter(page)
    origin = f"http://127.0.0.1:{page.port}"
    asked = json.dumps({"line": 0, "text": MIGRATED.replace("14", "40")}).encode()
    assert STALE not in html_of(page, cookie)
    _rebuilt(home, maya_doc("Moved 5 reporting jobs from cron to Airflow"))
    assert f'<p class="stale" role="alert">{REBUILT}</p>' in html_of(page, cookie)
    status, headers, body = request(
        page, "POST", "/check", cookie=cookie, origin=origin, body=asked
    )
    assert status == 409 and headers["content-type"] == "application/json"
    assert json.loads(body) == {"stale": REBUILT}
    # There is a newer build to show, so nothing asks for another one.
    assert "Run callback receipts again to see it." in REBUILT
    assert "Build again" not in REBUILT
    # Changed since and not built from: then a build comes first.
    draft = home / "outputs" / JOB / "draft" / "resume.yaml"
    draft.write_text(draft.read_text("utf-8").replace("Moved 5", "Moved 6"), encoding="utf-8")
    assert f'<p class="stale" role="alert">{STALE}</p>' in html_of(page, cookie)
    assert "Build again, then run callback receipts again." in STALE


def test_changed_facts_are_noticed_by_an_open_page(page: Receipts) -> None:
    cookie = enter(page)
    assert check(page, cookie, 0, MIGRATED)["line"]["state"] == "look"
    facts = load_facts()
    save_facts({k: v for k, v in facts.items() if k != "airflow"})
    status, _, body = request(
        page,
        "POST",
        "/check",
        cookie=cookie,
        origin=f"http://127.0.0.1:{page.port}",
        body=json.dumps({"line": 0, "text": "Migrated 15 reporting jobs"}).encode(),
    )
    assert status == 409 and json.loads(body) == {"stale": STALE}


@pytest.mark.parametrize(
    ("model", "said"),
    [
        ("sonnet", "Claude Sonnet read the lines. A model other than Opus may miss more."),
        (None, "Claude has not read these lines beside your facts, so none is questioned."),
    ],
)
def test_who_read_the_lines_is_said_in_plain_sight_when_it_was_not_opus(
    home: Path, model: str | None, said: str
) -> None:
    """A page with no questioned line means less then. Mutation: say it only in the folded
    details -- fails."""
    _rebuilt(home, maya_doc())  # a new build has no reading
    if model:
        answer = "".join(f"{n} | no change seen\n" for n in range(1, 8))
        take(JOB, answer, ask(JOB).id, model)
    serving = receipts.start(JOB)
    try:
        html = html_of(serving, enter(serving))
    finally:
        serving.stop()
    top = html[html.index('<header class="top">') : html.index("<details>")]
    assert f'<p class="reader">{said}</p>' in top


def test_the_script_never_keeps_a_state_beside_a_wording_it_was_not_about() -> None:
    """Read from the script: what it does when no answer comes, when two lines are typed in
    at once, and when the clipboard is refused. A browser run tries the same by hand."""
    script = (ROOT / "core/receipts/page.js").read_text(encoding="utf-8")
    assert 'state: "unchecked"' in script and 'word: "not checked"' in script
    assert "settle(line, unchecked(line, text), GONE)" in script
    assert "settle(line, unchecked(line, text), got.stale)" in script
    # "Still here to copy" is true: a wording that could not be checked can be copied.
    assert "It is still here to copy." in script
    assert script.count("undo.disabled = !view.edited;") == 2
    # An emptied line is no wording to take away.
    assert script.count("copyIt.disabled = !view.edited || !view.text;") == 2
    assert "return now[id].text.trim();" in script
    assert "edited: true" in script
    # One wait and one count per line, so typing in a second line cancels nothing in the first.
    assert (
        "timers[line] = window.setTimeout" in script
        and "asked[line] = (asked[line] || 0) + 1" in script
    )
    assert "if (back && back.focus) back.focus();" in script
    # What the check said comes back with a wording that is opened again, and the hint once.
    assert "if (view.edited) tell(view, result);" in script and script.count("view.hint") == 2
    # The legend claims nothing about what is unlit.
    assert "Blue: same word." in script and "Wavy: what the check refused." in script
    assert "not lit" not in script and "leaves out" not in script
    style = (ROOT / "core/receipts/page.css").read_text(encoding="utf-8")
    assert ".first a {\n    display: inline-block;\n    padding: 11px 0;\n  }" in style
    # Back to the line as built, or typed so: the page's own copy of it, asked of nobody.
    assert 'settle(line, data.lines[line], "This is the line as it was built.")' in script
    # The notice stands above the resume as soon as an answer brings it, not on a reload.
    assert "banner(got.stale)" in script
    assert "overflow-anchor: none;" in style
    assert "text-decoration: underline solid var(--accent);" in style
    assert "window.scrollBy(0, moved)" in script
