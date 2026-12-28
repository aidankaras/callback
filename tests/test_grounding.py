from pathlib import Path
from typing import Any

import pytest
import yaml

from core.checks.grounding import (
    FindingKind,
    Verdict,
    check_bullet,
    check_document,
    checkable_entity_tokens,
)
from core.profile.models import Dates, Derivation, Fact, FactKind, Provenance, Quantity, Trust

PROV = Provenance(source="onboarding_answer", trust=Trust.USER_CONFIRMED)


def fact(fid: str, **kw: object) -> Fact:
    body: dict[str, object] = {
        "id": fid,
        "kind": FactKind.EXPERIENCE_DETAIL,
        "text": "x",
        "provenance": PROV,
    }
    body.update(kw)
    return Fact.model_validate(body)


# --- core cases -----------------------------------------------------------


def test_literal_number_passes() -> None:
    f = fact("a", numbers={"queue": Quantity(value=300)})
    verdict, findings = check_bullet("Cut the review queue to 300 items", [f])
    assert verdict is Verdict.PASS
    assert findings == []


def test_magnitude_form_of_a_literal_passes() -> None:
    f = fact("b", numbers={"records": Quantity(value=1_200_000)})
    verdict, findings = check_bullet("Processed 1.2M records nightly", [f])
    assert verdict is Verdict.PASS
    assert findings == []


@pytest.mark.parametrize(
    ("bullet", "stored", "unit"),
    [
        ("Processed 1.2M records", 1_234_000, None),
        ("Cut errors 33%", 33.33, "%"),
        ("Cut errors 44%", 43.7, "%"),
        ("Cut errors 98%", 97.6, "%"),
    ],
)
def test_a_rounded_restatement_passes(bullet: str, stored: float, unit: str | None) -> None:
    """Rounding at the claim's last printed digit is a true restatement.
    Mutation: compare by relative tolerance alone -- the first three fail."""
    f = fact("r", numbers={"n": Quantity(value=stored, unit=unit)})
    assert check_bullet(bullet, [f]) == (Verdict.PASS, [])


@pytest.mark.parametrize(
    ("bullet", "stored", "unit"),
    [
        ("Processed 1.3M records", 1_234_000, None),
        ("Cut errors 35%", 33.33, "%"),
        ("Cut errors 45%", 43.7, "%"),
    ],
)
def test_a_figure_the_source_does_not_round_to_fails(
    bullet: str, stored: float, unit: str | None
) -> None:
    f = fact("r", numbers={"n": Quantity(value=stored, unit=unit)})
    verdict, findings = check_bullet(bullet, [f])
    assert verdict is Verdict.FAIL
    assert [x.kind for x in findings] == [FindingKind.UNRESOLVED_NUMBER]


def test_derived_percentage_is_verified_not_rejected() -> None:
    f = fact(
        "c",
        numbers={"before": Quantity(value=500), "after": Quantity(value=300)},
        derived=[
            Derivation.model_validate(
                {"label": "cut", "op": "pct_change", "from": ["before", "after"]}
            )
        ],
    )
    verdict, findings = check_bullet("Cut review volume 40%", [f])
    assert verdict is Verdict.DERIVED_VERIFIED
    assert findings == []


def test_derived_percentage_with_the_wrong_arithmetic_fails() -> None:
    f = fact(
        "d",
        numbers={"before": Quantity(value=500), "after": Quantity(value=300)},
        derived=[
            Derivation.model_validate(
                {"label": "cut", "op": "pct_change", "from": ["before", "after"]}
            )
        ],
    )
    verdict, findings = check_bullet("Cut review volume 75%", [f])
    assert verdict is Verdict.FAIL
    assert findings[0].kind == "unresolved_number"


def test_headcount_from_enumerated_entities_passes() -> None:
    f = fact(
        "e",
        entities=["Ana", "Ben", "Cleo"],
        derived=[Derivation.model_validate({"label": "team", "op": "count", "from": ["entities"]})],
    )
    verdict, findings = check_bullet("Led 3 engineers through the migration", [f])
    assert verdict is Verdict.DERIVED_VERIFIED
    assert findings == []


def test_alias_of_a_cited_entity_passes() -> None:
    f = fact("f", entities=["PostgreSQL"])
    verdict, findings = check_bullet("Tuned Postgres query plans", [f])
    assert verdict is Verdict.ALIAS_MATCH
    assert findings == []


def test_date_range_spanning_two_cited_facts_passes() -> None:
    one = fact("g", dates=Dates(start="2024-06", end="2024-08"))
    two = fact("h", dates=Dates(start="2024-09", end="2025-05"))
    verdict, findings = check_bullet("Jun 2024 - May 2025: built the pipeline", [one, two])
    assert verdict is Verdict.PASS
    assert findings == []


def test_invented_metric_fails() -> None:
    f = fact("i", numbers={})
    verdict, findings = check_bullet("Lifted retention 22%", [f])
    assert verdict is Verdict.FAIL
    assert findings[0].kind == "unresolved_number"


def test_unlisted_technology_fails() -> None:
    f = fact("j", entities=["Python"])
    verdict, findings = check_bullet("Deployed the model on Kubernetes", [f])
    assert verdict is Verdict.FAIL
    assert findings[0].kind == "unknown_entity"


def test_bullet_with_no_sources_fails() -> None:
    verdict, findings = check_bullet("Did something impressive", [])
    assert verdict is Verdict.FAIL
    assert findings[0].kind == "missing_source"
    # `FindingKind` is a StrEnum, so a kind equals its string form.
    assert findings[0].kind is FindingKind.MISSING_SOURCE


def test_unconfirmed_import_cannot_back_a_bullet() -> None:
    f = Fact.model_validate(
        {
            "id": "k",
            "kind": FactKind.EXPERIENCE_DETAIL,
            "text": "x",
            "provenance": Provenance(source="import:resume.pdf", trust=Trust.IMPORT_UNCONFIRMED),
        }
    )
    verdict, findings = check_bullet("Shipped the service", [f])
    assert verdict is Verdict.FAIL
    assert findings[0].kind == "unselectable_fact"


def test_web_sourced_fact_cannot_back_a_bullet() -> None:
    """Text from the web backs nothing, whatever it says."""
    f = Fact.model_validate(
        {
            "id": "web1",
            "kind": FactKind.EXPERIENCE_DETAIL,
            "text": "x",
            "provenance": Provenance(source="web:https://example.com", trust=Trust.WEB),
        }
    )
    verdict, findings = check_bullet("Shipped the service", [f])
    assert verdict is Verdict.FAIL
    assert findings[0].kind == "unselectable_fact"


def test_false_positive_rate_on_the_measured_seven() -> None:
    """A prior containment-based rule failed six of these seven; only the last is a fabrication."""
    cases = [
        (
            "Led 3 engineers",
            [
                fact(
                    "l",
                    entities=["Ana", "Ben", "Cleo"],
                    derived=[
                        Derivation.model_validate(
                            {"label": "n", "op": "count", "from": ["entities"]}
                        )
                    ],
                )
            ],
        ),
        ("Jun 2024 - Aug 2025", [fact("m", dates=Dates(start="2024-06", end="2025-08"))]),
        ("Tuned Postgres", [fact("n", entities=["PostgreSQL"])]),
        (
            "Cut review volume 40%",
            [
                fact(
                    "o",
                    numbers={"b": Quantity(value=500), "a": Quantity(value=300)},
                    derived=[
                        Derivation.model_validate(
                            {"label": "c", "op": "pct_change", "from": ["b", "a"]}
                        )
                    ],
                )
            ],
        ),
        ("Processed 1.2M records", [fact("p", numbers={"r": Quantity(value=1_200_000)})]),
        (
            "Raised AUC 17%",
            [
                fact(
                    "q",
                    entities=["AUC"],
                    numbers={"b": Quantity(value=0.70), "a": Quantity(value=0.819)},
                    derived=[
                        Derivation.model_validate(
                            {"label": "g", "op": "pct_change", "from": ["b", "a"]}
                        )
                    ],
                )
            ],
        ),
    ]
    for text, sources in cases:
        verdict, findings = check_bullet(text, sources)
        assert verdict is not Verdict.FAIL, f"false positive on {text!r}: {findings}"
    verdict, _ = check_bullet("Lifted retention 22%", [fact("r")])
    assert verdict is Verdict.FAIL


# --- the entity rule ----------------------------------------------


def test_entities_known_technologies_are_checked_case_insensitively() -> None:
    cited = fact("s1", entities=["Python", "PostgreSQL"])
    verdict, findings = check_bullet("Built ingestion jobs in Python against PostgreSQL", [cited])
    assert verdict is Verdict.PASS
    assert findings == []

    uncited = fact("s2", entities=[])
    verdict, findings = check_bullet("Built ingestion jobs in Python against PostgreSQL", [uncited])
    assert verdict is Verdict.FAIL
    entity_kinds = {f.detail for f in findings if f.kind == "unknown_entity"}
    assert len(entity_kinds) == 2


def test_p99_is_not_flagged_as_an_entity_but_cpp_is() -> None:
    """Only a capitalised, identifier-shaped token is checked: "p99" in a true line about latency
    is no tool. The whole verdict is asserted, so a finding of another kind fails too."""
    uncited = fact("s3", entities=[])
    verdict, findings = check_bullet("Improved p99 latency on the C++ service", [uncited])
    assert verdict is Verdict.FAIL
    entity_findings = [f for f in findings if f.kind == "unknown_entity"]
    assert len(entity_findings) == 1
    assert "C++" in entity_findings[0].detail

    cited = fact("s4", entities=["C++"])
    verdict, findings = check_bullet("Improved p99 latency on the C++ service", [cited])
    assert verdict is Verdict.PASS
    assert findings == []


def test_bare_percentile_tokens_check_nothing() -> None:
    f = fact("s5", entities=[])
    verdict, findings = check_bullet("Cut p50 and p95 tail latency", [f])
    assert verdict is Verdict.PASS
    assert findings == []


