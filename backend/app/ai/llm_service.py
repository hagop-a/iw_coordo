"""The only module that calls a language model. Swapping or adding a provider happens here.

Providers are tried in order: Claude first, then any local fallback such as Ollama. The next
provider is used only when the current one is unavailable: unreachable, overloaded, rate
limited, failing on its side, or not configured. Two cases deliberately do not fall back:

- A malformed request (HTTP 400 and similar) is a bug in our code, and retrying it elsewhere
  would hide that bug.
- A safety refusal is not re-sent to a local model without safeguards. Claude's own server-side
  refusal fallback still applies first.

Every answer is validated against a Pydantic model plus an optional domain check. An invalid
answer gets one corrective retry with the same provider. Each result records the provider and
model that produced it, so a local model's output is never mistaken for Claude's.
"""

import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

import anthropic
import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

# Refusal fallback "default" lets Anthropic pick the substitute model by refusal category.
REFUSAL_FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_OUTPUT_TOKENS = 16_000
# Status codes meaning "this provider can't serve us right now", rather than "our request is wrong".
UNAVAILABLE_STATUS_CODES = {401, 402, 403, 404, 408, 409, 429}


class ProviderUnavailable(Exception):
    """The provider cannot be used right now. The next provider should be tried."""


class ProviderRequestError(Exception):
    """The provider rejected the request itself. Retrying elsewhere would hide a bug."""


class ProviderRefused(Exception):
    """The provider declined on safety grounds. Not re-sent to another provider."""


class LLMError(Exception):
    def __init__(self, message: str, attempts: list["Attempt"]):
        super().__init__(message)
        self.attempts = attempts


class LLMUnavailableError(LLMError):
    """No configured provider could be reached."""


class LLMOutputError(LLMError):
    """The provider answered, but the answer stayed invalid after one corrective retry."""


class LLMRefusedError(LLMError):
    """The provider declined the request."""


@dataclass(frozen=True)
class Attempt:
    provider: str
    model: str
    outcome: str  # "ok", "invalid", "unavailable", "request_error", or "refused"
    detail: str = ""


@dataclass
class LLMResult[T: BaseModel]:
    output: T
    provider: str
    model: str
    attempts: list[Attempt] = field(default_factory=list)

    @property
    def used_fallback(self) -> bool:
        return any(attempt.outcome == "unavailable" for attempt in self.attempts)

    @property
    def model_label(self) -> str:
        """Stored with each AI result, such as "anthropic:claude-opus-5-5"."""
        return f"{self.provider}:{self.model}"


class Provider(Protocol):
    name: str
    model: str

    def complete_json(self, system: str, prompt: str, schema: dict[str, Any]) -> str:
        """Return JSON text matching the schema, or raise one of the Provider* errors."""
        ...


