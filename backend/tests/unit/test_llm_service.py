import json
from types import SimpleNamespace

import anthropic
import httpx
import pytest
from pydantic import BaseModel

from app.ai.llm_service import (
    REFUSAL_FALLBACK_BETA,
    AnthropicProvider,
    LLMError,
    LLMOutputError,
    LLMRefusedError,
    LLMService,
    LLMUnavailableError,
    OllamaProvider,
    ProviderUnavailable,
    build_llm_service,
    strict_json_schema,
)
from app.core.config import Settings


class Answer(BaseModel):
    explanation: str
    cited_sources: list[str]


GOOD = json.dumps({"explanation": "Late approval.", "cited_sources": ["S-05"]})
REQUEST = httpx.Request("POST", "https://api.anthropic.com/v1/messages")


def settings(**overrides) -> Settings:
    defaults = {"anthropic_api_key": "test-key", "llm_fallback_providers": "ollama"}
    return Settings(**(defaults | overrides))


def status_error(code: int) -> anthropic.APIStatusError:
    return anthropic.APIStatusError(
        f"status {code}", response=httpx.Response(code, request=REQUEST), body=None
    )


class FakeAnthropic:
    """Stands in for anthropic.Anthropic. Each queued item is a response text or an exception."""

    def __init__(self, *outcomes, stop_reason="end_turn"):
        self.outcomes = list(outcomes)
        self.requests: list[dict] = []
        self.stop_reason = stop_reason
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **request):
        self.requests.append(request)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return SimpleNamespace(
            stop_reason=self.stop_reason,
            stop_details=SimpleNamespace(category="cyber"),
            model="claude-opus-5-5",
            content=[SimpleNamespace(type="text", text=outcome)],
        )


