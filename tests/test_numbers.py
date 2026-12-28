import pytest

from core.checks.numbers import parse_numbers, read_words, values_match


def test_plain_integer() -> None:
    assert [n.value for n in parse_numbers("cut queue to 300 items")] == [300.0]


def test_thousands_separators_and_magnitude_suffixes_agree() -> None:
    a = parse_numbers("1,200,000 records")[0].value
    b = parse_numbers("1.2M records")[0].value
    c = parse_numbers("1.2 million records")[0].value
    assert a == b == c == 1_200_000.0


def test_percentages_are_flagged() -> None:
    parsed = parse_numbers("reduced review volume 40%")[0]
    assert parsed.value == 40.0
    assert parsed.is_percent


def test_decimal_is_not_split_by_sentence_period() -> None:
    assert [n.value for n in parse_numbers("Raised AUC to 0.83. Shipped it.")] == [0.83]


def test_years_are_parsed_as_numbers_not_magnitudes() -> None:
    assert [n.value for n in parse_numbers("from 2024 to 2025")] == [2024.0, 2025.0]


def test_currency_units_are_captured() -> None:
    parsed = parse_numbers("saved $12k annually")[0]
    assert parsed.value == 12_000.0
    assert parsed.unit == "USD"


def test_rounding_within_tolerance_matches() -> None:
    assert values_match(claimed=40.0, source=40.0)
    assert values_match(claimed=0.83, source=0.8312)
    assert not values_match(claimed=40.0, source=44.0)


def test_rounding_up_is_not_allowed() -> None:
    # 39.6 may be reported as 39.6 or 40 only if within tolerance; 39.6 -> 45 is not.
    assert not values_match(claimed=45.0, source=39.6)


def test_metres_with_space_are_not_read_as_millions() -> None:
    assert [n.value for n in parse_numbers("ran a 300 m leg")] == [300.0]


def test_mph_is_not_read_as_a_magnitude_suffix() -> None:
    # This also proves the unconsumed letter run is excluded from `raw`,
    # not just from the resolved value.
    parsed = parse_numbers("throughput 300mph")[0]
    assert parsed.value == 300.0
    assert parsed.raw == "300"


def test_mbps_is_not_read_as_millions() -> None:
    assert [n.value for n in parse_numbers("link at 1.2Mbps")] == [1.2]


def test_milliseconds_are_not_read_as_a_magnitude_suffix() -> None:
    assert [n.value for n in parse_numbers("cut latency 900ms")] == [900.0]


def test_mm_abbreviation_is_not_treated_as_millions() -> None:
    assert [n.value for n in parse_numbers("2mm tolerance")] == [2.0]


def test_capital_k_abbreviation_with_no_space_attaches() -> None:
    assert [n.value for n in parse_numbers("grew to 5K users")] == [5000.0]


def test_word_magnitude_with_space_attaches() -> None:
    assert [n.value for n in parse_numbers("handled 12 thousand requests")] == [12000.0]


def test_billion_word_attaches() -> None:
    assert [n.value for n in parse_numbers("3 billion rows")] == [3_000_000_000.0]


def test_spaced_single_letter_abbreviation_is_accepted_cost() -> None:
    # A single-letter magnitude abbreviation separated by whitespace from its
    # digits is deliberately not attached, by the same rule that keeps
    # "300 m" from being read as 300 million: a bare letter after whitespace
    # is not treated as a magnitude, even when the writer meant "M" for
    # "million". This trades a rarer miss (a spaced capital M) for avoiding
    # a more common false positive (a physical/rate unit directly following
    # the number, with no space).
    assert [n.value for n in parse_numbers("1.2 M records")] == [1.2]


def test_grouped_thousands_with_a_decimal_tail_is_one_number() -> None:
    # Without a decimal tail on the grouped-thousands branch, this parsed as
    # two unrelated numbers: 1200.0 and 50.0.
    assert [n.value for n in parse_numbers("1,200.50 total")] == [1200.5]


def test_currency_symbol_separated_by_a_space_still_attaches() -> None:
    parsed = parse_numbers("$ 12 fee")[0]
    assert parsed.value == 12.0
    assert parsed.unit == "USD"


