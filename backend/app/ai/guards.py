"""Checks on what the model wrote, run before an answer reaches a user.

The model may repeat dates and day counts from the project data but must never work out new
ones. These checks make that enforceable: a date or day count that does not appear in the
context, or a citation to something the context does not contain, sends the answer back for one
corrective retry (see LLMService.generate), and a second failure is reported, not shown.

The checks cannot prove an answer is right. They catch the failure that matters most here: a
plausible schedule number the engine never produced.
"""

import re
from datetime import date

from app.ai.project_context import AssistantContext

_ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_MONTHS = {
    name: number
    for number, names in enumerate(
        (
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        ),
        start=1,
    )
    for name in names
}
_WRITTEN_DATE = re.compile(
    r"\b(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\.?\s+(\d{1,2}),?\s+(\d{4})\b",
    re.IGNORECASE,
)
_DAY_COUNT = re.compile(r"\b(\d+)(?:\s+|-)(?:calendar\s+|working\s+|business\s+)?days?\b", re.I)
_NUMBER = re.compile(r"(?<![\d.])\d+(?![\d.])")


def _dates_in(text: str) -> set[str]:
    found = {match.group(0) for match in _ISO_DATE.finditer(text)}
    for month, day, year in _WRITTEN_DATE.findall(text):
        try:
            found.add(date(int(year), _MONTHS[month.lower()], int(day)).isoformat())
        except ValueError:
            found.add(f"{year}-{month}-{day} (not a real date)")
    return found


def check_answer(
    answer: str,
    cited_issue_ids: list[str],
    cited_record_ids: list[str],
    context: AssistantContext,
) -> list[str]:
    """Problems with an answer, phrased as instructions the model can act on. Empty when clean."""
    problems = []

    unknown_issues = sorted(set(cited_issue_ids) - context.issue_ids)
    if unknown_issues:
        problems.append(
            f"cited_issue_ids contains ids that are not issues in the project data: "
            f"{', '.join(unknown_issues)}. Cite only issue ids from the data."
        )
    unknown_records = sorted(set(cited_record_ids) - set(context.records))
    if unknown_records:
        problems.append(
            f"cited_record_ids contains ids that are not records in the project data: "
            f"{', '.join(unknown_records)}. Cite only external_id values from the data."
        )

    known_dates = _dates_in(context.text)
    invented_dates = sorted(_dates_in(answer) - known_dates)
    if invented_dates:
        problems.append(
            f"the answer states dates that are not in the project data: "
            f"{', '.join(invented_dates)}. Do not calculate dates; repeat only dates that "
            f"appear in the data, written as YYYY-MM-DD."
        )

    known_numbers = set(_NUMBER.findall(context.text))
    invented_counts = sorted(
        {count for count in _DAY_COUNT.findall(answer) if count not in known_numbers}, key=int
    )
    if invented_counts:
        problems.append(
            f"the answer states day counts that are not in the project data: "
            f"{', '.join(invented_counts)} days. Do not add, subtract or estimate durations; "
            f"repeat only values such as slip_days, lag_days or total_float_days."
        )
    return problems
