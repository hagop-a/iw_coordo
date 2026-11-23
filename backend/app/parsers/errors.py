from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class RowError:
    """A problem in an uploaded file. `row` is 1-based and counts the header; 0 means the file.

    `page` is set instead of `row` for problems on one page of a PDF.
    """

    file: str
    row: int
    field: str | None
    message: str
    page: int | None = None

    def to_dict(self) -> dict:
        return asdict(self)

    def __str__(self) -> str:
        location = f"page {self.page}" if self.page else f"row {self.row}" if self.row else "file"
        column = f", {self.field}" if self.field else ""
        return f"{self.file} ({location}{column}): {self.message}"


@dataclass
class ParseResult[T]:
    records: list[T] = field(default_factory=list)
    errors: list[RowError] = field(default_factory=list)
    warnings: list[RowError] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors
