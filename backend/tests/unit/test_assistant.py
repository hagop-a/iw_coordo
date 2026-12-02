import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main
from app.ai.assistant import UnknownIssue, ask
from app.ai.guards import check_answer
from app.ai.llm_service import (
    LLMOutputError,
    LLMService,
    ProviderRefused,
    ProviderUnavailable,
)
from app.ai.project_context import ProjectData, build_context, load_project_data
from app.api import assistant as assistant_api

SAMPLE = Path(__file__).resolve().parents[3] / "frontend" / "src" / "data" / "sample.json"


@pytest.fixture(scope="module")
def project() -> ProjectData:
    return ProjectData(json.loads(SAMPLE.read_text()), SAMPLE)


def issue(project: ProjectData, rule_id: str, text: str) -> dict:
    return next(c for c in project.conflicts if c["rule_id"] == rule_id and text in c["title"])


@pytest.fixture(scope="module")
def steel_approval(project) -> dict:
    """SEQ-02: steel erection L4-L6 starts 12 days before its shop drawings are approved."""
    return issue(project, "SEQ-02", "Structural steel erection L4-L6")


class FakeProvider:
    """Returns queued answers in order, or raises a queued exception."""

    def __init__(self, *answers, name="anthropic", model="claude-test"):
        self.name, self.model = name, model
        self.answers = list(answers)
        self.prompts: list[str] = []

    def complete_json(self, system, prompt, schema):
        self.prompts.append(prompt)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, str) else json.dumps(answer)


def answer(text, issues=(), records=()):
    return {"answer": text, "cited_issue_ids": list(issues), "cited_record_ids": list(records)}


# Context ----------------------------------------------------------------------------------------


def test_context_holds_every_issue_and_the_records_it_cites(project, steel_approval):
    context = build_context(project, steel_approval["id"])
    data = json.loads(context.text)
    assert data["focus_issue_id"] == steel_approval["id"]
    assert (
        {i["id"] for i in data["issues"]}
        == context.issue_ids
        == {c["id"] for c in project.conflicts}
    )
    assert context.records["A1080"].label == "Structural steel erection L4-L6"
    assert context.records["S-03"].kind == "submittal"
    assert context.records["P-02"].kind == "procurement_item"
    shop_member = next(r for r in context.records.values() if r.kind == "shop_member")
    assert "page" in shop_member.source_ref


def test_project_json_is_preferred_and_sample_is_the_fallback(tmp_path):
    (tmp_path / "sample.json").write_text(json.dumps({"project": {"name": "Sample"}}))
    assert load_project_data(tmp_path).name == "Sample"
    (tmp_path / "project.json").write_text(json.dumps({"project": {"name": "Real"}}))
    assert load_project_data(tmp_path).name == "Real"


# Guards -----------------------------------------------------------------------------------------


def test_values_repeated_from_the_data_pass(project, steel_approval):
    context = build_context(project)
    text = (
        "A1080 started 12 days before S-03 was approved on 2026-12-14 "
        "(December 14, 2026). The latest feasible date was 2026-12-02."
    )
    assert check_answer(text, [steel_approval["id"]], ["A1080", "S-03"], context) == []


@pytest.mark.parametrize(
    ("text", "complaint"),
    [
        ("Approval is expected on 2031-05-05.", "2031-05-05"),
        ("That pushes erection to March 3, 2031.", "2031-03-03"),
        ("Altogether the steel is 9999 days late.", "9999 days"),
        ("A delay of 9998 calendar days.", "9998 days"),
    ],
)
def test_dates_and_day_counts_the_engine_never_computed_are_rejected(project, text, complaint):
    problems = check_answer(text, [], [], build_context(project))
    assert len(problems) == 1 and complaint in problems[0]


def test_citations_must_exist_in_the_data(project):
    problems = check_answer("See the issue.", ["deadbeef0000"], ["A9999"], build_context(project))
    assert any("deadbeef0000" in p for p in problems)
    assert any("A9999" in p for p in problems)