def test_currency_with_space_and_grouped_decimal_together() -> None:
    parsed = parse_numbers("budget of $ 1,500.75 approved")[0]
    assert parsed.value == 1500.75
    assert parsed.unit == "USD"


def test_percent_flag_is_not_set_when_the_percent_sign_was_not_consumed() -> None:
    # "ms" is not a magnitude, so the match ends after "300"; the "%" that
    # follows "ms" belongs to no captured number and must not flip the flag.
    parsed = parse_numbers("300ms% weird")[0]
    assert parsed.raw == "300"
    assert not parsed.is_percent


def test_digit_run_embedded_in_a_lowercase_identifier_is_not_a_number() -> None:
    # "p99" is a percentile name, not a claim about the number 99. A digit
    # run with a letter immediately before it is part of an identifier, not
    # a standalone quantity, at every position inside the run — not just the
    # first — so nothing is parsed, rather than a truncated "9".
    assert parse_numbers("p99 latency improved") == []


def test_digit_run_embedded_in_an_uppercase_identifier_is_not_a_number() -> None:
    # "H100" is a product name; "100" is not a separately claimed quantity.
    assert parse_numbers("ran it on an H100") == []


def test_digit_suffix_on_a_short_identifier_is_not_a_number() -> None:
    # "S3" and "GPT4" are technology names whose trailing digit is part of
    # the name, not a number claimed about anything.
    assert parse_numbers("used S3 and GPT4") == []


def test_dotted_version_identifier_is_not_a_number() -> None:
    # Every digit in "v1.2.3" is preceded by a letter or a ".", so the guard
    # rejects the whole run rather than parsing a fragment of it.
    assert parse_numbers("shipped v1.2.3") == []


def test_number_after_a_letter_prefixed_identifier_is_still_parsed() -> None:
    # The guard only blocks a digit run that is directly glued to a
    # preceding letter/digit/dot; a genuine number elsewhere in the same
    # sentence, separated by whitespace, is unaffected.
    assert [n.value for n in parse_numbers("on the H100, cut latency 40%")] == [40.0]


@pytest.mark.parametrize(
    ("text", "step"),
    [("0.83", 0.01), ("44%", 1.0), ("1.2M", 100_000.0), ("1.25 million", 10_000.0), ("$12k", 1e3)],
)
def test_step_is_the_place_value_of_the_last_printed_digit(text: str, step: float) -> None:
    [n] = parse_numbers(text)
    assert n.step == pytest.approx(step)


def test_a_claim_matches_a_source_that_rounds_to_it_at_its_last_digit() -> None:
    """Half a step either side matches; past it does not. Mutation: drop the
    step branch -- "1.2M" for 1_234_000 fails again."""
    assert values_match(claimed=1_200_000, source=1_234_000, step=100_000)
    assert values_match(claimed=1_200_000, source=1_250_000, step=100_000)
    assert not values_match(claimed=1_200_000, source=1_251_000, step=100_000)
    assert not values_match(claimed=40.0, source=44.0, step=1.0)


def test_the_tolerance_is_half_a_percent_either_side() -> None:
    """Pinned at the boundary: 0.4% off matches, 0.6% off does not, in both
    directions. Mutation: loosen the default tenfold -- this fails."""
    assert values_match(claimed=100.4, source=100.0)
    assert values_match(claimed=99.6, source=100.0)
    assert not values_match(claimed=100.6, source=100.0)
    assert not values_match(claimed=99.4, source=100.0)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Cut costs by -15%", [("-15%", -15.0)]),
        ("lost -$12k", [("-$12k", -12000.0)]),
        ("(\N{MINUS SIGN}3 items)", [("\N{MINUS SIGN}3", -3.0)]),
        # Not signs: a range, a date range, a hyphenated word, a spaced dash.
        ("10-15 items", [("10", 10.0), ("15", 15.0)]),
        ("2023-2024", [("2023", 2023.0), ("2024", 2024.0)]),
        ("mid-2024", [("2024", 2024.0)]),
        ("Python - 5 years", [("5", 5.0)]),
    ],
)
def test_a_written_sign_is_kept_only_where_it_is_one(
    text: str, expected: list[tuple[str, float]]
) -> None:
    """Mutation: drop the sign branch -- the minus is lost again; let it
    follow any character -- "10-15" reads as 10 and -15."""
    assert [(n.raw, n.value) for n in parse_numbers(text)] == expected