def ollama(*outcomes, model_settings=None):
    """An OllamaProvider whose HTTP calls are answered from a queue."""
    queue = list(outcomes)
    bodies: list[dict] = []

    def handle(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        outcome = queue.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        if isinstance(outcome, int):
            return httpx.Response(outcome, text="error")
        return httpx.Response(200, json={"message": {"role": "assistant", "content": outcome}})

    client = httpx.Client(transport=httpx.MockTransport(handle))
    provider = OllamaProvider(model_settings or settings(), client=client)
    provider.bodies = bodies
    return provider


def chain(claude, local) -> LLMService:
    return LLMService([AnthropicProvider(settings(), client=claude), local])


def generate(service, **kwargs):
    return service.generate(system="s", prompt="p", output_type=Answer, **kwargs)


def test_claude_answers_when_available():
    claude = FakeAnthropic(GOOD)
    local = ollama()
    result = generate(chain(claude, local))
    assert result.provider == "anthropic"
    assert result.model_label == "anthropic:claude-opus-5-5"
    assert not result.used_fallback
    assert local.bodies == []


def test_claude_request_uses_structured_output_effort_and_refusal_fallback():
    claude = FakeAnthropic(GOOD)
    generate(chain(claude, ollama()))
    request = claude.requests[0]
    assert request["output_config"]["format"]["type"] == "json_schema"
    assert request["output_config"]["effort"] == "medium"
    assert request["fallbacks"] == "default"
    assert request["betas"] == [REFUSAL_FALLBACK_BETA]


@pytest.mark.parametrize(
    "failure",
    [
        anthropic.APIConnectionError(request=REQUEST),
        anthropic.APITimeoutError(request=REQUEST),
        status_error(401),
        status_error(404),
        status_error(429),
        status_error(500),
        status_error(529),
    ],
    ids=["connection", "timeout", "bad-key", "unknown-model", "rate-limit", "server", "overloaded"],
)
def test_unavailable_claude_falls_back_to_ollama(failure):
    local = ollama(GOOD)
    result = generate(chain(FakeAnthropic(failure), local))
    assert result.provider == "ollama"
    assert result.model_label == "ollama:qwen3.5:4b"
    assert result.used_fallback
    assert [a.outcome for a in result.attempts] == ["unavailable", "ok"]


def test_missing_api_key_goes_straight_to_ollama():
    local = ollama(GOOD)
    service = LLMService([AnthropicProvider(settings(anthropic_api_key="")), local])
    result = generate(service)
    assert result.provider == "ollama"
    assert "ANTHROPIC_API_KEY" in result.attempts[0].detail


def test_malformed_request_does_not_fall_back():
    local = ollama(GOOD)
    with pytest.raises(LLMError) as raised:
        generate(chain(FakeAnthropic(status_error(400)), local))
    assert not isinstance(raised.value, LLMUnavailableError)
    assert local.bodies == []


def test_safety_refusal_is_not_sent_to_the_local_model():
    local = ollama(GOOD)
    with pytest.raises(LLMRefusedError, match="cyber"):
        generate(chain(FakeAnthropic(GOOD, stop_reason="refusal"), local))
    assert local.bodies == []


def test_invalid_answer_gets_one_corrective_retry_with_the_same_provider():
    claude = FakeAnthropic('{"explanation": "missing citations"}', GOOD)
    result = generate(chain(claude, ollama()))
    assert result.provider == "anthropic"
    assert [a.outcome for a in result.attempts] == ["invalid", "ok"]
    assert "cited_sources" in claude.requests[1]["messages"][0]["content"]


def test_answer_invalid_twice_fails_without_falling_back():
    local = ollama(GOOD)
    with pytest.raises(LLMOutputError):
        generate(chain(FakeAnthropic("not json", "still not json"), local))
    assert local.bodies == []


def test_domain_check_problems_trigger_the_retry():
    def only_known_sources(answer: Answer) -> list[str]:
        unknown = set(answer.cited_sources) - {"P-02"}
        return [f"cited unknown source {s}" for s in sorted(unknown)]

    fixed = json.dumps({"explanation": "Late approval.", "cited_sources": ["P-02"]})
    claude = FakeAnthropic(GOOD, fixed)
    result = generate(chain(claude, ollama()), check=only_known_sources)
    assert result.output.cited_sources == ["P-02"]
    assert "cited unknown source S-05" in claude.requests[1]["messages"][0]["content"]


def test_local_answers_get_the_same_validation_and_retry():
    local = ollama('{"explanation": 5}', GOOD)
    result = generate(chain(FakeAnthropic(status_error(529)), local))
    assert [a.outcome for a in result.attempts] == ["unavailable", "invalid", "ok"]


def test_code_fenced_json_from_a_small_model_is_accepted():
    local = ollama(f"```json\n{GOOD}\n```")
    assert generate(chain(FakeAnthropic(status_error(529)), local)).provider == "ollama"


def test_truncated_claude_output_is_retried():
    claude = FakeAnthropic("", GOOD, stop_reason="max_tokens")
    claude.stop_reason = "max_tokens"
    with pytest.raises(LLMOutputError, match="cut off"):
        generate(chain(claude, ollama()))


def test_all_providers_down_reports_each_reason():
    local = ollama(httpx.ConnectError("refused"))
    with pytest.raises(LLMUnavailableError) as raised:
        generate(chain(FakeAnthropic(status_error(529)), local))
    message = str(raised.value)
    assert "anthropic: Claude API returned 529" in message
    assert "ollama: cannot reach Ollama" in message


def test_missing_ollama_model_explains_how_to_pull_it():
    with pytest.raises(ProviderUnavailable, match="ollama pull qwen3.5:4b"):
        ollama(404).complete_json("s", "p", {})


def test_ollama_request_sends_schema_and_disables_thinking():
    local = ollama(GOOD)
    generate(LLMService([local]))
    body = local.bodies[0]
    assert body["model"] == "qwen3.5:4b"
    assert body["format"]["required"] == ["explanation", "cited_sources"]
    assert body["think"] is False
    assert body["stream"] is False
    assert body["options"]["num_ctx"] == 32768


def test_thinking_flag_can_be_left_to_the_model():
    local = ollama(GOOD, model_settings=settings(ollama_disable_thinking=False))
    generate(LLMService([local]))
    assert "think" not in local.bodies[0]


def test_strict_schema_requires_every_field_and_forbids_extras():
    class Inner(BaseModel):
        name: str
        note: str = "optional"

    class Outer(BaseModel):
        items: list[Inner]

    schema = strict_json_schema(Outer)
    inner = schema["$defs"]["Inner"]
    assert inner["required"] == ["name", "note"]
    assert inner["additionalProperties"] is False
    assert "default" not in inner["properties"]["note"]


def test_chain_is_built_from_settings_without_duplicates():
    service = build_llm_service(settings(llm_fallback_providers="ollama, anthropic,"))
    assert [p.name for p in service.providers] == ["anthropic", "ollama"]


def test_fallback_can_be_disabled():
    service = build_llm_service(settings(llm_fallback_providers=""))
    assert [p.name for p in service.providers] == ["anthropic"]


def test_unknown_provider_is_rejected():
    with pytest.raises(ValueError, match="unknown LLM provider"):
        build_llm_service(settings(llm_fallback_providers="gpt"))