def strict_json_schema(output_type: type[BaseModel]) -> dict[str, Any]:
    """A JSON schema both providers accept: every field required, no extra fields."""

    def tighten(node: Any) -> Any:
        if isinstance(node, dict):
            node = {key: tighten(value) for key, value in node.items() if key != "default"}
            if node.get("type") == "object" and "properties" in node:
                node["additionalProperties"] = False
                node["required"] = list(node["properties"])
            return node
        if isinstance(node, list):
            return [tighten(item) for item in node]
        return node

    return tighten(output_type.model_json_schema())


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, settings: Settings, client: Any | None = None):
        self.model = settings.anthropic_model
        self.effort = settings.anthropic_effort
        self.refusal_fallback = settings.anthropic_refusal_fallback
        self.api_key = settings.anthropic_api_key
        self._client = client
        self._settings = settings

    @property
    def client(self) -> Any:
        if self._client is None:
            if not self.api_key:
                raise ProviderUnavailable("ANTHROPIC_API_KEY is not set")
            self._client = anthropic.Anthropic(
                api_key=self.api_key,
                timeout=self._settings.anthropic_timeout_seconds,
                max_retries=self._settings.anthropic_max_retries,
            )
        return self._client

    def complete_json(self, system: str, prompt: str, schema: dict[str, Any]) -> str:
        request: dict[str, Any] = {
            "model": self.model,
            "max_tokens": MAX_OUTPUT_TOKENS,
            "system": system,
            "messages": [{"role": "user", "content": prompt}],
            "output_config": {
                "format": {"type": "json_schema", "schema": schema},
                "effort": self.effort,
            },
        }
        if self.refusal_fallback:
            request["betas"] = [REFUSAL_FALLBACK_BETA]
            request["fallbacks"] = self.refusal_fallback

        try:
            response = self.client.beta.messages.create(**request)
        except anthropic.APIConnectionError as exc:  # includes timeouts
            raise ProviderUnavailable(f"cannot reach the Claude API: {exc}") from exc
        except anthropic.APIStatusError as exc:
            if exc.status_code in UNAVAILABLE_STATUS_CODES or exc.status_code >= 500:
                raise ProviderUnavailable(f"Claude API returned {exc.status_code}") from exc
            raise ProviderRequestError(f"Claude API rejected the request: {exc}") from exc

        if response.stop_reason == "refusal":
            details = getattr(response, "stop_details", None)
            category = getattr(details, "category", None) or "unspecified"
            raise ProviderRefused(f"declined (category: {category})")
        if response.stop_reason == "max_tokens":
            return ""  # truncated output fails validation and gets the corrective retry
        self.model = getattr(response, "model", None) or self.model
        return next((block.text for block in response.content if block.type == "text"), "")


class OllamaProvider:
    """A local model served by Ollama, used when Claude is unavailable.

    ASSUMPTION: Ollama runs natively on the host so it can use the Mac GPU. Containers reach it
    at host.docker.internal, which docker-compose.yml sets through OLLAMA_BASE_URL.
    """

    name = "ollama"

    def __init__(self, settings: Settings, client: httpx.Client | None = None):
        self.model = settings.ollama_model
        self.base_url = settings.ollama_base_url.rstrip("/")
        self.disable_thinking = settings.ollama_disable_thinking
        self.num_ctx = settings.ollama_num_ctx
        self._client = client or httpx.Client(timeout=settings.ollama_timeout_seconds)

    def complete_json(self, system: str, prompt: str, schema: dict[str, Any]) -> str:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "format": schema,
            "stream": False,
            "options": {"temperature": 0, "num_ctx": self.num_ctx},
        }
        if self.disable_thinking:
            # Reasoning models otherwise spend most of their time thinking before the JSON.
            body["think"] = False

        try:
            response = self._client.post(f"{self.base_url}/api/chat", json=body)
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(f"cannot reach Ollama at {self.base_url}: {exc}") from exc

        if response.status_code == 404:
            raise ProviderUnavailable(
                f"Ollama does not have model '{self.model}'. Run: ollama pull {self.model}"
            )
        if response.status_code >= 500 or response.status_code in UNAVAILABLE_STATUS_CODES:
            raise ProviderUnavailable(f"Ollama returned {response.status_code}: {response.text}")
        if response.status_code >= 400:
            raise ProviderRequestError(f"Ollama rejected the request: {response.text}")

        try:
            return response.json()["message"]["content"]
        except (ValueError, KeyError, TypeError) as exc:
            raise ProviderUnavailable(f"unexpected response from Ollama: {exc}") from exc


_CODE_FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL)


def _validate[T: BaseModel](
    text: str, output_type: type[T], check: Callable[[T], list[str]] | None
) -> tuple[T | None, list[str]]:
    # Small local models sometimes wrap JSON in a code fence despite the schema.
    match = _CODE_FENCE.match(text)
    if match:
        text = match.group(1)
    if not text.strip():
        return None, ["the response was empty or cut off"]
    try:
        parsed = output_type.model_validate_json(text)
    except ValidationError as exc:
        problems = [
            f"{'.'.join(str(part) for part in error['loc']) or 'response'}: {error['msg']}"
            for error in exc.errors()
        ]
        return None, problems
    problems = check(parsed) if check else []
    return (None, problems) if problems else (parsed, [])