@pytest.mark.parametrize("word", ["percent", "percentage", "pct"])
def test_a_spelled_out_percent_is_a_percentage(word: str) -> None:
    """Mutation: read only the "%" glyph -- "15 percent" becomes a count and
    can be grounded by a fact that counted 15 of something."""
    (n,) = parse_numbers(f"Cut costs 15 {word}")
    assert (n.value, n.is_percent) == (15.0, True)
    assert n.raw == f"15 {word}"


# --- more ways of writing digits ----------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("a .5M budget", 500_000.0),
        ("saved $.5M", 500_000.0),
        ("grew usage x40", 40.0),
        ("grew usage x2.5", 2.5),
        ("a 5bn fund", 5e9),
        ("a 5 bn fund", 5e9),
        ("a 5mn fund", 5e6),
        ("a 5 mln fund", 5e6),
        ("a 5MM fund", 5e6),
        ("a 5tn fund", 5e12),
        ("3 trillion rows", 3e12),
        ("3 hundred rows", 300.0),
        ("3 dozen rows", 36.0),
        ("5 lakh rupees", 5e5),
        ("2 crore rupees", 2e7),
        ("1.200.000 rows", 1_200_000.0),
        ("1e6 samples", 1e6),
        ("a rate of 1e-4", 1e-4),
        ("\uff14\uff10 rows", 40.0),  # full-width digits
    ],
)
def test_digits_are_read_with_their_magnitude_however_it_is_written(
    text: str, value: float
) -> None:
    """Mutation: drop any one branch -- the digits are read without it ("5bn" as 5), or not
    at all (".5M", "x40")."""
    assert [n.value for n in parse_numbers(text)] == [pytest.approx(value)]


@pytest.mark.parametrize(
    "text",
    [
        "x86 assembly",
        "x64 builds",
        "x11 forwarding",
        "x509 certificates",
        "an x264 encoder",
        "p99 latency",
        "max40",
    ],
)
def test_digits_inside_a_name_are_still_no_number(text: str) -> None:
    """The small x before digits is a multiple only where it is no name's first letter."""
    assert parse_numbers(text) == []


def test_one_group_of_three_after_a_point_is_a_decimal() -> None:
    assert [n.value for n in parse_numbers("a 1.200 ratio")] == [1.2]


def test_a_letter_of_any_script_before_digits_makes_them_part_of_a_word() -> None:
    assert parse_numbers("r\u00e9sum\u00e940") == []


# --- numbers in words ---------------------------------------------------------------------

_UNITS = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]
_TENS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def _spell(n: int, hyphen: str = "-", conj: str = " ") -> str:
    """`n` in English words, the way a resume would write it."""
    if n < 20:
        return _UNITS[n]
    if n < 100:
        tens, unit = divmod(n, 10)
        return _TENS[tens - 2] + (f"{hyphen}{_UNITS[unit]}" if unit else "")
    if n < 1000:
        hundreds, rest = divmod(n, 100)
        tail = f"{conj}{_spell(rest, hyphen, conj)}" if rest else ""
        return f"{_UNITS[hundreds]} hundred{tail}"
    for size, name in ((10**9, "billion"), (10**6, "million"), (10**3, "thousand")):
        if n >= size:
            head, rest = divmod(n, size)
            tail = f" {_spell(rest, hyphen, conj)}" if rest else ""
            return f"{_spell(head, hyphen, conj)} {name}{tail}"
    raise AssertionError(n)


