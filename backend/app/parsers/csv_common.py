"""Shared CSV reading and per-cell validation."""

import csv
import io
import re
from collections.abc import Callable, Iterable
from datetime import date, datetime
from enum import StrEnum

from app.parsers.errors import ParseResult, RowError

_TRUE_VALUES = {"true", "yes", "y", "1"}
_FALSE_VALUES = {"false", "no", "n", "0", ""}

# ASSUMPTION: slashed dates are US month/day/year, the format US scheduling tools export.
_DATE_FORMATS = ((re.compile(r"^\d{4}-\d{2}-\d{2}$"), "%Y-%m-%d"),
                 (re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$"), "%m/%d/%Y"))  # fmt: skip


def decode_text(content: bytes) -> str:
    """Decode an upload. Spreadsheet exports are often UTF-8 with a BOM or Windows-1252."""
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("cp1252", errors="replace")


class Row:
    """One CSV row. Accessors record validation errors and return None on bad input."""

    def __init__(self, file: str, number: int, values: dict[str, str | None]):
        self.file = file
        self.number = number
        self.values = values
        self.errors: list[RowError] = []

    @property
    def source_ref(self) -> str:
        return f"{self.file}:row {self.number}"

    def error(self, field_name: str | None, message: str) -> None:
        self.errors.append(RowError(self.file, self.number, field_name, message))

    def text(self, name: str, required: bool = False) -> str | None:
        value = (self.values.get(name) or "").strip()
        if not value:
            if required:
                self.error(name, "is required")
            return None
        return value

    def date(self, name: str, required: bool = False) -> date | None:
        value = self.text(name, required)
        if value is None:
            return None
        for pattern, date_format in _DATE_FORMATS:
            if pattern.match(value):
                try:
                    return datetime.strptime(value, date_format).date()
                except ValueError:
                    break
        self.error(name, f"'{value}' is not a valid date (use YYYY-MM-DD)")
        return None

    def integer(self, name: str, default: int | None = None, minimum: int | None = None):
        value = self.text(name, required=default is None)
        if value is None:
            return default
        try:
            parsed = int(value)
        except ValueError:
            self.error(name, f"'{value}' is not a whole number")
            return default
        if minimum is not None and parsed < minimum:
            self.error(name, f"must be at least {minimum}, got {parsed}")
            return default
        return parsed

    def choice[E: StrEnum](self, name: str, enum: type[E], default: E) -> E:
        value = self.text(name)
        if value is None:
            return default
        normalized = value.lower().replace(" ", "_").replace("-", "_")
        for member in enum:
            if normalized == member.value.lower():
                return member
        allowed = ", ".join(member.value for member in enum)
        self.error(name, f"'{value}' is not one of: {allowed}")
        return default

    def boolean(self, name: str) -> bool:
        value = (self.values.get(name) or "").strip().lower()
        if value in _TRUE_VALUES:
            return True
        if value not in _FALSE_VALUES:
            self.error(name, f"'{value}' is not true or false")
        return False

    def id_list(self, name: str) -> tuple[str, ...]:
        value = self.text(name) or ""
        return tuple(part.strip() for part in value.split(";") if part.strip())


def parse_rows[T](
    content: bytes,
    file: str,
    required_columns: Iterable[str],
    build: Callable[[Row], T],
) -> ParseResult[T]:
    """Validate the header, build a record per row, and report every error found."""
    result: ParseResult[T] = ParseResult()
    required = list(required_columns)
    try:
        reader = csv.DictReader(io.StringIO(decode_text(content), newline=""), restkey="__extra__")
        columns = [name.strip() for name in reader.fieldnames or []]
        if not columns:
            result.errors.append(RowError(file, 0, None, "file is empty"))
            return result
        reader.fieldnames = columns

        missing = [name for name in required if name not in columns]
        if missing:
            message = f"missing required columns: {', '.join(missing)}"
            result.errors.append(RowError(file, 1, None, message))
            return result

        for values in reader:
            if not any(
                (value or "").strip() for key, value in values.items() if isinstance(value, str)
            ):
                continue
            row = Row(file, reader.line_num, values)
            if "__extra__" in values:
                row.error(None, "has more cells than the header has columns")
            record = build(row)
            if row.errors:
                result.errors.extend(row.errors)
            else:
                result.records.append(record)
    except csv.Error as exc:
        result.errors.append(RowError(file, 0, None, f"could not read CSV: {exc}"))
    return result
