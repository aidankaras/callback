"""Three made-up people for the guided path: a resume, and the facts drafted from it.

Each person is written once, as the entries of their resume. The imported PDF,
the drafted facts and the tailored document are all made from that, so a test
that follows a line from the PDF to the finished page compares one text with
itself. The PDF is laid out here and not by the project's own resume template:
what is imported should look like another tool's work.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.render.typst import compile_source

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_SECTION = {"education": "Education", "experience": "Experience", "project": "Projects"}


@dataclass(frozen=True)
class Line:
    """One line under an entry, with what its fact records beside the text."""

    text: str
    names: tuple[str, ...] = ()
    figures: Mapping[str, tuple[float, str | None]] = field(
        default_factory=dict[str, tuple[float, str | None]]
    )


@dataclass(frozen=True)
class Part:
    """One job, degree or project."""

    kind: str
    id: str
    organization: str
    title: str | None
    place: str | None
    start: str
    end: str | None
    lines: tuple[Line, ...]
    expected: bool = False

    def printed_start(self) -> str:
        return _month(self.start)

    def printed_end(self) -> str:
        if self.end is None:
            return "Present"
        return f"Expected {_month(self.end)}" if self.expected else _month(self.end)


@dataclass(frozen=True)
class Person:
    name: str
    city: str
    contacts: tuple[str, str, str]
    parts: tuple[Part, ...]
    skills: tuple[str, ...]
    # The review as this person types it: one answer for each part, and a "y" to
    # the ones they called wrong being read back.
    answers: tuple[str, ...]
    not_theirs: tuple[str, ...] = ()
    pages: int = 1
    verdict: str = "NOTHING FLAGGED"

    @property
    def source(self) -> str:
        return f"import:{self.name.casefold().replace(' ', '-')}.pdf"

    def groups(self) -> list[str]:
        """The heading of each part of the review, in the order it should come."""
        named = [", ".join(p for p in (part.title, part.organization) if p) for part in self.parts]
        return ["Your contact details", *named, "Skills you can list"]


def _month(iso: str) -> str:
    return f"{_MONTHS[int(iso[5:]) - 1]} {iso[:4]}"


def old_resume(person: Person, out: Path) -> None:
    """Print `person`'s current resume to `out`, as some other tool might have."""

    def text(value: str) -> str:
        return f"#text({json.dumps(value, ensure_ascii=False)})"

    rows = [text(person.name), text(" | ".join((person.city, *person.contacts)))]
    section = ""
    for part in person.parts:
        if _SECTION[part.kind] != section:
            section = _SECTION[part.kind]
            rows.append(text(section.upper()))
        header = [part.title, part.organization, part.place]
        rows.append(text(", ".join(h for h in header if h)))
        rows.append(text(f"{_month(part.start)} - {part.printed_end()}"))
        rows += [text(f"• {line.text}") for line in part.lines]
    rows += [text("SKILLS"), text(", ".join(person.skills))]
    page = '#set page(paper: "us-letter", margin: 1in)\n#set text(font: "Libertinus Serif", '
    compile_source(page + "size: 11pt, hyphenate: false)\n" + "\n\n".join(rows), out)


def drafted_facts(person: Person) -> list[dict[str, Any]]:
    """The facts a session drafts from the resume, in the order it prints them."""
    provenance = {"source": person.source, "trust": "import_unconfirmed"}
    contact = {
        "id": "contact",
        "kind": "links",
        "text": ", ".join((person.name, *person.contacts)),
        "location": person.city,
        "entities": [person.name, *person.contacts],
    }
    facts: list[dict[str, Any]] = [contact]
    for part in person.parts:
        dates: dict[str, Any] = {"start": part.start}
        if part.end:
            dates["end"] = part.end
        if part.expected:
            dates["expected"] = True
        header = {
            "id": part.id,
            "kind": part.kind,
            "text": f"{part.title} at {part.organization}" if part.title else part.organization,
            "organization": part.organization,
            "title": part.title,
            "location": part.place,
            "dates": dates,
        }
        facts.append({k: v for k, v in header.items() if v is not None})
        for n, line in enumerate(part.lines, 1):
            facts.append(
                {
                    "id": f"{part.id}-{n}",
                    "kind": "experience_detail",
                    "parent": part.id,
                    "text": line.text,
                    "entities": list(line.names),
                    "numbers": {k: {"value": v, "unit": u} for k, (v, u) in line.figures.items()},
                }
            )
    facts += [
        {"id": f"skill-{n}", "kind": "skill", "text": skill}
        for n, skill in enumerate(person.skills, 1)
    ]
    return [{**fact, "provenance": provenance} for fact in facts]


