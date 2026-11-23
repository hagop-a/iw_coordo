"""Parse and format the units drawings use: feet and inches, fractions, and steel sections.

Pure functions with no knowledge of any one drawing. Values are carried in inches as floats and
formatted back to the nearest sixteenth, the precision steel is detailed to.
"""

import re

_FRACTION = r"\d+\s*/\s*\d+"
# 38'-7 1/2", 38' - 7 1/2", 38'-7", 38'-0", 38', 7 1/2", 1/2", 0.75", 38.625'
_FEET_INCHES = re.compile(
    rf"""^\s*
    (?:(?P<feet>-?\d+(?:\.\d+)?)\s*')?
    \s*-?\s*
    (?:(?P<inches>\d+(?:\.\d+)?)(?:\s+(?P<frac>{_FRACTION}))?|(?P<bare_frac>{_FRACTION}))?
    \s*"?\s*$""",
    re.VERBOSE,
)
_SECTION = re.compile(
    r"^\s*(?P<shape>W|HSS|C|MC|L|WT|S|HP)\s*(?P<depth>\d+(?:\.\d+)?)\s*[xX×]\s*(?P<weight>\d+(?:\.\d+)?)\s*$"
)
_SECTION_IN_TEXT = re.compile(
    r"\b(?:W|WT|HP|MC|C|S)\s?\d{1,2}(?:\.\d+)?\s?[xX×]\s?\d{1,3}(?:\.\d+)?\b"
)


def _fraction(text: str) -> float:
    numerator, denominator = (int(part) for part in text.replace(" ", "").split("/"))
    return numerator / denominator


def parse_length(text: str) -> float | None:
    """Inches from text such as 38'-7 1/2", 1/2" or 0.75". None when the text is not a length.

    A bare number with no unit mark is read as inches, the convention for camber values.
    """
    match = _FEET_INCHES.match(text.replace("”", '"').replace("’", "'"))
    if not match or not any(match.group(name) for name in ("feet", "inches", "frac", "bare_frac")):
        return None
    feet = float(match["feet"]) if match["feet"] else 0.0
    inches = float(match["inches"]) if match["inches"] else 0.0
    if match["frac"]:
        inches += _fraction(match["frac"])
    if match["bare_frac"]:
        inches += _fraction(match["bare_frac"])
    sign = -1 if feet < 0 or (match["feet"] or "").startswith("-") else 1
    return sign * (abs(feet) * 12 + inches)


def _inches_part(inches: float, keep_zero: bool) -> str:
    """7 1/2, or 1/2 on its own unless keep_zero asks for 0 1/2 as in 1'-0 1/2"."""
    sixteenths = round(inches * 16)
    whole, remainder = divmod(sixteenths, 16)
    if remainder == 0:
        return f"{whole}"
    numerator, denominator = remainder, 16
    while numerator % 2 == 0:
        numerator, denominator = numerator // 2, denominator // 2
    if whole or keep_zero:
        return f"{whole} {numerator}/{denominator}"
    return f"{numerator}/{denominator}"


def format_feet_inches(inches: float) -> str:
    """38'-7 1/2" style, to the nearest sixteenth."""
    sign = "-" if inches < 0 else ""
    sixteenths = round(abs(inches) * 16)
    feet, remainder = divmod(sixteenths, 12 * 16)
    return f"{sign}{feet}'-{_inches_part(remainder / 16, keep_zero=True)}\""


def format_inches(inches: float) -> str:
    """3/4" or 6 1/2" style, to the nearest sixteenth."""
    sign = "-" if inches < 0 else ""
    return f'{sign}{_inches_part(abs(inches), keep_zero=False)}"'


def format_feet(feet: float) -> str:
    """An offset along a grid: 15' when it is whole feet, otherwise 7'-6"."""
    if abs(feet - round(feet)) < 1 / 24:
        return f"{round(feet)}'"
    return format_feet_inches(feet * 12)


def normalize_section(text: str) -> str | None:
    """W18X35, W 18x35 and W18×35 all become W18x35. None when the text is not a section."""
    match = _SECTION.match(text)
    if not match:
        return None
    return f"{match['shape']}{match['depth']}x{match['weight']}"


def find_section(text: str) -> str | None:
    """The first steel section named anywhere in a label, normalized."""
    match = _SECTION_IN_TEXT.search(text)
    return normalize_section(match.group(0)) if match else None


def section_weight(section: str) -> float | None:
    """Nominal weight in pounds per foot, the number after the x in W18x35."""
    match = _SECTION.match(section)
    return float(match["weight"]) if match else None
