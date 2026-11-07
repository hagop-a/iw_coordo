"""Date logic shared by the sequence and procurement checkers."""

from datetime import date

from app.domain.enums import SubmittalStatus
from app.domain.records import SubmittalRecord


def effective_approval_date(submittal: SubmittalRecord, data_date: date | None) -> date | None:
    """The date to treat as approval when checking whether downstream work can proceed.

    An approved submittal uses its actual date. Otherwise this is the required approval date.

    ASSUMPTION: an approval still outstanding cannot happen in the past, so the date is never
    earlier than the project's data date. An overdue submittal therefore keeps slipping.
    """
    if submittal.status == SubmittalStatus.APPROVED and submittal.approved_date:
        return submittal.approved_date
    candidates = [
        candidate for candidate in (submittal.required_approval_date, data_date) if candidate
    ]
    return max(candidates) if candidates else None


def deadline_sentence(action: str, deadline: date, data_date: date | None) -> str:
    """Describe a deadline, stating plainly when it has already gone by."""
    sentence = f"{action} by {deadline.isoformat()}."
    if data_date and deadline < data_date:
        sentence += f" That date is already past as of the {data_date.isoformat()} data date."
    return sentence