@pytest.mark.parametrize("hyphen", ["-", " ", "\u2011"])
@pytest.mark.parametrize("conj", [" ", " and "])
def test_every_number_up_to_two_thousand_is_read_as_spelled(hyphen: str, conj: str) -> None:
    """Mutation: break any rule of what may follow what -- some number here reads wrong, or
    as two."""
    for n in [*range(2, 2001), 12_345, 100_000, 250_000, 999_999, 1_000_000, 2_500_000, 10**9]:
        words = _spell(n, hyphen, conj)
        read = read_words(f"Handled {words} tickets")
        assert [(w.raw, w.values) for w in read] == [(words, (float(n),))], (n, words)


def test_two_numbers_side_by_side_stay_two() -> None:
    def values(text: str) -> list[float]:
        return [w.values[0] for w in read_words(text)]

    assert values("grades two three and four") == [2.0, 3.0, 4.0]
    assert values("hired twenty, trained thirty") == [20.0, 30.0]
    assert values("between five and ten") == [5.0, 10.0]
    assert values("served five hundred and trained fifty") == [500.0, 50.0]
    assert values("twenty ten") == [20.0, 10.0]


@pytest.mark.parametrize(
    ("text", "values", "shares"),
    [
        ("by a third", (1 / 3,), (100 / 3,)),
        ("one-third of them", (1 / 3,), (100 / 3,)),
        ("two thirds of them", (2 / 3,), (200 / 3,)),
        ("three-quarters of them", (0.75,), (75.0,)),
        ("a quarter of them", (0.25,), (25.0,)),
        ("half of them", (0.5,), (50.0,)),
        ("one half of them", (0.5,), (50.0,)),
        ("by \u00bd", (0.5,), (50.0,)),
        ("a fifth of them", (5.0, 0.2), (20.0,)),
        ("2\u00bd times", (2.5,), ()),
        ("two and a half years", (2.5,), ()),
        ("2 and a half years", (2.5,), ()),
        ("a year and a half", (1.5,), ()),
        ("half a million readers", (500_000.0,), ()),
        ("half a dozen servers", (6.0,), ()),
        ("two and a half million readers", (2_500_000.0,), ()),
    ],
)
def test_fractions_and_halves_are_read(
    text: str, values: tuple[float, ...], shares: tuple[float, ...]
) -> None:
    (read,) = read_words(text)
    assert read.values == pytest.approx(values) and read.shares == pytest.approx(shares)


@pytest.mark.parametrize(
    "text",
    [
        "one of the reviewers",
        "a third office",
        "ranked third",
        "the first half of the year",
        "each quarter",
        "a half-time job",
        "zero-downtime deploys",
        "two-way sync",
        "a two-pronged approach",
        "twelve-factor services",
        "a twofold purpose",
        "the eleven-plus exam",
        "models in half precision",
        "a half marathon",
        "worked half days",
        "the back half of the year",
        "a third year as a mentor",
        "a third and larger warehouse",
        "a quarter of record bookings",
        "never needed to be told twice",
        "guided a couple through a purchase",
        "a tenant often attended",
        "in their twenties",
        "the second-largest team",
    ],
)
def test_words_that_only_look_like_a_number_are_not_read(text: str) -> None:
    assert read_words(text) == []


def test_a_fraction_is_backed_by_its_share_and_a_count_is_not() -> None:
    (third,) = read_words("by a third")
    assert third.backed_by(0.33) and third.backed_by(33, share=True)
    assert not third.backed_by(33) and not third.backed_by(30, share=True)
    (twenty,) = read_words("twenty people")
    assert twenty.backed_by(20) and not twenty.backed_by(20, share=True)
    assert not twenty.backed_by(21) and not twenty.backed_by(2)