def test_lowercase_alias_of_a_technology_is_checked() -> None:
    f = fact("s6", entities=[])
    verdict, findings = check_bullet("Tuned postgres query plans", [f])
    assert verdict is Verdict.FAIL
    entity_findings = [f for f in findings if f.kind == "unknown_entity"]
    assert len(entity_findings) == 1
    assert "PostgreSQL" in entity_findings[0].detail


def test_shipped_s3_and_greet_are_both_checked() -> None:
    uncited = fact("s7", entities=[])
    verdict, findings = check_bullet("Shipped S3 exports and GREET updates", [uncited])
    assert verdict is Verdict.FAIL
    entity_findings = [f for f in findings if f.kind == "unknown_entity"]
    assert len(entity_findings) == 2

    cited = fact("s8", entities=["S3", "GREET"])
    verdict, findings = check_bullet("Shipped S3 exports and GREET updates", [cited])
    assert verdict is Verdict.PASS
    assert findings == []


def test_hyphenated_compound_with_a_cited_component_passes() -> None:
    """The table needs hyphens kept for "scikit-learn", so "S3-backed" is one token. "backed" can't
    be checked, so only "S3" has to be cited."""
    f = fact("s8b", entities=["S3"])
    verdict, findings = check_bullet("Built an S3-backed store", [f])
    assert verdict is Verdict.PASS
    assert findings == []


def test_hyphen_does_not_hide_an_uncited_checkable_component() -> None:
    """Both parts are identifier-shaped, so the hyphen must allow no more than a space would:
    "S3 H100" fails on the uncited "H100". Mutation: accept a match of any one part."""
    f = fact("s8c", entities=["S3"])
    verdict, findings = check_bullet("Deployed on S3-H100 nodes", [f])
    assert verdict is Verdict.FAIL
    entity_findings = [f for f in findings if f.kind == "unknown_entity"]
    assert len(entity_findings) == 1
    assert "H100" in entity_findings[0].detail


def test_hyphen_passes_when_every_checkable_component_is_cited() -> None:
    f = fact("s8d", entities=["S3", "H100"])
    verdict, findings = check_bullet("Deployed on S3-H100 nodes", [f])
    assert verdict is Verdict.PASS
    assert findings == []


def test_hyphenated_alias_table_entry_matches_as_a_whole_token() -> None:
    f = fact("s8e", entities=["scikit-learn"])
    verdict, findings = check_bullet("Used scikit-learn pipelines", [f])
    assert verdict is Verdict.PASS
    assert findings == []


def test_hyphenated_alias_table_entry_fails_when_not_cited() -> None:
    f = fact("s8f", entities=["Python"])
    verdict, findings = check_bullet("Used scikit-learn pipelines", [f])
    assert verdict is Verdict.FAIL
    assert any(f.kind == "unknown_entity" for f in findings)


def test_a_capitalised_hyphen_component_falls_to_the_name_rule() -> None:
    """'Redshift' is neither a known technology nor identifier-shaped, so the
    entity rule ignores it -- but it is a capitalised name mid-sentence, so
    it must be stated by a cited fact, hyphen or no hyphen."""
    f = fact("s8g", entities=["S3"])
    verdict, findings = check_bullet("Built an S3-Redshift sync", [f])
    assert verdict is Verdict.FAIL
    assert [(x.kind, x.detail) for x in findings] == [
        (FindingKind.UNSUPPORTED_NAME, "'Redshift' appears in no cited fact")
    ]
    stated = fact("s8h", text="Synced S3 into Redshift", entities=["S3"])
    assert check_bullet("Built an S3-Redshift sync", [stated]) == (Verdict.PASS, [])


def test_a_company_name_mid_sentence_must_be_stated_by_a_cited_fact() -> None:
    f = fact("s9", entities=[])
    verdict, findings = check_bullet("Coordinated with Northwind Analytics stakeholders", [f])
    assert verdict is Verdict.FAIL
    assert [x.detail for x in findings] == [
        "'Northwind' appears in no cited fact",
        "'Analytics' appears in no cited fact",
    ]
    stated = fact("s9b", text="Worked with Northwind Analytics on reporting")
    assert check_bullet("Coordinated with Northwind Analytics stakeholders", [stated]) == (
        Verdict.PASS,
        [],
    )


def test_a_spelled_out_number_must_be_sourced() -> None:
    f = fact("s10", entities=[])
    verdict, findings = check_bullet("Led the migration across three separate teams", [f])
    assert verdict is Verdict.FAIL
    assert [x.kind for x in findings] == [FindingKind.UNRESOLVED_NUMBER]
    counted = fact("s10b", numbers={"teams": Quantity(value=3)})
    assert check_bullet("Led the migration across three separate teams", [counted]) == (
        Verdict.PASS,
        [],
    )


def test_wrote_python_312_tooling_checks_only_python() -> None:
    f = fact("s11", entities=["Python"], numbers={"v": Quantity(value=3.12)})
    verdict, findings = check_bullet("Wrote Python 3.12 tooling", [f])
    assert verdict is Verdict.PASS
    assert findings == []


# --- percentages compared as magnitudes ---------------------------


def test_derived_percentage_reduction_direction_passes() -> None:
    f = fact(
        "s12",
        numbers={"before": Quantity(value=100), "after": Quantity(value=60)},
        derived=[
            Derivation.model_validate(
                {"label": "cut", "op": "pct_change", "from": ["before", "after"]}
            )
        ],
    )
    verdict, findings = check_bullet("Cut onboarding time 40%", [f])
    assert verdict is Verdict.DERIVED_VERIFIED
    assert findings == []


def test_derived_percentage_increase_direction_passes() -> None:
    f = fact(
        "s13",
        numbers={"before": Quantity(value=100), "after": Quantity(value=150)},
        derived=[
            Derivation.model_validate(
                {"label": "growth", "op": "pct_change", "from": ["before", "after"]}
            )
        ],
    )
    verdict, findings = check_bullet("Grew signups 50%", [f])
    assert verdict is Verdict.DERIVED_VERIFIED
    assert findings == []


# --- years compared as integers -----------------------------------


def test_bare_year_passes_against_a_month_precision_hull_end() -> None:
    f = fact("s14", dates=Dates(start="2024-09", end="2025-05"))
    verdict, findings = check_bullet("Completed the rollout in 2025", [f])
    assert verdict is Verdict.PASS
    assert findings == []


def test_bare_year_outside_the_hull_fails() -> None:
    f = fact("s15", dates=Dates(start="2024-09", end="2025-05"))
    verdict, findings = check_bullet("Completed the rollout in 2026", [f])
    assert verdict is Verdict.FAIL
    assert findings[0].kind == "unresolved_number"


# --- A bare year needs date words around it ----------------------------------
#
# Lying inside the cited dates is not enough: "Cut the $2020 licensing cost" states an amount,
# also against a fact dated 2018-2024.


def test_from_to_range_accepts_both_endpoints_as_years() -> None:
    f = fact("y1", dates=Dates(start="2018", end="2024"))
    verdict, findings = check_bullet("Worked there from 2018 to 2024", [f])
    assert verdict is Verdict.PASS
    assert findings == []


def test_hyphen_range_accepts_both_endpoints_as_years() -> None:
    f = fact("y2", dates=Dates(start="2018", end="2024"))
    verdict, findings = check_bullet("Employed 2018-2024 as an analyst", [f])
    assert verdict is Verdict.PASS
    assert findings == []


def test_en_dash_range_accepts_both_endpoints_as_years() -> None:
    f = fact("y3", dates=Dates(start="2018", end="2024"))
    verdict, findings = check_bullet("Employed 2018 – 2024 as an analyst", [f])  # noqa: RUF001
    assert verdict is Verdict.PASS
    assert findings == []


def test_month_prefixed_range_accepts_both_endpoints_as_years() -> None:
    f = fact("y4", dates=Dates(start="2024-06", end="2025-05"))
    verdict, findings = check_bullet("Jun 2024 - May 2025: built the pipeline", [f])
    assert verdict is Verdict.PASS
    assert findings == []


def test_in_preposition_accepts_a_year() -> None:
    f = fact("y5", dates=Dates(start="2022", end="2024"))
    verdict, findings = check_bullet("In 2023 shipped the loader", [f])
    assert verdict is Verdict.PASS
    assert findings == []


def test_until_preposition_accepts_a_year() -> None:
    f = fact("y6", dates=Dates(start="2020", end="2022"))
    verdict, findings = check_bullet("Ran the programme until 2022", [f])
    assert verdict is Verdict.PASS
    assert findings == []


def test_since_preposition_accepts_a_year() -> None:
    f = fact("y7", dates=Dates(start="2019", end="2024"))
    verdict, findings = check_bullet("Since 2019 owned the pipeline", [f])
    assert verdict is Verdict.PASS
    assert findings == []


def test_leading_range_with_no_preceding_text_accepts_both_endpoints() -> None:
    f = fact("y8", dates=Dates(start="2018", end="2024"), text="three promotions")
    verdict, findings = check_bullet("2018 to 2024, three promotions", [f])
    assert verdict is Verdict.PASS
    assert findings == []


# Each of these is an ordinary quantity that happens to fall in 1900-2100 and
# inside the hull below; none of it is preceded or followed by year-marking
# context, so it must be sourced like any other number and fail when it
# isn't.
_UNSOURCED_HULL = Dates(start="2018-01", end="2024-12")


def test_dollar_amount_that_looks_like_a_year_is_not_accepted() -> None:
    f = fact("y9", dates=_UNSOURCED_HULL)
    verdict, findings = check_bullet("Cut the $2020 licensing cost", [f])
    assert verdict is Verdict.FAIL
    assert findings[0].kind == "unresolved_number"


def test_unit_quantity_that_looks_like_a_year_is_not_accepted() -> None:
    f = fact("y10", dates=_UNSOURCED_HULL)
    verdict, findings = check_bullet("Reduced spend by 2020 dollars", [f])
    assert verdict is Verdict.FAIL
    assert findings[0].kind == "unresolved_number"


