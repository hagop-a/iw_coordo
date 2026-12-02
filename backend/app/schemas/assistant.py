from typing import Literal

from pydantic import BaseModel, Field


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=8000)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    # The issue the user is looking at, if any.
    issue_id: str | None = None
    history: list[ChatTurn] = Field(default_factory=list, max_length=40)


class CitedIssue(BaseModel):
    id: str
    rule_id: str
    type: str
    severity: str
    title: str


class CitedRecord(BaseModel):
    id: str
    kind: str
    label: str
    source_ref: str


class ChatResponse(BaseModel):
    answer: str
    issues: list[CitedIssue]
    records: list[CitedRecord]
    # Which model wrote the answer, such as "anthropic:claude-opus-5-5".
    model: str
    used_fallback: bool


class AssistantStatus(BaseModel):
    project: str | None
    issue_count: int
    data_date: str | None
    providers: list[str]
    claude_key_set: bool