@pytest.mark.parametrize(
    ("text", "values"),
    [
        ("trained twentyfive analysts", [25.0]),
        ("between one hundred and two hundred tickets", [100.0, 200.0]),
        ("one thousand and two hundred tickets", [1200.0]),
        ("three hundred and fifty thousand tickets", [350_000.0]),
        ("the five-hundredth customer", [500.0]),
        ("a budget of two point five million", [2_500_000.0]),
        ("ninety-nine point nine percent uptime", [99.9]),
        ("the top one percent", [1.0]),
        ("a two-and-a-half-year apprenticeship", [2.5]),
        ("a quarter-million a year", [250_000.0]),
        ("a quarter of a million readers", [250_000.0]),
        ("three quarters of a million readers", [750_000.0]),
        ("by half a percent", [0.5]),
        ("grew the list 2 \u00bd times", [2.5]),
        ("trained S\u0130X analysts", [6.0]),  # a Turkish dotted capital I
        ("trained s\u0131x analysts", [6.0]),  # and a dotless small one
    ],
)
def test_wordings_the_reviewer_found_are_read_as_one_number(text: str, values: list[float]) -> None:
    """Each was read wrong, or crashed, in the first version: "one hundred and two hundred"
    as 102 and 100, "five-hundredth" as five of a hundred, "S\u0130X" as a KeyError."""
    assert [w.values[0] for w in read_words(text)] == pytest.approx(values)


def test_an_exponent_too_large_for_a_float_is_a_number_nothing_backs() -> None:
    """It raised OverflowError. Mutation: drop the guard -- it does again."""
    (number,) = parse_numbers("trained on 1e309 samples")
    assert number.value == float("inf") and not values_match(number.value, 1.0, step=number.step)


# --- a half, a third and a quarter after "by" and "in" ------------------------------------


def _values(text: str) -> list[float]:
    return [w.values[0] for w in read_words(text)]


# What may follow the amount: the third review's words, then other ways a line goes on.
_GOES_ON = [
    *("using follow-up calls", "year over year", "by tracking orders", "by rewriting the guide"),
    *("via a new form", "without new staff", "annually", "overall", "despite a hiring freeze"),
    *("company-wide", "company wide", "year-over-year", "quarter over quarter", "month on month"),
    *("team-wide", "store by store", "region by region", "week after week", "year to date"),
    *("through automation", "with one script", "after the launch", "before the deadline"),
    *("in the spring", "within a month", "during the pilot", "since the launch", "while hiring"),
    *("and kept quality", "or more", "across every site", "for the whole team", "on average"),
    *("at the main site", "per week", "from the old level", "to a new low", "under a new plan"),
    *("against the plan", "among new hires", "thanks to a checklist", "because of a new form"),
    *("so nobody waited", "when demand rose", "where it mattered", "until the freeze ended"),
    *("once the tool shipped", "as planned", "but kept the staff", "yet kept quality"),
    *("again", "almost overnight", "already", "also", "consistently", "directly", "each month"),
    *("every week", "globally", "immediately", "last spring", "monthly", "nationally", "nightly"),
    *("quickly", "simply", "successfully", "together", "instead", "alone", "there"),
    *("customers said", "the first time", "leading to fewer calls"),
    *("saving hours", "resulting in fewer calls", "plus fewer calls", "versus the old tool"),
    *("compared with before", "relative to the old tool", "; kept quality", ", kept quality"),
    *("(audited)", "\u2014 the largest drop", "- the largest drop", ""),
]
_ROUGH = [
    *("", "more than ", "nearly ", "about ", "over ", "at least ", "almost ", "just under "),
    *("slightly more than ", "a little over ", "an average of ", "no less than ", "well over "),
    *("in excess of ", "between "),
]


@pytest.mark.parametrize(
    ("said", "value"),
    [
        *[(f"{by} {half}", 0.5) for by in ("by", "in") for half in ("half", "a half", "one half")],
        *[(f"{by} {third}", 1 / 3) for by in ("by", "in") for third in ("a third", "one third")],
        *[("by a quarter", 0.25), ("by one quarter", 0.25), ("by one-third", 1 / 3)],
    ],
)
def test_a_fraction_after_by_or_in_is_read_whatever_follows(said: str, value: float) -> None:
    """The third review's gap: "by a third using follow-up calls" and "in half by rewriting
    the guide" passed with nothing behind them, because a list named the words that may
    follow. Mutation: ask `_AFTER_A_FRACTION` here too -- most of these go unread."""
    assert len(set(_GOES_ON)) >= 60
    by, amount = said.split(" ", 1)
    for rough in _ROUGH:
        for rest in _GOES_ON:
            text = f"Cut costs {by} {rough}{amount} {rest}".rstrip()
            assert _values(text) == pytest.approx([value]), text