def test_bare_count_that_looks_like_a_year_is_not_accepted() -> None:
    f = fact("y11", dates=_UNSOURCED_HULL)
    verdict, findings = check_bullet("Handled 2020 tickets", [f])
    assert verdict is Verdict.FAIL
    assert findings[0].kind == "unresolved_number"


def test_count_last_quarter_that_looks_like_a_year_is_not_accepted() -> None:
    f = fact("y12", dates=_UNSOURCED_HULL)
    verdict, findings = check_bullet("Processed 2024 invoices last quarter", [f])
    assert verdict is Verdict.FAIL
    assert findings[0].kind == "unresolved_number"


def test_to_preposition_before_a_rate_is_not_accepted_as_a_year() -> None:
    """ "to" is also the word in "improved X to Y units", so alone it makes no year. The cited dates
    contain 1999, so the line fails on its words and not on the dates."""
    f = fact("y13", dates=Dates(start="1995", end="2005"))
    verdict, findings = check_bullet("Improved throughput to 1999 requests per second", [f])
    assert verdict is Verdict.FAIL
    assert findings[0].kind == "unresolved_number"


def test_to_preposition_before_a_latency_value_is_not_accepted_as_a_year() -> None:
    """The hull deliberately contains 2000 so this fails on missing context,
    not on being outside the hull."""
    f = fact("y14", dates=Dates(start="1995", end="2005"))
    verdict, findings = check_bullet("Cut latency to 2000 ms", [f])
    assert verdict is Verdict.FAIL
    assert findings[0].kind == "unresolved_number"


def test_plain_count_that_looks_like_a_year_is_not_accepted() -> None:
    """The hull deliberately contains 1950 so this fails on missing context,
    not on being outside the hull."""
    f = fact("y15", dates=Dates(start="1945", end="1955"))
    verdict, findings = check_bullet("Shipped 1950 units", [f])
    assert verdict is Verdict.FAIL
    assert findings[0].kind == "unresolved_number"


# --- values_match's zero branch, exercised through the gate, not just the
# unit test in test_numbers.py -----------------------------------------------


def test_a_stored_zero_grounds_a_claimed_reduction_to_zero() -> None:
    """`values_match` compares with zero by an absolute margin, since the relative one divides by
    the source. This drives that branch through the gate."""
    f = fact("z1", numbers={"errors": Quantity(value=0)})
    verdict, findings = check_bullet("Cut the error count to 0", [f])
    assert verdict is Verdict.PASS
    assert findings == []


# --- documented verdict priority: derived over alias over plain pass --------


def test_derived_and_alias_together_prefers_derived_verified() -> None:
    """A bullet that both uses an alias of a cited entity and relies on a
    recomputed derivation must report DERIVED_VERIFIED, per the priority
    `check_bullet` documents -- not ALIAS_MATCH, and not a tie."""
    f = fact(
        "z2",
        entities=["PostgreSQL"],
        numbers={"before": Quantity(value=500), "after": Quantity(value=300)},
        derived=[
            Derivation.model_validate(
                {"label": "cut", "op": "pct_change", "from": ["before", "after"]}
            )
        ],
    )
    verdict, findings = check_bullet("Tuned Postgres and cut load time 40%", [f])
    assert verdict is Verdict.DERIVED_VERIFIED
    assert findings == []


# --- malformed derivations never raise --------------------------------------


def test_malformed_derivation_yields_a_finding_instead_of_raising() -> None:
    f = fact(
        "s16",
        numbers={"before": Quantity(value=500)},
        derived=[
            Derivation.model_validate(
                {"label": "bogus", "op": "difference", "from": ["before", "missing"]}
            )
        ],
    )
    verdict, findings = check_bullet("Cut something significant", [f])
    assert verdict is Verdict.FAIL
    # A malformed derivation names a broken artifact in the profile itself,
    # not an unresolved number in the text, so it gets its own finding kind.
    assert findings[0].kind == "invalid_derivation"
    assert "bogus" in findings[0].detail


# --- unresolved dates ---------------------------------------------------------


def test_date_outside_the_hull_fails() -> None:
    f = fact("s17", dates=Dates(start="2024-01", end="2024-06"))
    verdict, findings = check_bullet("Shipped it in Dec 2025", [f])
    assert verdict is Verdict.FAIL
    assert any(finding.kind == "unresolved_date" for finding in findings)


# --- check_document -----------------------------------------------------------


def test_check_document_fails_if_any_bullet_fails() -> None:
    ok = fact("s18", numbers={"queue": Quantity(value=300)})
    bad = fact("s19", numbers={})
    verdict, findings = check_document(
        [
            ("Cut the review queue to 300 items", [ok]),
            ("Lifted retention 22%", [bad]),
        ]
    )
    assert verdict is Verdict.FAIL
    assert any(f.bullet_index == 1 and f.kind == "unresolved_number" for f in findings)


def test_check_document_reports_derived_verified_when_no_bullet_fails() -> None:
    f = fact(
        "s20",
        numbers={"before": Quantity(value=500), "after": Quantity(value=300)},
        derived=[
            Derivation.model_validate(
                {"label": "cut", "op": "pct_change", "from": ["before", "after"]}
            )
        ],
    )
    verdict, findings = check_document([("Cut review volume 40%", [f])])
    assert verdict is Verdict.DERIVED_VERIFIED
    assert findings == []


# --- nothing to ground is not the same as grounded ----------------------------


def test_empty_document_fails_rather_than_passing_vacuously() -> None:
    verdict, findings = check_document([])
    assert verdict is Verdict.FAIL
    assert [(f.bullet_index, f.kind) for f in findings] == [(-1, FindingKind.EMPTY_DOCUMENT)]


@pytest.mark.parametrize(
    "text", ["", "   ", "\n\t", "\u200b", "\xad", "\u2014", "...", "\u2022", "-"]
)
def test_blank_bullet_fails_even_with_a_valid_source(text: str) -> None:
    verdict, findings = check_bullet(text, [fact("a")], index=4)
    assert verdict is Verdict.FAIL
    assert [(f.bullet_index, f.kind) for f in findings] == [(4, FindingKind.EMPTY_BULLET)]


def test_one_grounded_bullet_still_passes_after_the_empty_guards() -> None:
    f = fact("a", numbers={"queue": Quantity(value=300)})
    assert check_document([("Cut the review queue to 300 items", [f])]) == (Verdict.PASS, [])


# --- fabrications that carry no digit and no acronym -------------------------------

NORTHWIND = fact(
    "nw",
    text="Built reporting pipelines at Northwind Analytics in Python; cut latency 42%",
    entities=["Northwind Analytics", "Python"],
    numbers={"latency": Quantity(value=42, unit="%")},
)


@pytest.mark.parametrize(
    ("bullet", "kind"),
    [
        ("Spearheaded the Google partnership", FindingKind.UNSUPPORTED_NAME),
        ("Won the Turing Award for Python pipelines", FindingKind.UNSUPPORTED_NAME),
        ("Personally closed the JPMorgan Chase account", FindingKind.UNSUPPORTED_NAME),
        ("Promoted to Principal Engineer", FindingKind.UNSUPPORTED_CLAIM_WORD),
        ("Doubled revenue across hundreds of clients", FindingKind.UNSUPPORTED_CLAIM_WORD),
        ("Led a team of twelve engineers", FindingKind.UNRESOLVED_NUMBER),
        ("Graduated summa cum laude", FindingKind.UNSUPPORTED_CLAIM_WORD),
        ("Managed 42 direct reports at Northwind Analytics", FindingKind.UNRESOLVED_NUMBER),
    ],
)
def test_an_unstated_name_claim_or_quantity_fails(bullet: str, kind: FindingKind) -> None:
    verdict, findings = check_bullet(bullet, [NORTHWIND])
    assert verdict is Verdict.FAIL
    assert kind in [f.kind for f in findings], findings


@pytest.mark.parametrize(
    "bullet",
    [
        "Built reporting pipelines at Northwind Analytics",
        "Cut latency 42% on the reporting pipelines",
        "Rewrote the loader in Python. Built reporting pipelines",
        "Processed 1.2M records in March",
    ],
)
def test_what_the_facts_state_still_passes(bullet: str) -> None:
    records = fact(
        "r", numbers={"records": Quantity(value=1_200_000)}, dates=Dates(start="2024-01")
    )
    assert check_bullet(bullet, [NORTHWIND, records]) == (Verdict.PASS, [])


def test_a_percent_backs_a_percent_but_not_a_count() -> None:
    """Mutation: match counts against every quantity -- the count case passes."""
    assert check_bullet("Cut latency 42%", [NORTHWIND])[0] is Verdict.PASS
    assert check_bullet("Onboarded 42 accounts", [NORTHWIND])[0] is Verdict.FAIL


def test_a_count_with_a_unit_backs_a_count_but_not_a_percent() -> None:
    """The converse rule: 30 analysts is not 30%. A unitless quantity may back
    either, so the unit is what decides it. Mutation: let every quantity back
    a percentage -- the percent case passes."""
    team = fact("t", numbers={"team": Quantity(value=30, unit="analysts")})
    assert check_bullet("Trained 30 analysts", [team]) == (Verdict.PASS, [])
    verdict, findings = check_bullet("Cut onboarding time 30%", [team])
    assert verdict is Verdict.FAIL
    assert [f.kind for f in findings] == [FindingKind.UNRESOLVED_NUMBER], findings
    unitless = fact("u", numbers={"cut": Quantity(value=30)})
    assert check_bullet("Cut onboarding time 30%", [unitless]) == (Verdict.PASS, [])


@pytest.mark.parametrize(
    "bullet",
    [
        "Met every deadline on the reporting pipelines",
        "Reviewed reporting pipelines on a first-pass basis",
        "Applied best practices to the reporting pipelines",
        "Introduced caching to the reporting pipelines",
        "Owned the sole reporting pipeline",
    ],
)
def test_an_ordinary_use_of_a_rank_or_relationship_word_passes(bullet: str) -> None:
    """Mutation: restore bare "met", "first", "best", "introduced" or "sole"
    to the claim words -- each fails as an unsupported claim."""
    assert check_bullet(bullet, [NORTHWIND]) == (Verdict.PASS, [])