def tailored(person: Person) -> dict[str, Any]:
    """The resume document a session writes once the facts are confirmed."""
    email, phone, link = person.contacts
    sections: list[dict[str, Any]] = []
    for part in person.parts:
        if not sections or sections[-1]["title"] != _SECTION[part.kind]:
            sections.append({"title": _SECTION[part.kind], "entries": []})
        entry = {
            "heading": part.organization,
            "subheading": part.title,
            "location": part.place,
            "start": _month(part.start),
            "end": part.printed_end(),
            "sources": [part.id],
            "bullets": [
                {"text": line.text, "sources": [f"{part.id}-{n}"]}
                for n, line in enumerate(part.lines, 1)
            ],
        }
        sections[-1]["entries"].append({k: v for k, v in entry.items() if v is not None})
    listed = [s for s in person.skills if s not in person.not_theirs]
    sections.append({"title": "Skills", "skills": listed})
    identity = {"name": person.name, "location": person.city, "email": email, "phone": phone}
    return {"identity": {**identity, "links": [link]}, "sections": sections}


STUDENT = Person(
    name="Maya Okoro",
    city="Columbus, OH",
    contacts=("maya.okoro@example.com", "614-555-0142", "github.com/mayaokoro"),
    parts=(
        Part(
            "education",
            "school",
            "Lakeshore State University",
            "BS Computer Science",
            "Columbus, OH",
            "2023-08",
            "2027-05",
            (
                Line(
                    "GPA 3.6 on a 4.0 scale", ("GPA",), {"gpa": (3.6, None), "scale": (4.0, None)}
                ),
                Line("Coursework in databases, operating systems and ethics"),
            ),
            expected=True,
        ),
        Part(
            "experience",
            "helpdesk",
            "Lakeshore State University IT",
            "Help Desk Assistant",
            "Columbus, OH",
            "2024-09",
            None,
            (
                Line(
                    "Answer about 30 tickets a week in ServiceNow",
                    ("ServiceNow",),
                    {"tickets_a_week": (30, None)},
                ),
                Line("Wrote the VPN setup guide new students are sent", ("VPN",)),
            ),
        ),
        Part(
            "project",
            "tracker",
            "Campus Bus Tracker",
            None,
            None,
            "2025-01",
            "2025-04",
            (
                Line(
                    "Read bus positions from the city's open feed every 15 seconds in Python",
                    ("Python",),
                    {"seconds_between_reads": (15, None)},
                ),
                Line(
                    "Cut late position updates 40% by caching the feed in Redis",
                    ("Redis",),
                    {"late_updates_cut": (40, "%")},
                ),
            ),
        ),
    ),
    # Git and Linux are on no line of the resume: stated once, in the skills list.
    skills=("Python", "SQL", "Git", "Linux"),
    answers=("y", "y", "y", "y", "y"),
)