def _correction_prompt(prompt: str, problems: list[str]) -> str:
    listed = "\n".join(f"- {problem}" for problem in problems)
    return (
        f"{prompt}\n\nYour previous answer was rejected for these reasons:\n{listed}\n"
        "Return a corrected answer that follows the schema and fixes every problem."
    )


class LLMService:
    def __init__(self, providers: list[Provider]):
        if not providers:
            raise ValueError("at least one provider is required")
        self.providers = providers

    def generate[T: BaseModel](
        self,
        *,
        system: str,
        prompt: str,
        output_type: type[T],
        check: Callable[[T], list[str]] | None = None,
    ) -> LLMResult[T]:
        """Return a validated answer from the first available provider.

        `check` returns a list of problems with an otherwise valid answer, such as a citation
        to a record that was not provided. Problems trigger the same single corrective retry.
        """
        schema = strict_json_schema(output_type)
        attempts: list[Attempt] = []

        for provider in self.providers:
            current_prompt = prompt
            try:
                for _ in range(2):  # the first answer, then one corrective retry
                    text = provider.complete_json(system, current_prompt, schema)
                    parsed, problems = _validate(text, output_type, check)
                    if parsed is not None:
                        attempts.append(Attempt(provider.name, provider.model, "ok"))
                        if len(attempts) > 1 or provider is not self.providers[0]:
                            logger.warning(
                                "LLM answer came from %s:%s", provider.name, provider.model
                            )
                        return LLMResult(parsed, provider.name, provider.model, attempts)
                    detail = "; ".join(problems)
                    attempts.append(Attempt(provider.name, provider.model, "invalid", detail))
                    current_prompt = _correction_prompt(prompt, problems)
            except ProviderUnavailable as exc:
                logger.warning("%s unavailable, trying the next provider: %s", provider.name, exc)
                attempts.append(Attempt(provider.name, provider.model, "unavailable", str(exc)))
                continue
            except ProviderRequestError as exc:
                attempts.append(Attempt(provider.name, provider.model, "request_error", str(exc)))
                raise LLMError(str(exc), attempts) from exc
            except ProviderRefused as exc:
                attempts.append(Attempt(provider.name, provider.model, "refused", str(exc)))
                raise LLMRefusedError(f"{provider.name} {exc}", attempts) from exc

            raise LLMOutputError(
                f"{provider.name} returned invalid output twice: {attempts[-1].detail}", attempts
            )

        reasons = "; ".join(f"{a.provider}: {a.detail}" for a in attempts)
        raise LLMUnavailableError(f"no language model is available ({reasons})", attempts)


PROVIDERS: dict[str, Callable[[Settings], Provider]] = {
    "anthropic": AnthropicProvider,
    "ollama": OllamaProvider,
}


def build_llm_service(settings: Settings | None = None) -> LLMService:
    """Build the chain from LLM_PROVIDER followed by LLM_FALLBACK_PROVIDERS."""
    settings = settings or get_settings()
    names = [settings.llm_provider, *settings.llm_fallback_providers.split(",")]
    chain: list[Provider] = []
    for raw_name in names:
        name = raw_name.strip().lower()
        if not name or any(provider.name == name for provider in chain):
            continue
        if name not in PROVIDERS:
            raise ValueError(f"unknown LLM provider '{name}'; choose from {', '.join(PROVIDERS)}")
        chain.append(PROVIDERS[name](settings))
    return LLMService(chain)


def describe(result: LLMResult) -> str:
    return json.dumps(
        {
            "answered_by": result.model_label,
            "used_fallback": result.used_fallback,
            "attempts": [attempt.__dict__ for attempt in result.attempts],
        },
        indent=2,
    )