@pytest.mark.parametrize(
    "bullet",
    [
        "Was the first to ship reporting pipelines",
        "Won first place for the reporting pipelines",
        "Sole developer of the reporting pipelines",
        "Built best-in-class reporting pipelines",
        "We met at the reporting pipelines review",
        "Introduced me to the reporting pipelines",
    ],
)
def test_a_rank_or_relationship_claim_still_needs_a_fact(bullet: str) -> None:
    verdict, findings = check_bullet(bullet, [NORTHWIND])
    assert verdict is Verdict.FAIL
    assert FindingKind.UNSUPPORTED_CLAIM_WORD in [f.kind for f in findings], findings


def test_a_claim_word_stated_in_the_fact_passes() -> None:
    promoted = fact("p", text="Promoted to Senior Analyst in 2024")
    assert check_bullet("Earned a promotion; promoted to Senior Analyst", [promoted])[0] is (
        Verdict.FAIL
    )
    assert check_bullet("Promoted to Senior Analyst", [promoted]) == (Verdict.PASS, [])


def test_a_technology_ending_a_sentence_is_not_misread_as_an_identifier() -> None:
    """Mutation: keep the trailing full stop on tokens -- this test fails."""
    f = fact("py", entities=["Python", "Node.js"])
    assert check_bullet("Rewrote it in Python. Then ported it to Node.js.", [f]) == (
        Verdict.PASS,
        [],
    )


# --- an ongoing role has no end date ----------------------------------------------------


def _dated(fid: str, dates: Dates | None) -> Fact:
    return Fact(
        id=fid,
        kind=FactKind.EXPERIENCE_DETAIL,
        text="Built the reporting dashboard",
        dates=dates,
        provenance=Provenance(source="x", trust=Trust.USER_CONFIRMED),
    )


ONGOING = _dated("now", Dates(start="2023-01"))
CLOSED = _dated("then", Dates(start="2020-01", end="2021-06"))


@pytest.mark.parametrize(
    ("text", "cited", "grounded"),
    [
        ("Built the reporting dashboard in 2024", [ONGOING], True),
        ("Built the reporting dashboard in March 2024", [ONGOING], True),
        # Cited beside a finished role, the current one is still unbounded.
        ("Built the reporting dashboard in 2024", [ONGOING, CLOSED], True),
        ("Built the reporting dashboard in March 2024", [ONGOING, CLOSED], True),
        # The open end does not open the start.
        ("Built the reporting dashboard in 2019", [ONGOING], False),
        ("Built the reporting dashboard in 2024", [CLOSED], False),
        # No dates at all ground no year.
        ("Built the reporting dashboard in 2024", [_dated("x", None)], False),
    ],
)
def test_a_year_is_grounded_by_an_ongoing_role(
    text: str, cited: list[Fact], grounded: bool
) -> None:
    """Mutations: treat a missing end as disqualifying -- the ongoing cases
    fail; take the closed fact's end for the hull -- the mixed cases fail."""
    _, found = check_bullet(text, cited)
    assert (found == []) is grounded, found


def _counted(value: float, unit: str | None) -> Fact:
    return Fact(
        id="q",
        kind=FactKind.EXPERIENCE_DETAIL,
        text="Changed the churn rate",
        numbers={"n": Quantity(value=value, unit=unit)},
        provenance=Provenance(source="x", trust=Trust.USER_CONFIRMED),
    )


@pytest.mark.parametrize(
    ("text", "fact", "grounded"),
    [
        ("Changed the churn rate by -15%", _counted(15, "%"), True),
        ("Changed the churn rate by 15%", _counted(-15, "%"), True),
        ("Changed the churn rate by -3 points", _counted(-3, None), True),
        ("Changed the churn rate by -3 points", _counted(3, None), False),
    ],
)
def test_a_percent_matches_by_magnitude_and_a_count_by_sign(
    text: str, fact: Fact, grounded: bool
) -> None:
    """Mutations: compare percents signed -- the first two fail; compare counts
    by magnitude -- the last passes."""
    _, found = check_bullet(text, [fact])
    assert (found == []) is grounded, found


def test_a_written_minus_on_a_derived_percentage_is_still_verified() -> None:
    """pct_change's sign says which input came first, not whether the change
    was a cut, so a percentage is compared by magnitude on both sides.
    Mutation: compare the claimed side signed -- "-40%" fails."""
    f = fact(
        "c",
        numbers={"before": Quantity(value=500), "after": Quantity(value=300)},
        derived=[
            Derivation.model_validate(
                {"label": "cut", "op": "pct_change", "from": ["before", "after"]}
            )
        ],
    )
    # Premise: the derivation's value is +40 for this reduction, so a signed
    # comparison against a claimed -40 is exactly the mismatch under test.
    from core.checks.derive import compute

    assert compute(f.derived[0], [f]) == pytest.approx(40.0)
    verdict, findings = check_bullet("Changed review volume by -40%", [f])
    assert findings == []
    assert verdict is Verdict.DERIVED_VERIFIED


# --- what the number, name and date rules must not reject ------------------------------


def test_a_magnitude_word_is_not_a_second_claim() -> None:
    """parse_numbers folds "1.2 million" into one value whose span covers the
    word. Mutation: scan the word again -- "million" reads as an unbacked
    1,000,000 and a truthful bullet fails."""
    f = fact("a", numbers={"r": Quantity(value=1_200_000)})
    assert check_bullet("Processed 1.2 million records nightly", [f])[1] == []
    # Premise: the word alone, with no number folding it, is still checked.
    assert check_bullet("Processed millions of records", [f])[1] != []


def test_a_preposition_must_be_a_word_not_the_end_of_one() -> None:
    """ "within" is not "in": a year-shaped count after it is not a date.
    Mutation: drop the left boundary -- "within 2000 stores" passes."""
    f = fact("a", dates=Dates(start="1999-01", end="2001-12"))
    assert check_bullet("Deployed within 2000 stores", [f])[1] != []
    # Premise: the same number after a real preposition is a date.
    assert check_bullet("Deployed in 2000 across the estate", [f])[1] == []


def test_a_name_after_an_opening_bracket_is_still_checked() -> None:
    """An opening bracket or quote does not start a sentence, so the capital
    still means a name. Mutation: treat "(" as a sentence break -- Google is
    never checked."""
    f = fact("a", text="Led the partnership work")
    found = check_bullet("Spearheaded the (Google) partnership", [f])[1]
    assert any("Google" in x.detail for x in found), found


@pytest.mark.parametrize(
    ("bullet", "names"),
    [
        ("Built nightly ETL jobs in Python; Google adopted them company-wide", ["Google"]),
        ("Built ETL jobs in Python - Meta partnership", ["Meta"]),
        ("Built ETL jobs in Python for client: Goldman Sachs", ["Goldman", "Sachs"]),
    ],
)
def test_a_clause_joiner_does_not_start_a_sentence(bullet: str, names: list[str]) -> None:
    """A semicolon, colon or dash joins clauses inside one bullet, so the word
    after it is mid-sentence and its capital marks a name. Mutation: add ";",
    ":" or "-" back to the sentence breaks -- the name passes unchecked."""
    f = fact(
        "etl", text="Built nightly ETL jobs in Python and SQL", entities=["ETL", "Python", "SQL"]
    )
    verdict, findings = check_bullet(bullet, [f])
    assert verdict is Verdict.FAIL
    assert [x.detail for x in findings] == [f"{n!r} appears in no cited fact" for n in names]


@pytest.mark.parametrize("marker", ["-", "*", "\u2022", "\u2013"])
def test_a_leading_list_marker_still_exempts_the_first_word(marker: str) -> None:
    """A bullet pasted with its marker still begins with a capitalised verb."""
    f = fact("etl", text="Built nightly ETL jobs in Python", entities=["ETL", "Python"])
    assert check_bullet(f"{marker} Built ETL jobs in Python", [f]) == (Verdict.PASS, [])


def test_a_possessive_names_what_the_fact_states() -> None:
    """The bullet tokenizer stops at the apostrophe while the fact keeps it.
    Mutation: forbid an apostrophe after the match -- "Moody's" is rejected
    though the fact says it."""
    f = fact("a", text="Migrated Moody's ratings feed", entities=["Moody's"])
    assert check_bullet("Migrated Moody's ratings feed", [f])[1] == []


def test_a_year_precision_date_covers_its_whole_year() -> None:
    """Mutation: compare the month against the bare year -- every month of
    the hull's last year falls outside it."""
    f = fact("a", dates=Dates(start="2018", end="2024", precision="year"))
    assert check_bullet("Shipped it in Mar 2024", [f])[1] == []
    assert check_bullet("Shipped it in Mar 2025", [f])[1] != []


# --- technologies: mentions, compounds and English collisions --------------


def test_identifier_in_fact_text_but_not_entities_fails_with_the_fix_named() -> None:
    """A verbatim bullet still fails -- a mention is not use -- but says how to fix the fact."""
    f = fact("etl", text="Built nightly ETL jobs in Python and SQL", entities=["Python", "SQL"])
    verdict, findings = check_bullet("Built nightly ETL jobs in Python and SQL", [f])
    assert verdict is Verdict.FAIL
    assert [x.kind for x in findings] == ["unknown_entity"]
    assert "'ETL'" in findings[0].detail
    assert "in a cited fact's text but not its entities" in findings[0].detail


def test_absent_identifier_keeps_the_plain_message() -> None:
    f = fact("etl", text="Built nightly jobs", entities=[])
    _, findings = check_bullet("Built nightly ETL jobs", [f])
    assert findings[0].detail.endswith("appears in no cited fact")