CAREER_CHANGER = Person(
    name="Tomas Reyes",
    city="Tucson, AZ",
    contacts=("tomas.reyes@example.com", "520-555-0117", "linkedin.com/in/tomas-reyes-example"),
    parts=(
        Part(
            "experience",
            "teacher",
            "Saguaro Middle School",
            "Science Teacher",
            "Tucson, AZ",
            "2017-08",
            "2025-06",
            (
                Line("Planned and taught earth science to seventh graders"),
                Line(
                    "Moved the department's lab records from paper to Google Sheets",
                    ("Google Sheets",),
                ),
                Line(
                    "Trained new teachers to run labs safely in Google Classroom",
                    ("Google Classroom",),
                ),
            ),
        ),
        Part(
            "experience",
            "pantry",
            "Desert Community Pantry",
            "Volunteer Coordinator",
            "Tucson, AZ",
            "2022-01",
            None,
            (
                Line("Schedule weekend volunteers in Airtable", ("Airtable",)),
                Line("Wrote the intake form families fill out in Spanish and English"),
            ),
        ),
        Part(
            "education",
            "degree",
            "Sonoran State College",
            "BA Geology",
            "Tucson, AZ",
            "2013-08",
            "2017-05",
            (),
        ),
    ),
    skills=("Google Sheets", "Airtable", "Tableau", "Lesson planning"),
    # One line of the drafted skills is wrong: they have only seen Tableau.
    answers=("y", "y", "y", "y", "3", "y"),
    not_theirs=("Tableau",),
    # Two true lines name no tool, size or result, and there is none to add.
    verdict="WARN",
)


def _job(
    fid: str, employer: str, title: str, place: str, start: str, end: str | None, *lines: Line
) -> Part:
    return Part("experience", fid, employer, title, place, start, end, lines)


