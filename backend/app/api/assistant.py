"""HTTP routes for the project assistant."""

import logging
from dataclasses import asdict
from functools import cache

from fastapi import APIRouter, Depends, HTTPException, status

from app.ai.assistant import UnknownIssue, ask
from app.ai.llm_service import (
    LLMError,
    LLMOutputError,
    LLMRefusedError,
    LLMService,
    LLMUnavailableError,
    build_llm_service,
)
from app.ai.project_context import ProjectData, ProjectDataMissing, load_project_data
from app.core.config import get_settings
from app.schemas.assistant import AssistantStatus, ChatRequest, ChatResponse

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/ai", tags=["assistant"])


@cache
def get_llm_service() -> LLMService:
    return build_llm_service()


def get_project() -> ProjectData:
    try:
        return load_project_data()
    except ProjectDataMissing as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc


@router.get("/status", response_model=AssistantStatus)
def assistant_status(service: LLMService = Depends(get_llm_service)) -> AssistantStatus:
    try:
        project = load_project_data()
    except ProjectDataMissing:
        project = None
    return AssistantStatus(
        project=project.name if project else None,
        issue_count=len(project.conflicts) if project else 0,
        data_date=project.raw["project"].get("data_date") if project else None,
        providers=[f"{provider.name}:{provider.model}" for provider in service.providers],
        claude_key_set=bool(get_settings().anthropic_api_key),
    )


@router.post("/chat", response_model=ChatResponse)
def chat(
    request: ChatRequest,
    project: ProjectData = Depends(get_project),
    service: LLMService = Depends(get_llm_service),
) -> ChatResponse:
    try:
        reply = ask(
            service,
            project,
            request.question,
            focus_issue_id=request.issue_id,
            history=[(turn.role, turn.content) for turn in request.history],
        )
    except UnknownIssue as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"no issue with id {exc}") from exc
    except LLMUnavailableError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "No language model is available. Set ANTHROPIC_API_KEY in .env, or start Ollama "
            f"with the configured model. Details: {exc}",
        ) from exc
    except LLMRefusedError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"The model declined to answer: {exc}"
        ) from exc
    except LLMOutputError as exc:
        logger.warning("assistant answer failed its checks: %s", exc)
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            "The model's answer failed Coordo's checks twice (for example, it stated a date "
            "the engine never computed), so it was not shown. Try rephrasing the question.",
        ) from exc
    except LLMError as exc:
        logger.error("assistant request failed: %s", exc)
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, str(exc)) from exc

    logger.info("assistant answer from %s", reply.model_label)
    return ChatResponse(
        answer=reply.answer,
        issues=reply.issues,
        records=[asdict(record) for record in reply.records],
        model=reply.model_label,
        used_fallback=reply.used_fallback,
    )