@pytest.mark.parametrize(
    "text",
    [
        "audited by a third party",
        "audited by a third-party firm",
        "audited by a third independent reviewer",
        "scored by a third reviewer using a rubric",
        "used by third parties",
        "led by a third year student",
        "wrote it in a third language",
        "opened stores in a third country",
        "wrote in a third-person voice",
        "enrolled in a third year after the break",
        "trained in half precision using two-way sync",
        "ran in half-duplex mode",
        "paid in half days",
        "booked in half hour blocks",
        "out by half past the hour",
        "reported revenue by quarter",
        "sorted spend by quarter and region",
    ],
)
def test_the_nouns_that_make_a_name_of_a_fraction(text: str) -> None:
    assert read_words(text) == []


def test_an_adjective_or_a_range_hides_no_fraction() -> None:
    """Found by this change's own review: each passed with nothing behind it."""
    for text, value in (
        ("cut costs by an additional third", 1 / 3),
        ("cut costs by an estimated quarter", 0.25),
        ("cut waits by a whopping third using kiosks", 1 / 3),
        ("cut injuries by a massive half through training", 0.5),
        ("cut page errors by a third client-side", 1 / 3),
        ("finished the audit in a quarter the hours", 0.25),
    ):
        assert _values(text) == pytest.approx([value]), text
    both = _values("cut costs by between a quarter and a third using macros")
    assert both == pytest.approx([0.25, 1 / 3])
    assert _values("covered nights by adding a third shift") == []
    assert _values("packed rice in half pound bags") == []


def test_in_a_quarter_is_a_time_but_before_what_it_shortens() -> None:
    for text in ("closed ten deals in a quarter using cold calls", "shipped it in under a quarter"):
        assert 0.25 not in _values(text), text
    for text in (
        "did it in a quarter the time",
        "did it in under a quarter of the time",
        "did it in a quarter the usual time",
        "did it in one quarter the time",
    ):
        assert _values(text) == [0.25], text


def test_an_en_dash_after_a_fraction_parts_two_clauses() -> None:
    for text in ("cut costs by a third\u2013mostly by reuse", "cut it in half\u2013by reuse"):
        assert len(_values(text)) == 1, text
    assert _values("audited by a third\u2013party firm") == []


def test_nearly_three_quarters_may_be_a_share_or_nine_months() -> None:
    (read,) = read_words("cut costs by nearly three quarters using macros")
    assert read.backed_by(75, share=True) and read.backed_by(3) and not read.backed_by(4)


# --- a rough number in words --------------------------------------------------------------


@pytest.mark.parametrize(
    ("words", "digits"),
    [
        ("a million", "1,000,000"),
        ("two hundred", "200"),
        ("fifty", "50"),
        ("twenty-five", "25"),
        ("a dozen", "12"),
        ("two and a half", "2.5"),
        ("half a million", "500,000"),
        ("three", "3"),
    ],
)
@pytest.mark.parametrize(
    "rough",
    ["over", "more than", "nearly", "almost", "about", "around", "at least", "up to", "just under"],
)
def test_a_rough_number_in_words_is_rounded_as_its_digits_are(
    rough: str, words: str, digits: str
) -> None:
    """Mutation: keep it exact -- "over a million" is refused on 1,003,000."""
    (said,) = read_words(f"served {rough} {words} people")
    (written,) = parse_numbers(f"served {rough} {digits} people")
    (exact,) = read_words(f"served {words} people")
    assert said.values == (written.value,)
    for off in (0, 0.003, -0.003, 0.0049, 0.006, -0.02, 0.1, -0.1, 0.3, -0.5, 1.0):
        figure = written.value * (1 + off)
        assert said.backed_by(figure) == values_match(written.value, figure, step=written.step)
        assert exact.backed_by(figure) == (off == 0)


def test_a_rough_rank_or_multiple_stays_exact() -> None:
    for text in ("ranked about fifth", "grew nearly fivefold", "grew it more than twice as fast"):
        (read,) = read_words(text)
        assert not read.rough and not read.backed_by(read.values[0] * 1.004), text