TWO_PAGES = Person(
    name="Ingrid Solheim",
    city="Duluth, MN",
    contacts=("ingrid.solheim@example.com", "218-555-0168", "solheim-example.com/work"),
    parts=(
        _job(
            "ops",
            "Superior Freight Partners",
            "Director of Operations",
            "Duluth, MN",
            "2021-03",
            None,
            Line(
                "Run a yard, two warehouses and a dispatch desk of 64 people working in three "
                "shifts, with a budget of $11.5M a year",
                (),
                {
                    "people": (64, None),
                    "warehouses": (2, None),
                    "shifts": (3, None),
                    "budget": (11_500_000, "USD"),
                },
            ),
            Line(
                "Cut the average time a trailer waits at the dock from 94 minutes to 51 by booking "
                "arrival slots in Descartes",
                ("Descartes",),
                {"minutes_before": (94, None), "minutes_after": (51, None)},
            ),
            Line(
                "Moved the inventory count from a yearly shutdown to a weekly cycle count in SAP, "
                "so no shift closes for counting",
                ("SAP",),
            ),
            Line(
                "Rewrote the forklift certification course with the safety committee and brought "
                "recordable injuries from 9 a year down to 2",
                (),
                {"injuries_before": (9, None), "injuries_after": (2, None)},
            ),
            Line(
                "Negotiated the renewal of 7 carrier contracts and added a fuel clause that "
                "follows the posted diesel price each week",
                (),
                {"contracts": (7, None)},
            ),
        ),
        _job(
            "warehouse",
            "North Shore Paper",
            "Warehouse Manager",
            "Two Harbors, MN",
            "2015-06",
            "2021-02",
            Line(
                "Managed 28 people receiving, storing and shipping paper rolls for a mill that ran "
                "day and night through the whole year",
                (),
                {"people": (28, None)},
            ),
            Line(
                "Raised orders shipped complete and on time from 88% to 97% by fixing how short "
                "orders were flagged in Oracle",
                ("Oracle",),
                {"on_time_before": (88, "%"), "on_time_after": (97, "%")},
            ),
            Line(
                "Laid out a new storage floor of 40,000 square feet around how often each roll "
                "size moves, and moved in over a weekend",
                (),
                {"square_feet": (40_000, None)},
            ),
            Line(
                "Set up barcode scanning on Zebra handhelds, which ended the nightly job of typing "
                "paper pick lists into the system",
                ("Zebra",),
            ),
            Line(
                "Hired and trained 5 shift leads from the floor, 3 of whom now run warehouses of "
                "their own at other companies",
                (),
                {"shift_leads": (5, None), "now_managers": (3, None)},
            ),
        ),
        _job(
            "dispatch",
            "Lakehead Transit Supply",
            "Dispatch Supervisor",
            "Superior, WI",
            "2010-09",
            "2015-05",
            Line(
                "Planned daily routes for 22 drivers across northern Wisconsin and Minnesota, "
                "through winters that closed roads for days",
                (),
                {"drivers": (22, None)},
            ),
            Line(
                "Cut empty miles 18% in the first year by pairing deliveries with return pickups "
                "from the same towns along each route",
                (),
                {"empty_miles_cut": (18, "%")},
            ),
            Line(
                "Built the shared Excel board that showed every load, driver and delay on one "
                "screen, which the desk used until it closed",
                ("Excel",),
            ),
            Line(
                "Handled driver hours and vehicle inspection records for the DOT audit and passed "
                "it with no findings to correct",
                ("DOT",),
            ),
        ),
        _job(
            "clerk",
            "Lakehead Transit Supply",
            "Shipping Clerk",
            "Superior, WI",
            "2007-06",
            "2010-08",
            Line(
                "Prepared bills of lading and customs papers for about 45 shipments a day crossing "
                "into Ontario by truck and by rail",
                (),
                {"shipments_a_day": (45, None)},
            ),
            Line(
                "Found a repeated billing error in the freight invoices and recovered $62,000 the "
                "company had overpaid across two years",
                (),
                {"recovered": (62_000, "USD"), "years": (2, None)},
            ),
            Line(
                "Kept the parts counter open alone on Saturdays, entering each order in QuickBooks "
                "and closing out the register at night",
                ("QuickBooks",),
            ),
        ),
        _job(
            "yard",
            "Canal Park Marine Terminal",
            "Yard Lead",
            "Duluth, MN",
            "2003-04",
            "2007-05",
            Line(
                "Led a crew of 9 loading grain and steel onto lake freighters, planning each lift "
                "with the crane operator before the ship tied up",
                (),
                {"crew": (9, None)},
            ),
            Line(
                "Shortened the average load by 4 hours by staging cargo on the dock the evening "
                "before instead of the morning of",
                (),
                {"hours_saved": (4, None)},
            ),
            Line(
                "Kept the maintenance log for 14 forklifts and 2 cranes, and scheduled their "
                "service around the ships due in port",
                (),
                {"forklifts": (14, None), "cranes": (2, None)},
            ),
            Line(
                "Ran the winter layup for 6 seasons, storing equipment in October and having the "
                "yard ready when the ice went out",
                (),
                {"seasons": (6, None)},
            ),
            Line(
                "Taught the forklift course to 30 new hands and signed off each one on the dock "
                "after a full shift of supervised work",
                (),
                {"new_hands": (30, None)},
            ),
        ),
        _job(
            "coop",
            "Iron Range Food Cooperative",
            "Receiving Clerk",
            "Virginia, MN",
            "2000-06",
            "2003-03",
            Line(
                "Checked in 120 deliveries a week against purchase orders and sent back what was "
                "short, damaged or past its date",
                (),
                {"deliveries_a_week": (120, None)},
            ),
            Line(
                "Moved the cold room to a first in, first out layout and cut spoiled produce by "
                "35% over the following summer",
                (),
                {"spoilage_cut": (35, "%")},
            ),
            Line(
                "Wrote up the receiving steps on 8 cards posted at the dock door, which new clerks "
                "still learned from years later",
                (),
                {"cards": (8, None)},
            ),
            Line(
                "Counted the whole store twice a year with a team of 5 and brought the difference "
                "from the books under 1%",
                (),
                {"team": (5, None), "difference": (1, "%")},
            ),
        ),
        _job(
            "mail",
            "Mesabi Mail Services",
            "Mail Sorter",
            "Virginia, MN",
            "1998-06",
            "2000-05",
            Line(
                "Sorted 3,000 pieces a night by route and tray, and loaded the 4 trucks that left "
                "before dawn for towns across the Range",
                (),
                {"pieces_a_night": (3_000, None), "trucks": (4, None)},
            ),
            Line(
                "Relabelled the trays so that carriers could read them in the dark, and misrouted "
                "mail fell by 50% within a month",
                (),
                {"misrouted_cut": (50, "%")},
            ),
        ),
        Part(
            "project",
            "slots",
            "Dock Appointment System",
            "Project Lead",
            None,
            "2021-09",
            "2022-04",
            (
                Line(
                    "Ran the 6 month change from phone bookings to online slots, with a "
                    "paper fallback at each gate until all had moved",
                    (),
                    {"months": (6, None)},
                ),
                Line(
                    "Wrote the one page guide drivers get at the gate in English, French and "
                    "Ojibwe, and had 12 of them try it first",
                    (),
                    {"drivers_who_tried_it": (12, None)},
                ),
                Line(
                    "Tracked missed slots by carrier in Excel and shared the list each "
                    "Friday, which brought missed slots down from 31 a week to 6",
                    ("Excel",),
                    {"missed_before": (31, None), "missed_after": (6, None)},
                ),
            ),
        ),
        Part(
            "project",
            "racking",
            "Rack Safety Survey",
            "Site Lead",
            None,
            "2019-02",
            "2019-07",
            (
                Line(
                    "Inspected 1,150 pallet racks with an outside engineer and tagged the 74 "
                    "that had to be emptied for repair",
                    (),
                    {"racks": (1150, None), "tagged": (74, None)},
                ),
                Line(
                    "Fitted the repairs into the 5 weeks the mill runs slowest, so that no "
                    "order shipped late while an aisle was closed",
                    (),
                    {"weeks": (5, None)},
                ),
                Line(
                    "Set the monthly walk that replaced the yearly survey, with photos of "
                    "each bent upright kept in SharePoint",
                    ("SharePoint",),
                    {},
                ),
            ),
        ),
        Part(
            "project",
            "storm",
            "Winter Route Plan",
            "Author",
            None,
            "2013-08",
            "2014-03",
            (
                Line(
                    "Mapped 18 detours for the roads that close first in a storm and printed "
                    "them as cards that fit behind a truck visor",
                    (),
                    {"detours": (18, None)},
                ),
                Line(
                    "Agreed with 5 truck stops along the shore to hold parking for drivers "
                    "caught out overnight when the highway patrol shut a road",
                    (),
                    {"truck_stops": (5, None)},
                ),
                Line(
                    "Finished the season with 0 trucks stranded overnight on the road, "
                    "against 11 the winter before the cards",
                    (),
                    {"stranded_after": (0, None), "stranded_before": (11, None)},
                ),
            ),
        ),
        Part(
            "project",
            "school",
            "Forklift Night School",
            "Instructor",
            None,
            "2016-01",
            "2020-03",
            (
                Line(
                    "Taught a free evening course at the union hall for 140 people over 4 "
                    "years, most of them new to warehouses",
                    (),
                    {"people": (140, None), "years": (4, None)},
                ),
                Line(
                    "Borrowed 2 training trucks from a dealer each winter in return for "
                    "keeping up their service records through the season",
                    (),
                    {"trucks": (2, None)},
                ),
                Line(
                    "Placed 90 graduates in warehouse work within three months, by asking "
                    "employers what they looked for",
                    (),
                    {"graduates_placed": (90, None), "months": (3, None)},
                ),
            ),
        ),
        Part(
            "project",
            "drive",
            "Harbor Food Drive",
            "Organizer",
            None,
            "2009-10",
            "2012-12",
            (
                Line(
                    "Collected 26 tons of food across three winters by parking an empty "
                    "trailer outside the hockey rink on game nights",
                    (),
                    {"tons": (26, None), "winters": (3, None)},
                ),
                Line(
                    "Planned the sorting line so that 40 volunteers could empty and repack a "
                    "full trailer in a single Saturday morning",
                    (),
                    {"volunteers": (40, None)},
                ),
            ),
        ),
        Part(
            "education",
            "college",
            "Arrowhead Community College",
            "AAS Logistics",
            "Duluth, MN",
            "1998-08",
            "2000-05",
            (),
        ),
    ),
    skills=("SAP", "Oracle", "Descartes", "Excel", "Forklift certification", "Norwegian"),
    answers=("y",) * 15,
    pages=2,
)

PEOPLE = (STUDENT, CAREER_CHANGER, TWO_PAGES)
