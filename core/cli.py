"""Command-line entry point for callback."""

from __future__ import annotations

import argparse
import re
import sys
import warnings
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, NoReturn, TextIO, cast

from core import __version__
from core.errors import RecordMended, explain, load_yaml

if TYPE_CHECKING:
    from core.discovery.fetch import Fetcher
    from core.discovery.store import PageSource


_ABOUT = """\
Turns your resume into one written for a job, and checks it: a number, date, known tool or
name in it that none of your confirmed facts backs is refused.

In Claude Code you type none of this but `facts confirm`: say "tailor my resume to this job"."""

_ORDER = """\
in order:
  callback import resume.pdf          read the resume you have
  callback facts add drafted.yaml     add the facts drafted from it
  callback facts confirm              say which are right, in your own terminal
  callback build resume.yaml --job x  make the PDF and check it
  callback copy x                     put it beside the resume you started from
  callback receipts x                 see each line beside its fact, and try another wording

`callback <command> --help` says more about one. What is stored, and where: docs/privacy.md"""

_TRACKER = """\
Finds postings on employers' own boards, sorts them, and keeps track of what you sent and what
came back. Making and checking a resume needs none of it. The word `tracker` may be left out:
`callback watch` is the same as `callback tracker watch`."""


class _Parser(argparse.ArgumentParser):
    """argparse, without its habit of listing every command there is at whoever mistypes one."""

    def error(self, message: str) -> NoReturn:
        unknown = re.match(r"argument <command>: invalid choice: '?([^']*?)'? \(", message)
        if unknown:
            message = f"there is no command {unknown[1]!r}: `{self.prog} --help` lists them"
        super().error(message)


if TYPE_CHECKING:
    Subparsers = argparse._SubParsersAction[_Parser]  # pyright: ignore[reportPrivateUsage]


class _Unlisted:
    """Registers commands that work and that the parser's own help leaves out."""

    def __init__(self, sub: Subparsers) -> None:
        self._sub = sub

    def add_parser(self, name: str, *, help: str) -> argparse.ArgumentParser:
        # argparse lists a command only when it is given `help`.
        return self._sub.add_parser(name, description=help)


class _Listed:
    """Registers commands that the parser's help lists."""

    def __init__(self, sub: Subparsers) -> None:
        self._sub = sub

    def add_parser(self, name: str, *, help: str) -> argparse.ArgumentParser:
        return self._sub.add_parser(name, help=help, description=help)


if TYPE_CHECKING:
    Commands = _Listed | _Unlisted


