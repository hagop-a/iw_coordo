import pytest

from app.domain.units import (
    find_section,
    format_feet,
    format_feet_inches,
    format_inches,
    normalize_section,
    parse_length,
    section_weight,
)


@pytest.mark.parametrize(
    ("text", "inches"),
    [
        ("38'-7 1/2\"", 463.5),
        ("38' - 7 1/2\"", 463.5),
        ("38'-6\"", 462.0),
        ("38'-0\"", 456.0),
        ("38'", 456.0),
        ("38.5'", 462.0),
        ('7 1/2"', 7.5),
        ('1/2"', 0.5),
        ("3/4", 0.75),
        ('0.75"', 0.75),
        ("-2'-6\"", -30.0),
        ("64’-1 1/2”", 769.5),
    ],
)
def test_parse_length(text, inches):
    assert parse_length(text) == pytest.approx(inches)


@pytest.mark.parametrize("text", ["", "-", "TOS", "W18x35", "about 3 feet"])
def test_parse_length_rejects_text_that_is_not_a_length(text):
    assert parse_length(text) is None


@pytest.mark.parametrize(
    ("inches", "text"),
    [
        (463.5, "38'-7 1/2\""),
        (462.0, "38'-6\""),
        (456.0, "38'-0\""),
        (769.5, "64'-1 1/2\""),
        (12 + 1 / 16, "1'-0 1/16\""),
        (-30.0, "-2'-6\""),
    ],
)
def test_format_feet_inches_round_trips(inches, text):
    assert format_feet_inches(inches) == text
    assert parse_length(text) == pytest.approx(inches)


def test_format_inches_and_feet():
    assert format_inches(0.75) == '3/4"'
    assert format_inches(6) == '6"'
    assert format_inches(6.5) == '6 1/2"'
    assert format_feet(15) == "15'"
    assert format_feet(7.5) == "7'-6\""


@pytest.mark.parametrize("text", ["W18x35", "W18X35", "W 18 x 35", "W18×35", " W18x35 "])
def test_section_spellings_normalize_to_one_form(text):
    assert normalize_section(text) == "W18x35"


def test_section_helpers():
    assert normalize_section("TOS 38'-6\"") is None
    assert find_section('W16x31 c=1/2"') == "W16x31"
    assert find_section("TOS 38'-6\"") is None
    assert section_weight("W24x62") == 62
    assert section_weight("not a section") is None