def test_a_negated_mention_in_fact_text_does_not_back_the_technology() -> None:
    f = fact("m", text="Migrated services off AWS to GCP", entities=["GCP"])
    verdict, _ = check_bullet("Deployed services on AWS", [f])
    assert verdict is Verdict.FAIL


def test_a_technology_name_that_is_an_english_fragment_is_not_backed_by_prose() -> None:
    f = fact("r", text="Built forecasting models for the R&D group", entities=["Python"])
    verdict, _ = check_bullet("Built forecasting models in R", [f])
    assert verdict is Verdict.FAIL


@pytest.mark.parametrize(
    "bullet", ["Deployed AWS-hosted services", "Deployed Kubernetes-native services"]
)
def test_uncited_technology_hidden_in_a_hyphenated_compound_fails(bullet: str) -> None:
    """A suffix like '-hosted' must not make an uncited technology invisible to the check."""
    f = fact("d", text="Deployed services", entities=[])
    verdict, findings = check_bullet(bullet, [f])
    assert verdict is Verdict.FAIL
    assert [x.kind for x in findings] == ["unknown_entity"]


def test_cited_technology_in_a_hyphenated_compound_passes() -> None:
    f = fact("d", text="Deployed services on Kubernetes", entities=["Kubernetes"])
    verdict, findings = check_bullet("Deployed Kubernetes-native services", [f])
    assert verdict is Verdict.PASS, findings


@pytest.mark.parametrize(
    ("bullet", "text"),
    [
        ("Improved model R-squared on held-out data", "Improved model fit on held-out data"),
        ("Partnered with US-based clients", "Partnered with clients"),
    ],
)
def test_ordinary_hyphenated_english_is_not_read_as_a_technology(bullet: str, text: str) -> None:
    verdict, findings = check_bullet(bullet, [fact("e", text=text, entities=[])])
    assert verdict is Verdict.PASS, findings


def test_the_fix_message_names_text_only_when_the_text_states_the_token() -> None:
    """A token found only in a structured field ('Boston, MA') is not reported as in the text."""
    f = fact(
        "r",
        kind=FactKind.EXPERIENCE,
        text="Data Engineer at Northwind",
        organization="Northwind",
        title="Data Engineer",
        location="Boston, MA",
    )
    _, findings = check_bullet("Ran pipelines across MA sites", [f])
    assert findings[0].detail.endswith("appears in no cited fact")


def test_a_letter_in_an_ampersand_abbreviation_is_not_a_language() -> None:
    """ "R&D" is a department, not the language R. The bullet repeats its
    fact's own words and names no technology."""
    f = fact("d", text="Built forecasting models for the R&D group", entities=[])
    assert checkable_entity_tokens("Built forecasting models for the R&D group") == []

    verdict, findings = check_bullet("Built forecasting models for the R&D group", [f])

    assert verdict is Verdict.PASS, findings


@pytest.mark.parametrize(
    "bullet",
    [
        "Built forecasting models in R",
        "Wrote the analysis in Python & R",
        "Wrote the analysis in Python&R",
        "Wrote the analysis in R&Python",
    ],
)
def test_an_ampersand_does_not_hide_the_language(bullet: str) -> None:
    """Beside a technology the letter is the language: an ampersand joining
    two tools is a list of tools, and each still needs a fact behind it."""
    f = fact("d", text="Wrote the analysis for the R&D group", entities=["Python"])
    assert "R" in checkable_entity_tokens(bullet)

    verdict, findings = check_bullet(bullet, [f])

    assert verdict is Verdict.FAIL
    assert any("'R'" in finding.detail for finding in findings), findings


def test_a_spaced_ampersand_is_a_list_whatever_stands_beside_it() -> None:
    """Written with spaces, "R & Stata" is two tools. The second is unknown to
    the alias table, so nothing but the spacing says the first is a language."""
    from core.aliases import ALIAS_TABLE

    assert "stata" not in ALIAS_TABLE
    f = fact("d", text="Wrote the analysis", entities=[])

    verdict, findings = check_bullet("Wrote the analysis in R & Stata", [f])

    assert verdict is Verdict.FAIL
    assert any("'R'" in finding.detail for finding in findings), findings


@pytest.mark.parametrize(
    ("text", "entities"),
    [
        ("Recorded each file with its SHA-256 hash", ["SHA-256"]),
        ("Studied the Lorenz-96 system", ["Lorenz-96"]),
        ("Parsed Form 4 and Form 8-K filings", ["Form 4", "Form 8-K"]),
        ("Built the service on Python 3.12", ["Python", "Python 3.12"]),
    ],
)
def test_a_number_inside_a_name_the_fact_lists_is_not_a_quantity(
    text: str, entities: list[str]
) -> None:
    """ "SHA-256" claims no count of 256. The fact states the name and lists
    it, so the digits are part of what it is called."""
    f = fact("d", text=text, entities=entities)

    verdict, findings = check_bullet(text, [f])

    assert verdict is not Verdict.FAIL, findings


@pytest.mark.parametrize(
    ("fact_text", "entities", "bullet", "number"),
    [
        pytest.param(
            "Recorded each file with its hash",
            ["SHA-256"],
            "Recorded each file with its SHA-256 hash",
            "256",
            id="a-name-the-facts-text-never-states",
        ),
        pytest.param(
            "Recorded each file with its SHA-256 hash",
            ["256"],
            "Recorded each file with its SHA-256 hash",
            "256",
            id="a-listed-entity-that-is-only-digits",
        ),
        pytest.param(
            "Recorded each file with its SHA-256 hash",
            ["SHA-256"],
            "Recorded 256 files, each with its SHA-256 hash",
            "256",
            id="the-same-digits-standing-alone",
        ),
        pytest.param(
            "Parsed 8-K filings",
            ["8-K"],
            "Parsed 18-K filings",
            "18",
            id="the-name-inside-a-longer-token",
        ),
        pytest.param(
            "Did not reach 300 users",
            [],
            "Reached 300 users",
            "300",
            id="a-number-the-text-states-and-no-entity-names",
        ),
    ],
)
def test_a_number_outside_a_listed_name_is_still_a_quantity(
    fact_text: str, entities: list[str], bullet: str, number: str
) -> None:
    f = fact("d", text=fact_text, entities=entities)

    verdict, findings = check_bullet(bullet, [f])

    assert verdict is Verdict.FAIL
    # What to do about it may follow, after a semicolon.
    unresolved = [x for x in findings if x.kind is FindingKind.UNRESOLVED_NUMBER]
    assert [x.detail.split("; ")[0] for x in unresolved] == [
        f"'{number}' is not derivable from the cited facts"
    ], findings


@pytest.mark.parametrize(
    ("fact_text", "entity", "bullet", "demanded"),
    [
        ("Interned on the adhesives analytics team at 3M", "3M", "Saved $3M in costs", "$3M"),
        ("Prepared libraries on the 10x platform", "10x", "Improved throughput 10x", "10"),
        ("Encoded 4K video for the streaming team", "4K", "Cut storage costs by $4K", "$4K"),
        ("Worked alongside 5 engineers", "5 engineers", "Managed 5 engineers", "5"),
        ("Parsed Form 4 filings", "Form 4", "Parsed Form 4 million filings", "4 million"),
        ("Parsed Form 4 filings", "Form 4", "Parsed Form 4,000 filings", "4,000"),
    ],
)
def test_a_quantity_spelled_like_a_listed_name_is_still_a_quantity(
    fact_text: str, entity: str, bullet: str, demanded: str
) -> None:
    """Someone who worked at 3M has not saved three million of anything, and a
    number reaching past the end of a name ("Form 4 million") is not the number
    the name holds."""
    f = fact("d", text=fact_text, entities=[entity])

    verdict, findings = check_bullet(bullet, [f])

    assert verdict is Verdict.FAIL
    (detail,) = [x.detail for x in findings if x.kind is FindingKind.UNRESOLVED_NUMBER]
    assert detail.startswith(f"'{demanded}' is not derivable from the cited facts"), findings


_NAMES = ["7-Eleven", "23andMe", "AT&T", "1Password", "H&M", "Johnson & Johnson", "8-K"]


@pytest.mark.parametrize("name", _NAMES)
@pytest.mark.parametrize("field", ["entities", "organization"])
@pytest.mark.parametrize(
    "line",
    [
        "Tested the new shelves at {}",
        "Ran the trials for {} and wrote them up",
        "Trained {}'s night crew",
        "Hired by {} after a summer placement",
        "Worked beside an ex-{} engineer",
    ],
)
def test_a_name_with_a_digit_first_or_an_ampersand_passes_only_when_a_fact_lists_it(
    name: str, field: str, line: str
) -> None:
    """People work there. Mutation: drop either branch of `listed_name_spans` -- the
    employer's own name is refused."""
    text = line.format(name)
    given: dict[str, Any] = {field: [name] if field == "entities" else name}
    assert check_bullet(text, [fact("d", text="Night shift lead", **given)])[1] == []
    assert check_bullet(text, [fact("d", text="Night shift lead")])[0] is Verdict.FAIL
    other = fact("d", text="Night shift lead", entities=["9Round", "B&Q"])
    assert check_bullet(text, [other])[0] is Verdict.FAIL