# Assistant --------------------------------------------------------------------------------------


def test_answer_cites_issues_and_records_and_names_its_model(project, steel_approval):
    provider = FakeProvider(
        answer("Steel erection started before approval.", [steel_approval["id"]], ["A1080"])
    )
    reply = ask(LLMService([provider]), project, "Why is steel flagged?", steel_approval["id"])
    assert reply.issues[0]["id"] == steel_approval["id"]
    assert reply.records[0].label == "Structural steel erection L4-L6"
    assert reply.model_label == "anthropic:claude-test"
    assert not reply.used_fallback
    assert "<project_data>" in provider.prompts[0]
    assert "Why is steel flagged?" in provider.prompts[0]


def test_an_invented_date_gets_one_corrective_retry(project, steel_approval):
    provider = FakeProvider(
        answer("Approval will land on 2031-05-05."),
        answer("S-03 was approved on 2026-12-14.", [steel_approval["id"]], ["S-03"]),
    )
    reply = ask(LLMService([provider]), project, "When was steel approved?")
    assert reply.answer == "S-03 was approved on 2026-12-14."
    assert "2031-05-05" in provider.prompts[1]


def test_an_answer_that_keeps_inventing_numbers_is_not_returned(project):
    provider = FakeProvider(answer("9999 days late."), answer("Still 9999 days late."))
    with pytest.raises(LLMOutputError):
        ask(LLMService([provider]), project, "How late is the project overall?")


def test_falls_back_to_the_local_model_and_says_so(project):
    claude = FakeProvider(ProviderUnavailable("no key"))
    local = FakeProvider(answer("There are open issues."), name="ollama", model="qwen-test")
    reply = ask(LLMService([claude, local]), project, "Anything wrong?")
    assert reply.model_label == "ollama:qwen-test"
    assert reply.used_fallback


def test_history_is_sent_and_trimmed(project):
    provider = FakeProvider(answer("Yes."))
    history = [("user", f"question {n}") for n in range(20)]
    ask(LLMService([provider]), project, "And now?", history=history)
    assert "question 19" in provider.prompts[0]
    assert "question 0\n" not in provider.prompts[0]


def test_unknown_focus_issue_is_rejected(project):
    with pytest.raises(UnknownIssue):
        ask(LLMService([FakeProvider()]), project, "Explain", focus_issue_id="nope")


# API --------------------------------------------------------------------------------------------


@pytest.fixture
def client(project):
    def use(*answers):
        main.app.dependency_overrides[assistant_api.get_llm_service] = lambda: LLMService(
            [FakeProvider(*answers)]
        )
        main.app.dependency_overrides[assistant_api.get_project] = lambda: project
        return TestClient(main.app)

    yield use
    main.app.dependency_overrides.clear()


def test_chat_endpoint_returns_answer_citations_and_model(client, steel_approval):
    response = client(answer("Steel started early.", [steel_approval["id"]], ["A1080"])).post(
        "/ai/chat",
        json={
            "question": "Explain",
            "issue_id": steel_approval["id"],
            "history": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "Hi."}],
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["model"] == "anthropic:claude-test"
    assert body["issues"][0]["rule_id"] == "SEQ-02"
    assert body["records"][0] == {
        "id": "A1080",
        "kind": "activity",
        "label": "Structural steel erection L4-L6",
        "source_ref": "activities.csv:row 10",
    }


@pytest.mark.parametrize(
    ("answers", "payload", "status_code"),
    [
        ((), {"question": "Explain", "issue_id": "nope"}, 404),
        ((ProviderUnavailable("down"),), {"question": "Hi"}, 503),
        ((ProviderRefused("declined"),), {"question": "Hi"}, 422),
        ((answer("2031-05-05"), answer("2031-05-05")), {"question": "Hi"}, 502),
        ((), {"question": ""}, 422),
    ],
)
def test_chat_endpoint_errors(client, answers, payload, status_code):
    assert client(*answers).post("/ai/chat", json=payload).status_code == status_code