def build_parser() -> argparse.ArgumentParser:
    """The commands: the few a resume or letter needs, and the rest under `tracker`.

    Every tracker command is also registered at the top, unlisted, under the
    name it always had, so scripts, permission lists and the messages that
    name one keep working.
    """
    parser = _Parser(
        prog="callback",
        description=_ABOUT,
        epilog=_ORDER,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"callback {__version__}")
    parser.set_defaults(handler=None)

    sub = parser.add_subparsers(dest="command", metavar="<command>", title="commands")
    listed = _Listed(sub)

    imp = listed.add_parser(
        "import", help="read the resume PDF you have, screening it for hidden text"
    )
    imp.add_argument("file", type=Path)
    imp.set_defaults(handler=_cmd_import)

    _add_fact_commands(listed)
    _add_profile_command(listed)

    build = listed.add_parser("build", help="make a resume PDF and run every check on it (a draft)")
    which = build.add_mutually_exclusive_group(required=True)
    which.add_argument("doc", type=Path, nargs="?", help="resume document (YAML)")
    which.add_argument(
        "--last-passed",
        action="store_true",
        help="build the last version that passed again, in place of the job's draft, "
        "which is kept in a file",
    )
    build.add_argument("--job", required=True, help="job id: lowercase letters, digits, hyphens")
    build.set_defaults(handler=_cmd_build)

    copy = listed.add_parser(
        "copy",
        help="put a finished resume, with a short report, in the folder you started from",
    )
    copy.add_argument("job", help="job id of a built draft")
    copy.add_argument(
        "--to",
        type=Path,
        default=None,
        help="a folder, or a file in it (default: where the imported resume is)",
    )
    copy.set_defaults(handler=_cmd_copy)

    receipts = listed.add_parser(
        "receipts",
        help="open a page, on this computer only, that shows each line of a built resume "
        "beside its fact and checks a new wording as you type it",
    )
    receipts.add_argument("job", help="job id of a built draft")
    receipts.add_argument(
        "--no-open", action="store_true", help="print the link and leave the browser alone"
    )
    receipts.set_defaults(handler=_cmd_receipts)

    letter = listed.add_parser(
        "letter", help="make a cover letter and check it against your facts and the posting"
    )
    letter.add_argument("doc", type=Path, help="cover letter (YAML)")
    letter.set_defaults(handler=_cmd_letter)

    export = listed.add_parser(
        "export", help="print a resume document as plain text, for forms that take pasted text"
    )
    export.add_argument("doc", type=Path, help="resume document (YAML)")
    export.set_defaults(handler=_cmd_export)

    tracker = sub.add_parser(
        "tracker",
        help="find postings and keep track of applications: `callback tracker --help`",
        description=_TRACKER,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    tracker.set_defaults(handler=None, shown=tracker)
    grouped = tracker.add_subparsers(
        dest="tracker_command", metavar="<command>", title="tracker commands"
    )

    delete_all = listed.add_parser(
        "delete-all", help="permanently remove everything under the private data directory"
    )
    delete_all.set_defaults(handler=_cmd_delete_all)

    # The skill's step, not a person's: it needs a second Claude session to answer.
    again = _Unlisted(sub).add_parser(
        "read-again",
        help="print what a fresh Claude session reads to find lines whose meaning may have "
        "changed, or take its answer",
    )
    again.add_argument("job", help="job id of a built draft")
    again.add_argument(
        "--answer", type=Path, default=None, help="a file holding the answer, word for word"
    )
    again.add_argument(
        "--asked-id", default=None, help="with --answer: the id printed with the text it answers"
    )
    again.add_argument(
        "--model", default=None, help="with --answer: the model that gave it, such as opus"
    )
    again.set_defaults(handler=_cmd_read_again)

    init = _Unlisted(sub).add_parser(
        "init", help="create the private data directory, as every command that needs it does"
    )
    init.set_defaults(handler=_cmd_init)

    for commands in (_Listed(grouped), _Unlisted(sub)):
        _add_discovery_commands(commands)
        _add_writing_commands(commands)
        _add_application_commands(commands)
        _add_note_commands(commands)
    return parser


def _add_discovery_commands(sub: Commands) -> None:
    """Register postings, profiles and triage: finding what to apply to."""
    targets = sub.add_parser("targets", help="the companies whose job boards to watch")
    targets_sub = targets.add_subparsers(dest="targets_command", required=True)
    t_add = targets_sub.add_parser("add", help="watch a company's Greenhouse, Lever or Ashby board")
    t_add.add_argument("company")
    t_add.add_argument("--ats", required=True, choices=["greenhouse", "lever", "ashby", "hn"])
    t_add.add_argument("--board", required=True, help="the board name in the company's job URLs")
    t_add.set_defaults(handler=_cmd_targets_add)
    targets_sub.add_parser("list", help="list watched companies").set_defaults(
        handler=_cmd_targets_list
    )

    criteria = sub.add_parser("criteria", help="which posting titles a watch keeps")
    criteria.add_argument("--include", required=True, help="comma-separated title terms")
    criteria.add_argument(
        "--require", default="", help="comma-separated terms a title must also contain one of"
    )
    criteria.add_argument("--exclude", default="", help="comma-separated title terms to skip")
    criteria.set_defaults(handler=_cmd_criteria)

    sub.add_parser("watch", help="poll watched boards for new matching postings").set_defaults(
        handler=_cmd_watch
    )

    postings = sub.add_parser("postings", help="discovered postings")
    postings_sub = postings.add_subparsers(dest="postings_command", required=True)
    p_list = postings_sub.add_parser("list", help="list stored postings, newest first")
    p_list.add_argument(
        "--days", type=int, default=None, help="only those first seen this recently"
    )
    p_list.set_defaults(handler=_cmd_postings_list)
    p_resolve = postings_sub.add_parser(
        "resolve",
        help="fetch the posting behind a Greenhouse, Lever or Ashby URL, or an employer's "
        "careers page that publishes schema.org JobPosting data",
    )
    p_resolve.add_argument("url")
    p_resolve.add_argument("--company", required=True)
    p_resolve.set_defaults(handler=_cmd_postings_resolve)
    p_add = postings_sub.add_parser(
        "add", help="store a posting no watch can read, such as a research programme"
    )
    p_add.add_argument("--company", required=True)
    p_add.add_argument("--title", required=True)
    p_add.add_argument("--url", required=True)
    p_add.add_argument("--text-file", required=True, type=Path, help="the posting's text")
    p_add.add_argument(
        "--deadline",
        help="YYYY-MM-DD (23:59 local time) or an ISO date and time; "
        "a re-add keeps the deadline unless a new one is given",
    )
    p_add.add_argument(
        "--location",
        default="",
        help="where the role is, which a city tier reads; a re-add keeps it unless a new one "
        "is given",
    )
    p_add.set_defaults(handler=_cmd_postings_add)
    p_take = postings_sub.add_parser("take", help="save a posting as the posting for a job")
    p_take.add_argument("posting_id")
    p_take.add_argument("--job", required=True)
    p_take.set_defaults(handler=_cmd_postings_take)

    triage = sub.add_parser(
        "triage",
        help="rank stored postings: knockouts last whatever their tier, then by your priority "
        "tiers, then by evidenced technologies and freshness",
    )
    triage.add_argument(
        "--days", type=int, default=None, help="only postings first seen this recently"
    )
    triage.add_argument("--limit", type=int, default=20)
    triage.set_defaults(handler=_cmd_triage)

    elig = sub.add_parser("eligibility", help="check a saved posting for knockout requirements")
    elig.add_argument("job", help="job id of a posting saved in inbox/")
    elig.set_defaults(handler=_cmd_eligibility)

    fit_cmd = sub.add_parser(
        "fit",
        help="a saved posting's knockouts, and which technologies it names that your "
        "confirmed facts back",
    )
    fit_cmd.add_argument("job", help="job id of a posting saved in inbox/")
    fit_cmd.set_defaults(handler=_cmd_fit)

    sub.add_parser(
        "agenda",
        help="what to do next: interviews to prepare, postings to take, quiet applications",
    ).set_defaults(handler=_cmd_agenda)


def _add_profile_command(sub: Commands) -> None:
    """Register the profile: the page limit, and what eligibility is judged against."""
    profile = sub.add_parser(
        "profile",
        help="how many pages your resume may run to, and what a posting is judged against",
    )
    profile.add_argument(
        "--work-authorization", help='e.g. "US citizen", "F-1, will need sponsorship"'
    )
    profile.add_argument("--graduation", help='expected graduation, e.g. "May 2028"')
    profile.add_argument(
        "--degree", choices=["high school", "associate", "bachelor", "master", "phd"]
    )
    profile.add_argument("--pages", type=int, help="how many pages a resume may run to (default 1)")
    profile.add_argument(
        "--seasons", help='terms you can intern in, comma-separated, e.g. "summer"'
    )
    profile.add_argument("--max-weeks", type=int, help="the longest internship you can take")
    profile.set_defaults(handler=_cmd_profile)


def _add_writing_commands(sub: Commands) -> None:
    """Register templates, briefs, answers and outreach notes."""
    templates = sub.add_parser(
        "template", help="reuse a document that passed as the starting point for the next one"
    )
    templates_sub = templates.add_subparsers(dest="template_command", required=True)
    t_save = templates_sub.add_parser("save", help="save a job's gated draft under a name")
    t_save.add_argument("job")
    t_save.add_argument("--name", required=True)
    t_save.set_defaults(handler=_cmd_template_save)
    templates_sub.add_parser("list", help="list saved templates").set_defaults(
        handler=_cmd_template_list
    )
    t_use = templates_sub.add_parser("use", help="copy a template into a job's draft")
    t_use.add_argument("name")
    t_use.add_argument("--job", required=True)
    t_use.add_argument("--overwrite", action="store_true", help="replace an existing draft")
    t_use.set_defaults(handler=_cmd_template_use)

    brief = sub.add_parser("brief", help="the field briefs a draft is written and checked against")
    brief_sub = brief.add_subparsers(dest="brief_command", required=True)
    brief_sub.add_parser("list", help="list the briefs there are").set_defaults(
        handler=_cmd_brief_list
    )
    b_show = brief_sub.add_parser("show", help="print a brief's claims and exemplars")
    b_show.add_argument("field")
    b_show.set_defaults(handler=_cmd_brief_show)
    b_check = brief_sub.add_parser("check", help="check a brief's sources, citations and exemplars")
    b_check.add_argument("field")
    b_check.set_defaults(handler=_cmd_brief_check)

    answers = sub.add_parser(
        "answers", help="check free-text application-form answers and write them paste-ready"
    )
    answers.add_argument("doc", type=Path, help="answers (YAML)")
    answers.set_defaults(handler=_cmd_answers)

    outreach = sub.add_parser(
        "outreach", help="check a short note to someone at the company, and print it"
    )
    outreach.add_argument("doc", type=Path, help="outreach note (YAML)")
    outreach.set_defaults(handler=_cmd_outreach)


def _add_application_commands(sub: Commands) -> None:
    """Register sealing, applying and recording outcomes."""
    fin = sub.add_parser(
        "finalize", help="seal a gated draft into final/ and record it in the ledger"
    )
    fin.add_argument("job")
    fin.add_argument("--accept-warnings", action="store_true")
    fin.set_defaults(handler=_cmd_finalize)
    ver = sub.add_parser("verify", help="check a sealed document, and the ledger, for changes")
    ver.add_argument("job", nargs="?", help="job id; omit to check only the ledger")
    ver.set_defaults(handler=_cmd_verify)

    interview = sub.add_parser(
        "interview", help="build an interview prep pack from exactly what you sent"
    )
    interview.add_argument("job")
    interview.set_defaults(handler=_cmd_interview)

    gaps_cmd = sub.add_parser(
        "gaps", help="technologies eligible postings ask for that your facts do not back"
    )
    gaps_cmd.add_argument("--days", type=int, default=None)
    gaps_cmd.set_defaults(handler=_cmd_gaps)

    app = sub.add_parser(
        "apply",
        help="build the application packet for a gated draft and record it (never submits)",
    )
    app.add_argument("job", help="job id of a built draft")
    app.add_argument("--company", required=True)
    app.add_argument("--title", required=True)
    app.add_argument("--location", default="")
    app.add_argument("--url", default="")
    app.add_argument("--source", required=True, help="greenhouse, lever, linkedin, handshake, ...")
    app.add_argument(
        "--accept-warnings", action="store_true", help="apply although the gates warned"
    )
    app.add_argument(
        "--refresh",
        action="store_true",
        help="rebuild the packet for a job already recorded, after improving its draft",
    )
    app.add_argument(
        "--role-family", default=None, help="one of `callback notes families`, for `insights`"
    )
    app.set_defaults(handler=_cmd_apply)

    outcome = sub.add_parser("outcome", help="record what happened to an application")
    outcome.add_argument("job")
    outcome.add_argument(
        "kind",
        choices=["viewed", "callback", "interview", "offer", "rejected", "ghosted", "withdrew"],
    )
    outcome.set_defaults(handler=_cmd_outcome)

    void = sub.add_parser("void", help="remove the record of an application never submitted")
    void.add_argument("job")
    void.set_defaults(handler=_cmd_void)

    applications = sub.add_parser("applications", help="list recorded applications")
    applications.set_defaults(handler=_cmd_applications)

    fun = sub.add_parser(
        "funnel",
        help="reply, callback and offer rates by where you applied, and stale applications",
    )
    fun.set_defaults(handler=_cmd_funnel)
    sub.add_parser(
        "insights",
        help="what happened to what was sent, by template, role family and cited fact (counts)",
    ).set_defaults(handler=_cmd_insights)


def _add_fact_commands(sub: Commands) -> None:
    """Register facts, which only the candidate confirms."""
    facts = sub.add_parser("facts", help="add, list and confirm the facts a resume may use")
    facts_sub = facts.add_subparsers(dest="facts_command", required=True)
    add = facts_sub.add_parser("add", help="add facts from a YAML list (they start unconfirmed)")
    add.add_argument("file", type=Path)
    add.add_argument(
        "--replace",
        action="store_true",
        help="replace a stored draft of the same id (never a confirmed or retired fact)",
    )
    add.set_defaults(handler=_cmd_facts_add)
    check = facts_sub.add_parser(
        "check", help="what a bullet quoting each fact as written would fail on"
    )
    check.add_argument("ids", nargs="*", help="fact ids (default: every fact in use or waiting)")
    check.set_defaults(handler=_cmd_facts_check)
    listing = facts_sub.add_parser("list", help="list stored facts")
    listing.add_argument(
        "--unconfirmed", action="store_true", help="only facts still waiting for an answer"
    )
    listing.set_defaults(handler=_cmd_facts_list)
    conf = facts_sub.add_parser(
        "confirm",
        help="review your facts, a job or project at a time; must be run by you in a terminal",
    )
    conf.add_argument(
        "ids", nargs="*", help="fact ids (default: every unconfirmed fact not yet declined)"
    )
    conf.add_argument(
        "--include-declined", action="store_true", help="also offer the facts answered no before"
    )
    conf.set_defaults(handler=_cmd_facts_confirm)
    ret = facts_sub.add_parser(
        "retire",
        help="take facts out of use for good; must be run by the candidate in a terminal",
    )
    ret.add_argument("ids", nargs="+", help="the facts to retire")
    ret.set_defaults(handler=_cmd_facts_retire)
    gh = facts_sub.add_parser(
        "github",
        help="draft unconfirmed project facts from your public GitHub repositories, to a file",
    )
    gh.add_argument("user", help="your GitHub username")
    gh.set_defaults(handler=_cmd_facts_github)


def _add_note_commands(sub: Commands) -> None:
    """Register notes, which only the candidate activates."""
    notes = sub.add_parser(
        "notes", help="standing preferences, goals and constraints every session should know"
    )
    notes_sub = notes.add_subparsers(dest="notes_command", required=True)
    n_list = notes_sub.add_parser("list", help="list active notes")
    n_list.add_argument("--all", action="store_true", help="include proposed and retired notes")
    n_list.set_defaults(handler=_cmd_notes_list)
    n_prop = notes_sub.add_parser(
        "propose", help="record a note for the candidate to activate; it does nothing until then"
    )
    n_prop.add_argument("kind", choices=["preference", "goal", "constraint", "context"])
    n_prop.add_argument("text", help="the candidate's own words, at most 200 characters")
    n_prop.add_argument(
        "--context",
        default=None,
        help="what the note arose from, as a label such as job:acme-ml-intern",
    )
    n_prop.set_defaults(handler=_cmd_notes_propose)
    n_act = notes_sub.add_parser(
        "activate", help="activate a note; must be run by the candidate in a terminal"
    )
    n_act.add_argument("id")
    n_act.set_defaults(handler=_cmd_notes_activate)
    n_ret = notes_sub.add_parser("retire", help="set a note aside; it can be activated again")
    n_ret.add_argument("id")
    n_ret.set_defaults(handler=_cmd_notes_retire)
    n_fam = notes_sub.add_parser(
        "families", help="show, or with --set replace, the role families applications sort into"
    )
    n_fam.add_argument("--set", dest="families", default=None, help="comma-separated names")
    n_fam.set_defaults(handler=_cmd_notes_families)


def _fetcher() -> Fetcher:
    """The network fetcher; a single place tests replace."""
    from core.discovery.fetch import HttpFetcher

    return HttpFetcher()


def _page_fetcher() -> PageSource:
    """The careers-page fetcher; a single place tests replace."""
    from core.discovery.page import PageFetcher

    return PageFetcher()


def _discovery_errors() -> tuple[type[Exception], ...]:
    from pydantic import ValidationError

    from core.discovery.fetch import DiscoveryError
    from core.paths import OutsideHomeError

    return (DiscoveryError, ValidationError, OSError, OutsideHomeError)


def _cmd_targets_add(args: argparse.Namespace) -> int:
    from core.discovery.store import Target, add_target
    from core.paths import ensure_home

    ensure_home()
    try:
        added = add_target(Target(company=args.company, ats=args.ats, board=args.board))
    except _discovery_errors() as exc:
        print(f"callback targets add: {explain(exc)}", file=sys.stderr)
        return 3
    print(f"{'watching' if added else 'already watching'} {args.company} ({args.ats}:{args.board})")
    return 0


def _cmd_targets_list(_args: argparse.Namespace) -> int:
    from core.discovery.store import load_targets

    try:
        for t in load_targets():
            print(f"{t.company:<30} {t.ats}:{t.board}")
    except _discovery_errors() as exc:
        print(f"callback targets list: {explain(exc)}", file=sys.stderr)
        return 3
    return 0


def _cmd_criteria(args: argparse.Namespace) -> int:
    from core.discovery.store import Criteria, save_criteria
    from core.paths import ensure_home

    def terms(raw: str) -> list[str]:
        return [t.strip() for t in raw.split(",") if t.strip()]

    ensure_home()
    try:
        save_criteria(
            Criteria(
                include=terms(args.include),
                require=terms(args.require),
                exclude=terms(args.exclude),
            )
        )
    except _discovery_errors() as exc:
        print(f"callback criteria: {explain(exc)}", file=sys.stderr)
        return 3
    return 0


def _cmd_watch(_args: argparse.Namespace) -> int:
    from datetime import UTC, datetime

    from core.discovery.store import watch

    try:
        result = watch(_fetcher(), now=datetime.now(tz=UTC))
    except _discovery_errors() as exc:
        print(f"callback watch: {explain(exc)}", file=sys.stderr)
        return 3
    for p in result.new:
        print(f"NEW  {p.id:<40} {p.company} / {p.title}  [{p.location}]")
    for target, message in result.errors:
        print(f"callback watch: could not read {target.company}: {message}", file=sys.stderr)
    print(f"{len(result.new)} new posting(s)")
    # Its own code: 1 means "warn" for the gate commands.
    return 4 if result.errors else 0


def _cmd_postings_list(args: argparse.Namespace) -> int:
    from datetime import UTC, datetime, timedelta

    from core.discovery.store import load_postings

    try:
        postings = sorted(load_postings().values(), key=lambda p: p.first_seen, reverse=True)
    except _discovery_errors() as exc:
        print(f"callback postings list: {explain(exc)}", file=sys.stderr)
        return 3
    now = datetime.now(tz=UTC)
    for p in postings:
        age = now - p.first_seen
        if args.days is not None and age > timedelta(days=args.days):
            continue
        print(f"{age.days:>3}d  {p.id:<40} {p.company} / {p.title}  [{p.location}]")
    return 0


def _cmd_postings_resolve(args: argparse.Namespace) -> int:
    from datetime import UTC, datetime

    from core.discovery.store import resolve
    from core.paths import ensure_home

    ensure_home()
    try:
        found = resolve(
            args.url,
            args.company,
            _fetcher(),
            now=datetime.now(tz=UTC),
            pages=_page_fetcher(),
        )
    except _discovery_errors() as exc:
        print(f"callback postings resolve: {explain(exc)}", file=sys.stderr)
        return 3
    print(f"{found.id}  {found.company} / {found.title}")
    return 0


def _cmd_postings_add(args: argparse.Namespace) -> int:
    from datetime import UTC, datetime

    from core.discovery.store import add_manual, parse_deadline
    from core.paths import ensure_home

    ensure_home()
    try:
        deadline = parse_deadline(args.deadline) if args.deadline else None
        text = cast("Path", args.text_file).read_text(encoding="utf-8")
        now = datetime.now(tz=UTC)
        found = add_manual(
            args.company, args.title, args.url, text, deadline, now=now, location=args.location
        )
    except (*_discovery_errors(), UnicodeDecodeError) as exc:
        print(f"callback postings add: {explain(exc)}", file=sys.stderr)
        return 3
    print(f"{found.id}  {found.company} / {found.title}")
    if found.deadline is not None:
        print(f"deadline {found.deadline.isoformat()}")
        if found.deadline < now:
            print(
                f"callback postings add: warning: the deadline {found.deadline.isoformat()} "
                "has already passed; the agenda lists a deadline for only 7 days after it passes",
                file=sys.stderr,
            )
    return 0


def _cmd_postings_take(args: argparse.Namespace) -> int:
    from core.discovery.store import take

    try:
        path = take(args.posting_id, args.job)
    except _discovery_errors() as exc:
        print(f"callback postings take: {explain(exc)}", file=sys.stderr)
        return 3
    print(f"posting saved to {path}")
    return 0


def _cmd_profile(args: argparse.Namespace) -> int:
    from core.paths import ensure_home
    from core.triage import Profile, load_profile, save_profile

    ensure_home()
    try:
        current = load_profile()
        updates = {
            k: v
            for k, v in (
                ("work_authorization", args.work_authorization),
                ("graduation", args.graduation),
                ("degree", args.degree),
                ("resume_pages", args.pages),
                # An empty list clears them: `--seasons ""`.
                (
                    "seasons",
                    None
                    if args.seasons is None
                    else [s.strip() for s in args.seasons.split(",") if s.strip()],
                ),
                ("max_weeks", args.max_weeks),
            )
            if v is not None
        }
        # Validated, not copied: `model_copy` would store a page limit of 0.
        profile = Profile.model_validate({**current.model_dump(), **updates})
        save_profile(profile)
    except (ValueError, OSError) as exc:
        print(f"callback profile: {explain(exc)}", file=sys.stderr)
        return 3
    for key, value in profile.model_dump().items():
        if key == "tiers":
            value = ", ".join(t.name for t in profile.tiers) or None
        elif key == "seasons":
            value = ", ".join(profile.seasons) or None
        print(f"{key:<20} {value if value is not None else '(not set)'}")
    return 0


def _print_eligibility(eligibility: object) -> None:
    from core.triage import Eligibility

    assert isinstance(eligibility, Eligibility)
    for f in eligibility.findings:
        print(f"  {f.level.upper():<9} {f.rule}: {f.reason}")
        print(f'            "{f.quote[:160]}"')


def _cmd_triage(args: argparse.Namespace) -> int:
    from datetime import UTC, datetime, timedelta

    from core.discovery.store import load_postings
    from core.profile.store import StoreError, load_facts
    from core.triage import OTHER_TIER, load_profile, rank

    now = datetime.now(tz=UTC)
    try:
        postings = list(load_postings().values())
        profile = load_profile()
        facts = load_facts()
    except (*_discovery_errors(), StoreError, ValueError) as exc:
        print(f"callback triage: {explain(exc)}", file=sys.stderr)
        return 3
    if args.days is not None:
        postings = [p for p in postings if now - p.first_seen <= timedelta(days=args.days)]
    width = max((len(t.name) for t in profile.tiers), default=0)
    width = max(width, len(OTHER_TIER)) if profile.tiers else 0
    for r in rank(postings, profile, facts, now=now)[: args.limit]:
        have, missing = r.coverage
        # The tier is the first thing the order is decided by, so it is shown
        # first; with no tiers set the output is as it always was.
        tier = f"{r.tier:<{width}}  " if profile.tiers else ""
        print(
            f"{tier}{r.score:>6.2f}  {r.eligibility.verdict:<9} {r.age_days:>3}d  "
            f"{r.posting.company} / {r.posting.title}  [{r.posting.id}]"
        )
        if have or missing:
            evidenced, gaps = ", ".join(have) or "-", ", ".join(missing) or "-"
            print(f"        evidenced: {evidenced}   missing: {gaps}")
        _print_eligibility(r.eligibility)
    return 0


def _cmd_eligibility(args: argparse.Namespace) -> int:
    from core.paths import resolve_inside
    from core.triage import check_eligibility, load_profile

    try:
        text = resolve_inside(f"inbox/{args.job}.md").read_text(encoding="utf-8")
        eligibility = check_eligibility(text, load_profile())
    except (OSError, ValueError) as exc:
        print(f"callback eligibility: {explain(exc)}", file=sys.stderr)
        return 3
    print(eligibility.verdict.upper())
    _print_eligibility(eligibility)
    return {"eligible": 0, "stretch": 0, "unknown": 1, "knockout": 2}[eligibility.verdict]


def _cmd_fit(args: argparse.Namespace) -> int:
    from core.paths import resolve_inside
    from core.profile.store import StoreError, load_facts
    from core.triage import fit, load_profile

    try:
        text = resolve_inside(f"inbox/{args.job}.md").read_text(encoding="utf-8")
        result = fit(text, load_profile(), load_facts())
    except (OSError, ValueError, StoreError) as exc:
        print(f"callback fit: {explain(exc)}", file=sys.stderr)
        return 3
    print(f"{result.eligibility.verdict.upper()}  {result.coverage:.0%} of what it names")
    _print_eligibility(result.eligibility)
    for tech, fids in result.evidenced:
        print(f"  have     {tech}  ({', '.join(fids)})")
    for tech in result.missing:
        print(f"  missing  {tech}")
    return {"eligible": 0, "stretch": 0, "unknown": 1, "knockout": 2}[result.eligibility.verdict]


def _cmd_agenda(_args: argparse.Namespace) -> int:
    from datetime import UTC, datetime

    from core.agenda import agenda, render
    from core.apply import ApplyError, load_applications
    from core.discovery.store import load_postings
    from core.profile.store import StoreError, load_facts
    from core.triage import load_profile

    try:
        result = agenda(
            list(load_postings().values()),
            load_applications(),
            load_profile(),
            load_facts(),
            now=datetime.now(tz=UTC),
        )
    except (ApplyError, StoreError, OSError, ValueError) as exc:
        print(f"callback agenda: {explain(exc)}", file=sys.stderr)
        return 3
    print(render(result))
    return 0


def _cmd_template_save(args: argparse.Namespace) -> int:
    from core.templates import TemplateError, save

    try:
        out = save(args.job, args.name)
    except (TemplateError, OSError) as exc:
        print(f"callback template save: {explain(exc)}", file=sys.stderr)
        return 3
    print(f"saved {out}")
    return 0


def _cmd_template_list(_args: argparse.Namespace) -> int:
    from core.templates import listing

    templates = listing()
    for template in templates:
        print(f"{template.name:<24} {template.bytes_:>6} bytes")
    if not templates:
        print("no templates saved; `callback template save <job> --name <name>`")
    return 0


def _cmd_brief_list(_args: argparse.Namespace) -> int:
    from core.briefs import listing

    fields = listing()
    for field in fields:
        print(field)
    if not fields:
        print("no briefs yet; a resume can be built without one")
    return 0


def _cmd_brief_check(args: argparse.Namespace) -> int:
    from datetime import UTC, datetime

    from core.briefs import BriefError, check_brief, load_brief

    try:
        report = check_brief(load_brief(args.field), now=datetime.now(tz=UTC))
    except BriefError as exc:
        print(f"callback brief check: {explain(exc)}", file=sys.stderr)
        return 3
    print(report.verdict.upper())
    for finding in (*report.fails, *report.warns):
        print(f"  {finding}")
    return {"pass": 0, "warn": 1, "fail": 2}[report.verdict]


def _cmd_brief_show(args: argparse.Namespace) -> int:
    from datetime import UTC, datetime

    from core.briefs import BriefError, check_brief, load_brief

    try:
        brief = load_brief(args.field)
    except BriefError as exc:
        print(f"callback brief show: {explain(exc)}", file=sys.stderr)
        return 3
    report = check_brief(brief, now=datetime.now(tz=UTC))
    if report.verdict == "fail":
        print(
            "callback brief show: this brief fails its check; "
            f"run `callback brief check {args.field}`",
            file=sys.stderr,
        )
        return 2
    sources = {s.id: f"{s.publisher}, {s.title}" for s in brief.sources}
    print(f"# {brief.field} (built {brief.built_at.date().isoformat()}; check: {report.verdict})")
    for warning in report.warns:
        print(f"  warning: {warning}")
    print("\n## What screeners in this field look for")
    for claim in brief.claims:
        print(f"- {claim.text} [{sources[claim.source]}]")
    print("\n## Exemplars: imitate the structure, never the words")
    for ex in brief.exemplars:
        print(f"- ({ex.kind}) {ex.text}\n  why: {ex.why} [{sources[ex.source]}]")
    if brief.phrases_to_avoid:
        print("\n## Phrases this field reads as filler")
        print(", ".join(brief.phrases_to_avoid))
    return 0


def _cmd_template_use(args: argparse.Namespace) -> int:
    from core.templates import TemplateError, use

    try:
        used = use(args.name, args.job, overwrite=args.overwrite)
    except (TemplateError, OSError) as exc:
        print(f"callback template use: {explain(exc)}", file=sys.stderr)
        return 3
    out = used.path
    print(f"{out}\nEdit it for this posting, then run `callback build {out} --job {args.job}`.")
    if used.replaced:
        print(f"the version this replaced is kept in {used.replaced}")
    if used.passed and used.passed != used.replaced:
        print(f"the last version that passed is kept in {used.passed}")
    return 0


def _cmd_answers(args: argparse.Namespace) -> int:
    from core.answers import AnswersError, build_answers
    from core.gates import GROUNDING_PASSED, headline
    from core.profile.store import StoreError, load_facts_judged

    try:
        result, out_dir = build_answers(args.doc, *load_facts_judged())
    except (AnswersError, StoreError, OSError) as exc:
        print(f"callback answers: {explain(exc)}", file=sys.stderr)
        return 3
    print(f"{headline(result.verdict)}  {out_dir / 'answers.md'}")
    if result.verdict == "pass":
        print(f"  {GROUNDING_PASSED}")
    for finding in result.findings:
        print(f"  {finding}")
    return 0 if result.verdict == "pass" else 2


def _cmd_outreach(args: argparse.Namespace) -> int:
    import yaml
    from pydantic import ValidationError

    from core.gates import GROUNDING_PASSED, headline
    from core.outreach import Outreach, check_outreach, render_outreach
    from core.paths import resolve_inside
    from core.profile.store import StoreError, load_facts

    try:
        doc = Outreach.model_validate(load_yaml(args.doc.read_text(encoding="utf-8")))
        posting = resolve_inside(f"inbox/{doc.job_id}.md").read_text(encoding="utf-8")
        result = check_outreach(doc, load_facts(), posting)
    except (OSError, yaml.YAMLError, ValidationError, StoreError) as exc:
        print(f"callback outreach: {explain(exc)}", file=sys.stderr)
        return 3
    print(render_outreach(doc))
    print(f"\n{headline(result.verdict)}", file=sys.stderr)
    if result.verdict == "pass":
        print(GROUNDING_PASSED, file=sys.stderr)
    for finding in result.findings:
        print(f"  {finding}", file=sys.stderr)
    return 0 if result.verdict == "pass" else 2


def _cmd_finalize(args: argparse.Namespace) -> int:
    from datetime import UTC, datetime

    from core.finalize import FinalizeError, finalize

    try:
        final = finalize(args.job, now=datetime.now(tz=UTC), accept_warnings=args.accept_warnings)
    except (FinalizeError, OSError) as exc:
        print(f"callback finalize: {explain(exc)}", file=sys.stderr)
        return 3
    print(f"sealed: {final}")
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    from core.finalize import verify, verify_ledger

    problems = (verify(args.job) if args.job else []) + verify_ledger()
    for problem in problems:
        print(f"CHANGED  {problem}")
    if not problems:
        print("unchanged since sealed" if args.job else "ledger intact")
    return 2 if problems else 0


def _cmd_interview(args: argparse.Namespace) -> int:
    from core.apply import ApplyError
    from core.interview import InterviewError, prepare

    try:
        path = prepare(args.job)
    except (ApplyError, InterviewError, OSError) as exc:
        print(f"callback interview: {explain(exc)}", file=sys.stderr)
        return 3
    print(f"prep pack: {path}")
    return 0


def _cmd_gaps(args: argparse.Namespace) -> int:
    from datetime import UTC, datetime, timedelta

    from core.apply import ApplyError, load_applications
    from core.discovery.store import load_postings
    from core.insights import rejected_postings
    from core.profile.store import StoreError, load_facts
    from core.triage import gaps, load_profile, named_by

    try:
        postings = list(load_postings().values())
        if args.days is not None:
            cutoff = datetime.now(tz=UTC) - timedelta(days=args.days)
            postings = [p for p in postings if p.first_seen >= cutoff]
        found = gaps(postings, load_profile(), load_facts())
        texts, missing = rejected_postings(load_applications())
    except (*_discovery_errors(), StoreError, ApplyError, ValueError) as exc:
        print(f"callback gaps: {explain(exc)}", file=sys.stderr)
        return 3
    rejected = named_by([tech for tech, _ in found], texts)
    if found:
        print(f"{'postings':>8}  {'rejections':>10}  technology")
    for tech, count in found:
        print(f"{count:>8}  {rejected[tech]:>10}  {tech}")
    if missing:
        print(f"rejected with no saved posting, so not counted: {', '.join(missing)}")
    return 0


def _cmd_apply(args: argparse.Namespace) -> int:
    from datetime import UTC, datetime

    from pydantic import ValidationError

    from core.apply import ApplyError, Target, apply

    try:
        target = Target(
            job_id=args.job,
            company=args.company,
            title=args.title,
            location=args.location,
            url=args.url,
            source=args.source,
        )
        packet = apply(
            target,
            now=datetime.now(tz=UTC),
            accept_warnings=args.accept_warnings,
            refresh=args.refresh,
            role_family=args.role_family,
        )
    except (ApplyError, ValidationError, OSError) as exc:
        print(f"callback apply: {explain(exc)}", file=sys.stderr)
        return 3
    print(f"packet: {packet}")
    for item in sorted(packet.iterdir()):
        print(f"  {item.name}")
    where = f" at {target.url}" if target.url else ""
    print(f"callback does not submit applications: submit this packet yourself{where}.")
    return 0


def _cmd_outcome(args: argparse.Namespace) -> int:
    from datetime import UTC, datetime

    from core.apply import ApplyError, record_outcome

    try:
        record_outcome(args.job, args.kind, now=datetime.now(tz=UTC))
    except ApplyError as exc:
        print(f"callback outcome: {explain(exc)}", file=sys.stderr)
        return 3
    print(f"recorded {args.kind} for {args.job}")
    return 0


def _cmd_void(args: argparse.Namespace) -> int:
    from datetime import UTC, datetime

    from core.apply import ApplyError, void_application

    try:
        void_application(args.job, now=datetime.now(tz=UTC))
    except (ApplyError, OSError) as exc:
        print(f"callback void: {explain(exc)}", file=sys.stderr)
        return 3
    print(f"voided {args.job}: its application record is removed")
    return 0


def _cmd_funnel(_args: argparse.Namespace) -> int:
    from datetime import UTC, datetime

    from core.apply import ApplyError, load_applications
    from core.funnel import funnel, render

    try:
        applications = load_applications()
    except ApplyError as exc:
        print(f"callback funnel: {explain(exc)}", file=sys.stderr)
        return 3
    if not applications:
        print("no applications recorded yet")
        return 0
    print(render(funnel(applications, now=datetime.now(tz=UTC))))
    return 0


def _cmd_insights(_args: argparse.Namespace) -> int:
    from core.apply import ApplyError, load_applications
    from core.insights import insights, render
    from core.recurring import recurring
    from core.recurring import render as render_recurring

    # First, and whatever else is missing: it matters before any application.
    print(render_recurring(recurring()))
    print()
    try:
        applications = load_applications()
    except ApplyError as exc:
        print(f"callback insights: {explain(exc)}", file=sys.stderr)
        return 3
    if not applications:
        print("no applications recorded yet")
        return 0
    print(render(insights(applications)))
    return 0


def _cmd_applications(_args: argparse.Namespace) -> int:
    from collections import Counter

    from core.apply import ApplyError, load_applications

    try:
        applications = load_applications()
    except ApplyError as exc:
        print(f"callback applications: {explain(exc)}", file=sys.stderr)
        return 3
    for a in applications:
        latest = a.outcomes[-1].kind if a.outcomes else "no response yet"
        when = f"{a.submitted_at:%Y-%m-%d}"
        print(f"{when}  {a.job_id:<24} {a.company} / {a.title}  [{a.source}]  {latest}")
    by_source = Counter(a.source for a in applications)
    summary = ", ".join(f"{n} {source}" for source, n in by_source.most_common())
    print(f"{len(applications)} application(s){': ' + summary if summary else ''}")
    return 0


def _cmd_letter(args: argparse.Namespace) -> int:
    from core.buildcmd import BuildError
    from core.gates import GROUNDING_PASSED, headline
    from core.letter.cmd import build_letter
    from core.profile.store import StoreError
    from core.resume.io import DocumentError

    try:
        result = build_letter(args.doc)
    except (BuildError, DocumentError, StoreError, OSError) as exc:
        print(f"callback letter: {explain(exc)}", file=sys.stderr)
        return 3
    print(
        f"{headline('fail' if result.findings else 'pass')}  {result.out_dir / 'cover-letter.pdf'}"
    )
    if not result.findings:
        print(f"  {GROUNDING_PASSED}")
    for finding in result.findings:
        print(f"  {finding}")
    return result.exit_code


def _cmd_export(args: argparse.Namespace) -> int:
    from core.export.text import check_text_export, to_text
    from core.resume.io import DocumentError, load_doc

    try:
        doc = load_doc(args.doc)
    except (DocumentError, OSError) as exc:
        print(f"callback export: {explain(exc)}", file=sys.stderr)
        return 3
    text = to_text(doc)
    verdict, missing = check_text_export(doc, text)
    sys.stdout.write(text)
    for field in missing:
        print(f"callback export: lost in the text export: {field}", file=sys.stderr)
    return 0 if verdict == "pass" else 2


def _github_fetcher() -> Fetcher:
    """The GitHub API fetcher; a single place tests replace."""
    from core.discovery.fetch import HttpFetcher
    from core.profile.github import GITHUB_API

    return HttpFetcher(frozenset({GITHUB_API}))


def _cmd_facts_github(args: argparse.Namespace) -> int:
    import yaml

    from core.discovery.fetch import DiscoveryError
    from core.paths import ensure_home, resolve_inside, write_private
    from core.profile.github import fetch_drafts

    ensure_home()
    try:
        drafted = fetch_drafts(args.user, _github_fetcher())
    except DiscoveryError as exc:
        print(f"callback facts github: {explain(exc)}", file=sys.stderr)
        return 3
    for name, reason in drafted.skipped:
        print(f"skipped {name}: {reason}")
    if not drafted.facts:
        print("callback facts github: no repository could be drafted as a fact", file=sys.stderr)
        return 1
    out = resolve_inside(f"inbox/github-{args.user.lower()}.yaml")
    bodies = [f.model_dump(mode="json", exclude_none=True) for f in drafted.facts]
    write_private(out, yaml.safe_dump(bodies, sort_keys=False, allow_unicode=True))
    print(
        f"{len(drafted.facts)} draft fact(s) written to {out}. Read and correct them, then "
        f"`callback facts add {out}` and confirm each with `callback facts confirm`."
    )
    return 0


def _cmd_import(args: argparse.Namespace) -> int:
    from core.importcmd import import_resume
    from core.ingest.extract import ExtractionError

    try:
        done = import_resume(args.file)
    except (ExtractionError, OSError) as exc:
        print(f"callback import: {explain(exc)}", file=sys.stderr)
        return 3
    if done.hidden:
        print("HIDDEN CONTENT FOUND -- do not trust the extracted text as written:")
        print("\n".join(f"  {f}" for f in done.hidden))
    if done.unscreened:
        print("COULD NOT SCREEN -- these parts were not checked for hidden text:")
        print("\n".join(f"  {f}" for f in done.unscreened))
    if done.result.findings:
        print("Nothing from the file is shown here. Open it, and the text file below, and compare.")
    print(f"{done.result.pages} page(s) read; text written to {done.text_file}")
    if done.advice:
        print("Advice (never a verdict):")
        print("\n".join(f"  {g}" for g in done.advice))
    return 4 if done.result.findings else 0


def _print_fact_problems(problems: dict[str, list[str]], *, to: TextIO) -> None:
    for fid, details in problems.items():
        print(f"  {fid}: a bullet quoting this fact as written would fail", file=to)
        for detail in details:
            print(f"      {detail}", file=to)


def _cmd_facts_add(args: argparse.Namespace) -> int:
    from core.draftcheck import left_out, refusals
    from core.factscmd import add_from_file, check_facts
    from core.paths import ensure_home, expanded
    from core.profile.store import StoreError, load_facts
    from core.terminal import review_line

    try:
        ensure_home()
        added, rejected = add_from_file(expanded(args.file), replace=args.replace)
        problems = check_facts(added).problems if added else {}
        stored = load_facts()
        refused = refusals(added, stored) if added else {}
        missing = left_out(added, stored)
    except (StoreError, OSError) as exc:
        print(f"callback facts add: {explain(exc)}", file=sys.stderr)
        return 3
    print(f"added {len(added)} fact(s), all unconfirmed until you run `callback facts confirm`")
    for fid, reason in rejected:
        print(f"  refused {fid}: {reason}", file=sys.stderr)
    for fid, details in refused.items():
        print(f"  {fid}: a build would refuse this as drafted", file=sys.stderr)
        for detail in details:
            print(f"      {detail}", file=sys.stderr)
    if problems:
        _print_fact_problems(problems, to=sys.stderr)
    if problems or refused:
        print("  fix the file and add it again with --replace before confirming", file=sys.stderr)
    if missing:
        print("not on these facts; if the resume prints it, add it now with --replace:")
        for fid, fields in missing.items():
            print(f"  {fid}: {', '.join(fields)}")
    if added:
        print("once nothing is left to fix, the candidate reviews them all in their own terminal:")
        print(f"  {review_line()}")
    return 1 if rejected else 0


def _cmd_facts_check(args: argparse.Namespace) -> int:
    from core.factscmd import FactsError, check_facts
    from core.profile.store import StoreError

    try:
        result = check_facts(list(args.ids))
    except (FactsError, StoreError) as exc:
        print(f"callback facts check: {explain(exc)}", file=sys.stderr)
        return 3
    for fid, reason in result.not_checked.items():
        print(f"  {fid}: not checked: {reason}")
    count = len(result.checked)
    if not count:
        print("no fact was checked")
        return 0
    noun = "fact" if count == 1 else "facts"
    if not result.problems:
        print(f"{count} {noun} checked: each can be quoted as written")
        return 0
    print(f"{count} {noun} checked, {len(result.problems)} with findings:")
    _print_fact_problems(result.problems, to=sys.stdout)
    return 1


def _cmd_facts_list(args: argparse.Namespace) -> int:
    from core.factscmd import NO_FACTS, state
    from core.profile.store import load_facts

    facts = load_facts()
    if not facts:
        print(NO_FACTS)
    for fid, fact in facts.items():
        mark = state(fact)
        if args.unconfirmed and mark != "unconfirmed":
            continue
        mark = mark.upper() if mark == "unconfirmed" else mark
        print(f"{mark:<11} {fid:<24} {fact.kind:<18} {fact.text}")
    return 0


def _cmd_facts_confirm(args: argparse.Namespace) -> int:
    from core.factscmd import NO_FACTS, ConfirmError, confirm, state
    from core.paths import callback_home
    from core.profile.store import load_facts

    try:
        confirmed = confirm(list(args.ids), include_declined=args.include_declined)
    except ConfirmError as exc:
        print(f"callback facts confirm: {explain(exc)}", file=sys.stderr)
        return 3
    print(f"confirmed {len(confirmed)} fact(s)")
    facts = load_facts()
    waiting = sum(state(f) == "unconfirmed" for f in facts.values())
    if not facts:
        print(f"looked in {callback_home()}: {NO_FACTS}")
    elif waiting:
        print(f"{waiting} still waiting: run the same line again when you are ready")
    else:
        print("nothing is left to answer: go back to your chat and say you are done")
    return 0


def _cmd_facts_retire(args: argparse.Namespace) -> int:
    from core.factscmd import ConfirmError, retire

    try:
        retired = retire(list(args.ids))
    except ConfirmError as exc:
        print(f"callback facts retire: {explain(exc)}", file=sys.stderr)
        return 3
    print(f"retired {len(retired)} fact(s)")
    return 0


def _cmd_notes_list(args: argparse.Namespace) -> int:
    from core.notes import NoteError, load

    try:
        book = load()
    except NoteError as exc:
        print(f"callback notes list: {explain(exc)}", file=sys.stderr)
        return 3
    shown = [n for n in book.notes if args.all or n.status == "active"]
    if not shown:
        print("no notes" if args.all else "no active notes")
    for n in shown:
        status = "" if n.status == "active" else f" [{n.status}]"
        print(f"{n.id:<6} {n.kind:<10} {n.text}{status}")
    return 0


def _cmd_notes_activate(args: argparse.Namespace) -> int:
    from core.notes import NoteError, activate

    try:
        done = activate(args.id)
    except NoteError as exc:
        print(f"callback notes activate: {explain(exc)}", file=sys.stderr)
        return 3
    print(f"{args.id} is active" if done else f"{args.id} left as it was")
    return 0


def _cmd_notes_propose(args: argparse.Namespace) -> int:
    from datetime import UTC, datetime

    from core.notes import NoteError, propose
    from core.paths import ensure_home

    ensure_home()
    try:
        note = propose(args.kind, args.text, source_context=args.context, now=datetime.now(tz=UTC))
    except NoteError as exc:
        print(f"callback notes propose: {explain(exc)}", file=sys.stderr)
        return 3
    print(f"{note.id} is proposed and does nothing yet")
    print(f"to activate it, run in your own terminal: callback notes activate {note.id}")
    return 0


def _cmd_notes_retire(args: argparse.Namespace) -> int:
    from core.notes import NoteError, retire

    try:
        retire(args.id)
    except NoteError as exc:
        print(f"callback notes retire: {explain(exc)}", file=sys.stderr)
        return 3
    print(f"{args.id} is retired")
    return 0


def _cmd_notes_families(args: argparse.Namespace) -> int:
    from core.notes import NoteError, role_families, set_role_families

    try:
        if args.families is None:
            families = role_families()
        else:
            families = set_role_families([f.strip() for f in args.families.split(",") if f.strip()])
    except NoteError as exc:
        print(f"callback notes families: {explain(exc)}", file=sys.stderr)
        return 3
    print(", ".join(families) if families else "no role families")
    return 0


def _cmd_build(args: argparse.Namespace) -> int:
    from core.buildcmd import BuildError, build, put_back
    from core.gates import headline
    from core.profile.store import StoreError
    from core.resume.io import DocumentError

    try:
        result = put_back(args.job) if args.last_passed else build(args.doc, args.job)
    except (BuildError, DocumentError, StoreError, OSError) as exc:
        print(f"callback build: {explain(exc)}", file=sys.stderr)
        return 3
    print(f"{headline(result.report.verdict)}  {result.out_dir / 'resume.pdf'}")
    for outcome in result.report.outcomes:
        print(f"  {outcome.gate:<10} {outcome.shown}")
    print(f"report: {result.out_dir / 'report.md'}")
    print(f"{result.standing}.")
    if result.replaced:
        print(f"the version this replaced is kept in {result.replaced}")
    return result.exit_code


def _cmd_copy(args: argparse.Namespace) -> int:
    from core.copyout import CopyError, copy_out
    from core.profile.store import StoreError
    from core.resume.io import DocumentError

    try:
        copied = copy_out(args.job, args.to)
    except (CopyError, DocumentError, StoreError, OSError) as exc:
        print(f"callback copy: {explain(exc)}", file=sys.stderr)
        return 3
    print(f"resume: {copied.pdf}\nreport: {copied.report}\n\n{copied.text}", end="")
    return 0


def _cmd_receipts(args: argparse.Namespace) -> int:
    from core.profile.store import StoreError
    from core.receipts import ReceiptsError, serve
    from core.resume.io import DocumentError

    try:
        if args.no_open:
            serve(args.job, opener=None)
        else:
            serve(args.job)
    except (ReceiptsError, DocumentError, StoreError, OSError) as exc:
        print(f"callback receipts: {explain(exc)}", file=sys.stderr)
        return 3
    return 0


def _cmd_read_again(args: argparse.Namespace) -> int:
    from core.meaning import MeaningError, ask, section, take
    from core.profile.store import StoreError
    from core.resume.io import DocumentError

    try:
        if args.answer is None:
            asked = ask(args.job)
            print(asked.text, end="")
            # Apart from the text, which goes to the session word for word.
            print(f"hand the answer in with: --asked-id {asked.id}", file=sys.stderr)
        else:
            answer = args.answer.read_text(encoding="utf-8")
            reading = take(args.job, answer, args.asked_id, args.model)
            print("\n".join(section(reading)))
    except (MeaningError, DocumentError, StoreError, OSError, UnicodeDecodeError) as exc:
        print(f"callback read-again: {explain(exc)}", file=sys.stderr)
        return 3
    return 0


def _cmd_init(_args: argparse.Namespace) -> int:
    from core.paths import ensure_home

    home = ensure_home()
    print(f"initialised {home}")
    return 0


def _cmd_delete_all(_args: argparse.Namespace) -> int:
    from core.paths import delete_all

    for removed in delete_all():
        print(removed)
    return 0


@contextmanager
def _mended_said() -> Generator[None]:
    """Print each `RecordMended` once, as a sentence and not as a Python warning."""
    said: set[str] = set()
    with warnings.catch_warnings():
        others = warnings.showwarning

        def show(
            message: Warning | str,
            category: type[Warning],
            filename: str,
            lineno: int,
            file: TextIO | None = None,
            line: str | None = None,
        ) -> None:
            if not issubclass(category, RecordMended):
                others(message, category, filename, lineno, file, line)
            elif str(message) not in said:
                said.add(str(message))
                print(f"callback: {message}.", file=sys.stderr)

        warnings.simplefilter("always", RecordMended)
        warnings.showwarning = show
        yield


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.handler is None:
        getattr(args, "shown", parser).print_help()
        return 0
    from core.paths import OutsideHomeError
    from core.profile.store import StoreError

    # Piped output on Windows takes the system's code page, which has no letter
    # for most of the world's names. One it cannot write is escaped: a command
    # must not fail over its own message, least of all after doing its work.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="backslashreplace")
    try:
        with _mended_said():
            result: int = args.handler(args)
    except (StoreError, OSError, OutsideHomeError, UnicodeDecodeError) as exc:
        # What a command did not expect to meet: a data folder or a file that
        # cannot be used. Any other exception is a bug and keeps its traceback.
        print(f"callback: {explain(exc)}", file=sys.stderr)
        return 3
    return result


if __name__ == "__main__":
    raise SystemExit(main())