@pytest.mark.parametrize(
    "line",
    [
        "Saved 3M developer hours",
        "Processed 3M employee records",
        "Logged 3M contractor hours",
        "Migrated 3M employee accounts",
        "Valued the firm at 3M",
        "Capped spending at 3M",
        "Closed the round with 3M from investors",
        "Reached 3M users",
        "Saved $3M",
        "Saved $3M Company funds",
        "Saved $3M's worth",
        "Tested tape at 3 M",
        "Tested tape at 3M",
        "Hired as a 3M engineer",
        "Sold for 3M, company included",
        "Bought a 3M company",
        "Reached 3M Company-wide users",
        "Backed 3M Co-op members",
        "Backed 3M Companies",
        "Grew from 2-3M Company users",
        "Served 3M people",
        "3M people served",
        "Built an app with 3M users",
        "Ran a site for 3M monthly readers",
        "Worked at 3 M",
        "Worked for 3 M",
        "Saved 3M",
        "Saved 3M in costs",
        "Cut costs by 3M",
        "Grew sales from 1M to 3M",
        "Raised 3M, Boston included",
        "Worked for 3M a year",
        "Raised $3M for shelters",
        "Joined a site with 1.3M",
        "Joined a site with 2-3M",
        "Joined a site with 3M+",
        "Walked for 3m",
    ],
)
def test_an_employer_called_3m_backs_no_amount(line: str) -> None:
    """The words around it don't settle what it is. Mutation: excuse every occurrence of the
    name, or those after "at" -- lines here pass."""
    f = fact("d", text="Engineer at 3M", organization="3M", entities=["3M", "3M Company"])
    assert check_bullet("Engineer at 3M Company", [f])[1] == [], "premise: the name passes"
    verdict, findings = check_bullet(line, [f])
    assert verdict is Verdict.FAIL
    assert any(x.kind is FindingKind.UNRESOLVED_NUMBER for x in findings), findings


@pytest.mark.parametrize("listed", ["3M", "3M Company", "3M Co."])
@pytest.mark.parametrize("field", ["entities", "organization"])
@pytest.mark.parametrize(
    "line",
    [
        "Trained 3M's night crew",
        "Trained 3M\u2019s night crew",
        "Tested tape at 3M Company",
        "Tested tape for the 3M Company, then sold it",
        "Tested tape at 3M Co. and wrote it up",
        "Tested tape at 3M Co.",
        "Tested tape for 3M Corporation",
        "Tested 3M Company's tape",
    ],
)
def test_an_employer_called_3m_passes_where_it_can_only_be_a_name(
    listed: str, field: str, line: str
) -> None:
    given: dict[str, Any] = {field: [listed] if field == "entities" else listed}
    assert check_bullet(line, [fact("d", text="Engineer", **given)])[1] == []
    assert check_bullet(line, [fact("d", text="Engineer")])[0] is Verdict.FAIL
    assert check_bullet(line, [fact("d", text="Engineer", entities=["5M"])])[0] is Verdict.FAIL


@pytest.mark.parametrize(
    ("listed", "line"),
    [
        ("2K", "Moved 2K developer accounts"),
        ("5B", "Handled 5B at 5B"),
        ("10x", "Reached 10x engineer output"),
        ("10x", "Worked at 10x"),
        ("10x Genomics", "Reached 10x Genomics output"),
        ("12 People", "Trained 12 People"),
        ("40 Tableau dashboards", "Built 40 Tableau dashboards"),
        ("5 Guys", "Cooked at 5 Guys"),
        ("5GHz", "Tuned a 5GHz radio"),
        ("100Mbps", "Served 100Mbps links"),
        ("3Million", "Reached 3Million users"),
        ("3-Million", "Reached 3-Million users"),
        ("90-Day", "Wrote a 90-Day plan"),
        ("10xFaster", "Made builds 10xFaster"),
    ],
)
def test_a_listed_amount_excuses_no_number(listed: str, line: str) -> None:
    """Mutations: look for a word in both cases anywhere in the name, or drop `_MEASURE` or
    `_SCALED_WORD` -- lines here pass."""
    f = fact("d", text="Engineer", entities=[listed], organization=listed)
    verdict, findings = check_bullet(line, [f])
    assert verdict is Verdict.FAIL
    assert any(x.kind is FindingKind.UNRESOLVED_NUMBER for x in findings), findings


def test_a_refused_name_says_what_to_write() -> None:
    f = fact("d", text="Engineer at 3M, then AT&T", entities=["3M"])
    (amount,) = check_bullet("Sold tape to 3M", [f])[1]
    assert "If it is a company's name, put the word Company right after it" in amount.detail
    for given in ({"organization": "3M"}, {"entities": ["3M Co"]}, {"entities": ["3M Co."]}):
        listed: dict[str, Any] = given
        (amount,) = check_bullet("Sold tape to 3M", [fact("d", text="Engineer", **listed)])[1]
        assert 'for the name write "3M Company" or "3M\'s"' in amount.detail
        assert check_bullet("Sold 3M Company tape", [fact("d", text="Engineer", **listed)])[1] == []
    # Mutation: offer the company word for every such name -- "3D Company".
    models = fact("d", text="Built 3D models", entities=["3D"])
    (amount,) = check_bullet("Built 3D models", [models])[1]
    assert "say it without the digits" in amount.detail and "3D Company" not in amount.detail
    for name in ("10x Genomics", "5 Guys", "2K Games", "3M Health Care"):
        for given in ({"entities": [name]}, {"organization": name}):
            listed = given
            found = check_bullet(f"Worked at {name}", [fact("d", text="Engineer", **listed)])[1]
            assert any("write the line without the name" in x.detail for x in found), (name, found)
    for name in ("3M", "7-Eleven"):
        stated = fact("d", text=f"Wrote the guide for {name}")
        (missing,) = check_bullet(f"Wrote the guide for {name}", [stated])[1]
        assert f"{name!r} is in a cited fact's text: if it is a name, add it" in missing.detail
    (unlisted,) = check_bullet("Sold phones for AT&T", [f])[1]
    assert "'AT' (part of 'AT&T') is in a cited fact's text but not its entities" in unlisted.detail


@pytest.mark.parametrize(
    ("listed", "line"), [("R&D 40%", "Cut R&D 40%"), ("P&L 5M", "Owned P&L 5M")]
)
def test_a_listed_ampersand_name_excuses_digits_only_where_the_text_holds_it(
    listed: str, line: str
) -> None:
    """Mutation: drop the look at the fact's text -- the first passes."""
    invented = fact("d", text="Ran the team's budget", entities=[listed], organization=listed)
    assert check_bullet(line, [invented])[0] is Verdict.FAIL
    assert check_bullet(line, [fact("d", text=f"{line} in a year", entities=[listed])])[1] == []


def test_a_listed_name_that_no_fact_says_gets_told_so() -> None:
    """Mutation: name it whether or not the digits are the name's own -- the last fails."""
    for name in ("S&P 500", "R&D 100", "Form 4"):
        listed = fact("d", text="Ranked index returns", entities=[name])
        found = check_bullet(f"Ranked {name} returns", [listed])[1]
        assert any(
            f"{name!r} is listed in a cited fact, but the fact's text doesn't say it: write the "
            "line without the name" in x.detail
            for x in found
        ), (name, found)
    listed = fact("d", text="Ranked index returns", entities=["S&P 500"])
    (other,) = check_bullet("Ranked 500 returns", [listed])[1]
    assert "listed in a cited fact" not in other.detail


@pytest.mark.parametrize("sign", [*"$£€¥₩₹₽₺₿¢", "\uff04", "\U0001e2ff"])
@pytest.mark.parametrize("gap", ["", " ", "\u00a0"])
def test_any_currency_sign_makes_it_an_amount(sign: str, gap: str) -> None:
    f = fact("d", text="Engineer", organization="3M")
    for rest in ("3M Company funds", "3M's worth"):
        assert check_bullet(f"Raised {sign}{gap}{rest}", [f])[0] is Verdict.FAIL


@pytest.mark.parametrize("hyphen", [*"-\u00ad\u2010\u2011\u2012\u2013\u2043\u2212\ufe63\uff0d"])
def test_any_hyphen_after_the_company_word_makes_it_an_amount(hyphen: str) -> None:
    """An em dash is no hyphen: it opens a new clause, and the name stands."""
    f = fact("d", text="Engineer", organization="3M")
    assert check_bullet(f"Reached 3M Company{hyphen}wide users", [f])[0] is Verdict.FAIL
    assert check_bullet(f"Grew from 2{hyphen}3M Company users", [f])[0] is Verdict.FAIL
    assert check_bullet("Tested tape at 3M Company\u2014then sold it", [f])[1] == []


def test_a_listed_name_does_not_cover_what_stands_beside_it() -> None:
    f = fact("d", text="Engineer at AT&T and 7-Eleven", entities=["AT&T", "7-Eleven"])
    for line in ("Ran AT&T Labs", "Ran AT&TX", "Opened 7 shops for 7-Eleven", "Ran 17-Eleven"):
        assert check_bullet(line, [f])[0] is Verdict.FAIL, line


@pytest.mark.parametrize("bullet", ["Ran the models in R&Stata", "Ran the models in R&stata"])
def test_a_letter_glued_to_a_word_is_not_an_abbreviation(bullet: str) -> None:
    """ "R&D" is two letters. A letter joined to a whole word is a tool beside
    something else, whether or not the alias table has heard of the word."""
    from core.aliases import ALIAS_TABLE

    assert "stata" not in ALIAS_TABLE
    f = fact("d", text="Ran the models in Stata", entities=["Stata"])

    verdict, findings = check_bullet(bullet, [f])

    assert verdict is Verdict.FAIL
    assert any("'R'" in finding.detail for finding in findings), findings


@pytest.mark.parametrize(
    "text", ["Led the R&D group", "Joined an R&D-focused team", "the M&A desk"]
)
def test_letters_joined_by_an_ampersand_are_an_abbreviation(text: str) -> None:
    assert checkable_entity_tokens(text) == []


@pytest.mark.parametrize(
    "text",
    ["Cut spend across M&R.", "Handed the budget to P&R. Then left.", "Reported to M&R."],
)
def test_an_abbreviation_that_ends_a_sentence_is_still_an_abbreviation(text: str) -> None:
    """The full stop belongs to the sentence. The letter before it is one
    letter, and in each case it is R, the one single letter the alias table
    holds: a letter the table does not hold is never checked at all."""
    assert checkable_entity_tokens(text.replace("&", " and ")) == ["R"]

    assert checkable_entity_tokens(text) == []


# --- every way of writing a quantity (evals/number-forms) ---------------------------------

_FORMS_FOLDER = Path(__file__).resolve().parent.parent / "evals" / "number-forms"
FORMS: list[dict[str, Any]] = yaml.safe_load(
    (_FORMS_FOLDER / "forms.yaml").read_text(encoding="utf-8")
)
# The ways of writing a quantity that the table must cover, by the `kind` of its rows.
_FORM_KINDS = {
    "compound",
    "hyphen",
    "half",
    "couple",
    "dozen",
    "vague",
    "ordinal",
    "fraction",
    "multiple",
    "range",
    "magnitude",
    "currency",
    "sign",
}


def _quantities(backs: list[Any]) -> dict[str, Quantity]:
    return {
        f"n{i}": Quantity.model_validate(b if isinstance(b, dict) else {"value": b})
        for i, b in enumerate(backs)
    }


def _form_id(row: dict[str, Any]) -> str:
    return str(row["line"])


def test_the_table_of_forms_is_whole() -> None:
    assert len(FORMS) >= 80
    assert {row["kind"] for row in FORMS} == _FORM_KINDS
    assert len({row["line"] for row in FORMS}) == len(FORMS), "a line stands twice"
    for row in FORMS:
        assert row["does"] in {"held", "said", "open"}, row
        assert len(row["why"]) > 5, row
        assert (row["does"] == "held") == ("backs" in row), row
    assert sum(row["does"] == "open" for row in FORMS) >= 5, "the open forms are in it too"


@pytest.mark.parametrize("row", [r for r in FORMS if r["does"] == "held"], ids=_form_id)
def test_a_quantity_is_held_to_a_figure_however_it_is_written(row: dict[str, Any]) -> None:
    line = row["line"]
    verdict, findings = check_bullet(line, [fact("bare")])
    assert verdict is Verdict.FAIL, "passes with nothing behind it"
    assert {x.kind for x in findings} == {FindingKind.UNRESOLVED_NUMBER}, findings
    backed = fact("backed", numbers=_quantities(row["backs"]))
    assert check_bullet(line, [backed]) == (Verdict.PASS, []), "refused with the figure behind it"
    # Each figure is needed: without any one of them the line is refused.
    for missing in range(len(row["backs"])):
        rest = [b for i, b in enumerate(row["backs"]) if i != missing]
        short = fact("short", numbers=_quantities(rest))
        assert check_bullet(line, [short])[0] is Verdict.FAIL, row["backs"][missing]
    # A figure next to the right one backs nothing.
    off: list[Any] = [
        {**b, "value": b["value"] * 2 + 1} if isinstance(b, dict) else b * 2 + 1
        for b in row["backs"]
    ]
    assert check_bullet(line, [fact("off", numbers=_quantities(off))])[0] is Verdict.FAIL


@pytest.mark.parametrize("row", [r for r in FORMS if r.get("words")], ids=_form_id)
def test_a_line_that_repeats_its_facts_words_passes(row: dict[str, Any]) -> None:
    line = row["line"]
    assert check_bullet(line, [fact("said", text=line)]) == (Verdict.PASS, [])


@pytest.mark.parametrize("row", [r for r in FORMS if r["does"] == "said"], ids=_form_id)
def test_a_vague_amount_has_to_be_said_by_a_fact(row: dict[str, Any]) -> None:
    line = row["line"]
    verdict, findings = check_bullet(line, [fact("bare")])
    assert verdict is Verdict.FAIL
    assert {x.kind for x in findings} == {FindingKind.UNSUPPORTED_CLAIM_WORD}, findings
    assert check_bullet(line, [fact("said", text=line)]) == (Verdict.PASS, [])


@pytest.mark.parametrize("row", [r for r in FORMS if r["does"] == "open"], ids=_form_id)
def test_the_forms_left_open_pass_and_the_table_says_so(row: dict[str, Any]) -> None:
    """Pinned so that a form can't be closed, or opened, without the table and
    docs/limitations.md following."""
    assert check_bullet(row["line"], [fact("bare")]) == (Verdict.PASS, [])


ORDINARY: list[dict[str, Any]] = yaml.safe_load(
    (_FORMS_FOLDER / "ordinary.yaml").read_text(encoding="utf-8")
)


def _ordinary_fact(row: dict[str, Any]) -> Fact:
    return fact(
        "f",
        text=row.get("fact", "x"),
        numbers=_quantities(row.get("numbers", [])),
        entities=row.get("entities", []),
    )


def test_the_list_of_ordinary_lines_is_whole() -> None:
    assert len(ORDINARY) >= 120
    assert len({(row["line"], row.get("fact")) for row in ORDINARY}) == len(ORDINARY)
    for needed in (
        "zero-downtime",
        "two-way",
        "one-on-one",
        "first-year",
        "second-largest",
        "third-party",
        "Six Sigma",
        "half-time",
        "24/7",
        "quarter",
        "single",
        "double-entry",
    ):
        assert any(needed in row["line"] for row in ORDINARY), needed
    changed = [row for row in ORDINARY if "now" in row]
    assert all(len(row.get("why", "")) > 20 for row in changed), "every change says why"
    assert sum("fact" in row for row in ORDINARY) >= 10, "lines whose fact says the number"


@pytest.mark.parametrize("row", ORDINARY, ids=lambda row: str(row["line"]))
def test_an_ordinary_line_is_judged_as_it_was_before_numbers_in_words(
    row: dict[str, Any],
) -> None:
    _, findings = check_bullet(row["line"], [_ordinary_fact(row)])
    assert sorted(str(x.kind) for x in findings) == row.get("now", row["before"])


_SAID = [r for r in ORDINARY if "fact" in r and not r.get("now", r["before"])]


@pytest.mark.parametrize("row", _SAID, ids=lambda r: str(r["line"]))
def test_a_line_whose_fact_says_the_number_in_words_passes(row: dict[str, Any]) -> None:
    assert len(_SAID) >= 10
    assert check_bullet(row["line"], [_ordinary_fact(row)]) == (Verdict.PASS, [])


# The second review's lines. Each passed where it should not have, in the check before it
# read numbers in words in full or in the first version that did: a reading no person would
# mean, a unit that doesn't fit, a figure that is not the number, or a number that was no
# longer read at all.
@pytest.mark.parametrize(
    ("line", "said", "numbers"),
    [
        ("Ran twenty five-person teams", "Ran a team of 25", [25]),
        ("Renovated twenty two-bedroom apartments", "Renovated apartments", [22]),
        ("Gave a thirty-second pitch", "Gave a pitch", [3]),
        ("Delivered three quarters of record growth", "Delivered growth", [4]),
        ("Delivered eight quarters of growth", "Delivered growth", [2]),
        ("Kept two quarters of the accounts", "Kept accounts", [50]),
        ("Held tolerances of two thousandths of an inch", "Held 0.005 inch", [0.005]),
        ("Held tolerances of three thousandths of an inch", "Held 0.001 inch", [0.001]),
        ("Raised sales by fifty percent", "Won 50 clients", [{"value": 50, "unit": "clients"}]),
        ("Managed twenty engineers", "Cut churn by 20%", [{"value": 20, "unit": "%"}]),
        ("Kept half of the accounts", "Kept 50 accounts", [{"value": 50, "unit": "accounts"}]),
        ("Trained on 3e1 samples", "Trained on 25 samples", [25]),
        ("Raised 0 lakh rupees", "Raised 144 rupees", [144]),
        ("Opened 12 MN stores", "Opened 12 stores", [12]),
        ("\u7ba1\u740620\u540d\u5458\u5de5", "\u7ba1\u7406\u5458\u5de5", []),
        ("\u58f2\u4e0a\u309250%\u6539\u5584", "\u58f2\u4e0a\u3092\u6539\u5584", []),
        (
            "\u4f7f\u7528Python \u5f00\u53d1\u6570\u636e\u7ba1\u9053",
            "\u4f7f\u7528 \u5f00\u53d1",
            [],
        ),
        ("Worked for the O'Brien family office", "Worked for a family office", []),
        ("Worked for the O\u2019Brien family office", "Worked for the O'Neill family office", []),
        ("Interned at the l'Or\u00e9al head office", "Interned at a head office", []),
        ("Raised $5 Million in funding", "Raised $5 in funding", [5]),
        ("Cut churn by 40 per cent", "Kept 40 clients", [{"value": 40, "unit": "clients"}]),
    ],
)
def test_a_line_passes_on_none_of_these_facts(line: str, said: str, numbers: list[Any]) -> None:
    backing = fact("f", text=said, numbers=_quantities(numbers))
    assert check_bullet(line, [backing])[0] is Verdict.FAIL


# The third review's lines: the pattern a resume uses most, result and then method.
@pytest.mark.parametrize(
    ("line", "percent"),
    [
        ("Reduced readmissions by a third using follow-up calls", 33),
        ("Grew sales by a third year over year", 33),
        ("Reduced food waste by a third by tracking orders", 33),
        ("Cut onboarding time in half by rewriting the guide", 50),
        ("Cut onboarding time by more than half using macros", 50),
        ("Cut onboarding time in almost half via macros", 50),
        ("Raised output by at least a quarter company-wide", 25),
    ],
)
def test_a_fraction_before_its_method_needs_a_figure(line: str, percent: int) -> None:
    verdict, findings = check_bullet(line, [fact("bare")])
    assert verdict is Verdict.FAIL
    assert [x.kind for x in findings] == [FindingKind.UNRESOLVED_NUMBER]
    backed = fact("backed", numbers=_quantities([{"value": percent, "unit": "%"}]))
    assert check_bullet(line, [backed]) == (Verdict.PASS, [])
    assert check_bullet(line, [fact("said", text=line)]) == (Verdict.PASS, [])


@pytest.mark.parametrize(
    ("line", "figure", "passes"),
    [
        ("Raised over a million dollars", 1_003_000, True),
        ("Raised a million dollars", 1_003_000, False),
        ("Raised over a million dollars", 1_300_000, False),
        ("Served more than two hundred clients", 201, True),
        ("Served two hundred clients", 201, False),
        ("Served more than two hundred clients", 210, False),
        ("Trained nearly fifty analysts", 49.8, True),
        ("Trained nearly fifty analysts", 48, False),
        ("Kept over ninety-nine percent of the accounts", 99.2, True),
    ],
)
def test_a_rough_number_in_words_passes_within_its_digits_tolerance(
    line: str, figure: float, passes: bool
) -> None:
    unit = "%" if "percent" in line else None
    backing = fact("f", numbers=_quantities([{"value": figure, "unit": unit}]))
    assert (check_bullet(line, [backing])[0] is Verdict.PASS) is passes


def test_a_refused_number_in_words_says_what_to_do() -> None:
    _, findings = check_bullet("Led twenty-five engineers", [fact("bare")])
    assert [x.detail for x in findings] == [
        "'twenty-five' (25) is not derivable from the cited facts; if a cited fact states this "
        "number, record it in the fact's numbers or write it as the fact does"
    ]


@pytest.mark.parametrize(
    ("line", "said"),
    [
        ("Led five engineers", "Led the team for the fifth year"),  # a rank is no count
        ("Ranked fifth in the final", "Led five engineers"),
        ("Led two engineers", "Fixed it in a couple of clicks"),
        ("Bought twelve laptops", "Bought a dozen laptops"),
        ("Grew usage fivefold", "Grew usage with five people"),
        ("Led five engineers", "Grew usage fivefold"),
        ("Led twenty engineers", "Led twenty-five engineers"),
        ("Kept half of the accounts", "Kept 50 accounts"),
    ],
)
def test_a_facts_words_back_a_number_only_in_the_same_kind_of_words(line: str, said: str) -> None:
    """As before this change: "five" needed the word "five". Mutation: compare amounts
    alone -- "for the fifth year" backs "five engineers"."""
    verdict, findings = check_bullet(line, [fact("f", text=said)])
    assert verdict is Verdict.FAIL
    assert [x.kind for x in findings] == [FindingKind.UNRESOLVED_NUMBER]


# --- names in any script with capitals ----------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "Élan",  # Latin with an accent, the final review's own
        "E\u0301lan",  # the same, the accent typed as its own character
        "Østfold",
        "Яндекс",  # Cyrillic
        "Αθήνα",  # Greek
        "Երևան",  # Armenian
        "ǅemal",  # a title-case letter, neither upper nor lower
        "\uff25\uff4c\uff41\uff4e",  # "Elan" in full-width Latin letters
    ],
)
def test_a_name_is_checked_whatever_letter_it_begins_with(name: str) -> None:
    line = f"Built reports with {name} for a year"
    verdict, findings = check_bullet(line, [fact("bare", text="Built reports for a year")])
    assert verdict is Verdict.FAIL
    assert [x.kind for x in findings] == [FindingKind.UNSUPPORTED_NAME]
    stated = fact("stated", text=f"Built reports with {name} for a year")
    assert check_bullet(line, [stated]) == (Verdict.PASS, [])


def test_an_accent_typed_apart_is_the_same_name() -> None:
    stated = fact("stated", text="Built reports with Élan for a year")
    line = "Built reports with E\u0301lan for a year"
    assert check_bullet(line, [stated]) == (Verdict.PASS, [])
    other = fact("other", text="Built reports with E\u0301cole for a year")
    assert check_bullet(line, [other])[0] is Verdict.FAIL


@pytest.mark.parametrize("quote", ["'", "\u2019"])
@pytest.mark.parametrize(
    "name", ["Veterans' Hospital", "Farmers' Market", "Teachers' Union", "Nurses' Association"]
)
def test_a_plural_possessive_in_a_name_is_found(name: str, quote: str) -> None:
    """The third review's: refused though the fact is the same line. Mutation: let any
    apostrophe keep a word open."""
    line = f"Volunteered at the {name} on weekends".replace("'", quote)
    for typed in ("'", "\u2019"):
        same = fact("f", text=line.replace(quote, typed))
        assert check_bullet(line, [same]) == (Verdict.PASS, [])
    verdict, findings = check_bullet(line, [fact("other", text="Volunteered on weekends")])
    assert verdict is Verdict.FAIL
    assert {x.kind for x in findings} == {FindingKind.UNSUPPORTED_NAME}


@pytest.mark.parametrize(("opens", "shuts"), [("'", "'"), ("\u2018", "\u2019")])
def test_a_word_in_single_quotes_is_the_word(opens: str, shuts: str) -> None:
    line = f"Wrote for {opens}Wired{shuts} each month"
    for said in (line, "Wrote for Wired each month", "Wrote for 'Wired' each month"):
        assert check_bullet(line, [fact("f", text=said)]) == (Verdict.PASS, [])
    assert check_bullet(line, [fact("f", text="Wrote each month")])[0] is Verdict.FAIL
    # And quotes hide no claim word.
    claim = f"Won the {opens}award{shuts} for the club"
    _, findings = check_bullet(claim, [fact("f", text="Joined the club")])
    assert [x.kind for x in findings] == [FindingKind.UNSUPPORTED_CLAIM_WORD]
    assert check_bullet(claim, [fact("f", text="Won an award")]) == (Verdict.PASS, [])


@pytest.mark.parametrize("quote", ["'", "\u2019"])
def test_the_possessive_of_a_name_with_an_apostrophe_is_the_name(quote: str) -> None:
    line = f"Managed O{quote}Brien{quote}s accounts"
    assert check_bullet(line, [fact("f", text="Managed accounts for O'Brien")]) == (
        Verdict.PASS,
        [],
    )
    google = f"Managed Google{quote}s accounts"
    assert check_bullet(google, [fact("f", text="Managed accounts for Google")]) == (
        Verdict.PASS,
        [],
    )
    for other in ("Managed accounts for Brien", "Managed accounts for O'Neil", "Managed accounts"):
        assert check_bullet(line, [fact("f", text=other)])[0] is Verdict.FAIL, other
        assert check_bullet(google, [fact("f", text=other)])[0] is Verdict.FAIL, other


@pytest.mark.parametrize("name", ["阿里巴巴", "سامسونج", "टाटा", "삼성"])
def test_a_name_in_a_script_without_capitals_is_not_checked(name: str) -> None:
    """Left open, and said in docs/limitations.md: nothing marks such a word as a name."""
    line = f"Built reports with {name} for a year"
    assert check_bullet(line, [fact("bare", text="Built reports for a year")]) == (
        Verdict.PASS,
        [],
    )


def test_a_character_without_width_hides_neither_a_number_nor_a_name() -> None:
    """Such a character sits inside a word or parts two; the line is read both ways, and has
    to stand both ways. Found by the reviewer: taken out only, "twenty\u200bfive" and
    "of\u200b20" became one word each and were not read."""
    bare = fact("bare")
    for line in (
        "Led twen\u00adty engineers",
        "Led twenty\u200b-five engineers",
        "Led twenty\u200bfive engineers",
        "Led twenty\u2060five engineers",
        "Led twen\u200ety engineers",
        "Led 4\u200b0 engineers",
        "Ran a crew of\u200b20 engineers",
        "Cut costs by\u200b40%",
        "Led \ufb01fty engineers",
    ):
        verdict, findings = check_bullet(line, [bare])
        assert verdict is Verdict.FAIL, line
        assert {x.kind for x in findings} == {FindingKind.UNRESOLVED_NUMBER}, line
    verdict, findings = check_bullet("Built reports with Py\u200bthon", [bare])
    assert FindingKind.UNKNOWN_ENTITY in [x.kind for x in findings]
    backed = fact("backed", numbers={"n": Quantity(value=25)})
    assert check_bullet("Led twenty\u200bfive engineers", [backed]) == (Verdict.PASS, [])
    assert check_bullet("Led twenty\u00ad-five engineers", [backed])[0] is Verdict.FAIL


# --- time -----------------------------------------------------------------------------------


def test_a_line_takes_under_ten_milliseconds_and_two_thousand_characters_under_half_a_second() -> (
    None
):
    import time

    backed = fact(
        "t",
        text="Cut the review queue by a third with twenty-five people",
        numbers={"queue": Quantity(value=300)},
    )

    def fastest(text: str) -> float:
        took: list[float] = []
        for _ in range(3):
            started = time.perf_counter()
            check_bullet(text, [backed])
            took.append(time.perf_counter() - started)
        return min(took)

    lines = [row["line"] for row in (*FORMS, *ORDINARY)]
    assert max(map(fastest, lines)) < 0.010
    assert check_bullet("Trained on 1e309 samples", [backed])[0] is Verdict.FAIL
    # The reviewer's slow texts: each "half" searched everything before it.
    for text in (
        "a" * 1200 + " half" * 160,
        " " * 1200 + "x half " * 115,
        "9" * 2000,
        "1\u00bd " * 667,
        "twenty\u200b" * 286,
    ):
        assert fastest(text[:2000]) < 0.5, text[:20]
    # The second review's: 20,000 digits in a row took 13.5 s.
    for long in ("9" * 20_000, "9" * 19_999 + "\u00bd", "twenty-" * 2_900, "12 " * 6_000):
        assert fastest(long) < 0.5, long[:12]
    for filler in (
        " ".join(lines),
        "twenty-five thousand three hundred and forty-two ",
        "a third of half a dozen and a half ",
        "Élan x40 .5M 1e6 ½ ",
        "one hundred and " * 3 + "a ",
    ):
        text = (filler * (2000 // len(filler) + 1))[:2000]
        assert len(text) == 2000 and fastest(text) < 0.5, filler[:40]


def test_a_facts_words_are_read_fact_by_fact() -> None:
    """Joined into one text, "... by a third" before the next fact's first word would read
    as "a third <thing>", an ordinal, and back nothing. Found on the second-reader set."""
    first = fact("a", text="Relabelled the racking, which cut picking errors by a third")
    second = fact("b", text="Ran a refresher course for nine drivers", entities=["Racking"])
    line = "Relabelled the racking, reducing picking errors by a third, and taught nine drivers"
    assert check_bullet(line, [first, second]) == (Verdict.PASS, [])
