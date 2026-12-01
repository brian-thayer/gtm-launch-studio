import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from gtm_studio.adapters.llm import build_llm_client
from gtm_studio.adapters.llm.mock import MockLLM
from gtm_studio.api.deps import LlmServiceDep
from gtm_studio.db.models.llm import LlmCall
from gtm_studio.domain.llm import GenerationRequest, LLMProviderError, PromptBlock
from gtm_studio.services.llm import LlmService
from gtm_studio.settings import Settings


class Answer(BaseModel):
    text: str


def test_the_mock_provider_builds_a_mock_client(settings: Settings) -> None:
    assert isinstance(build_llm_client(settings), MockLLM)


def test_bedrock_is_not_built_unless_it_is_allowed(settings: Settings) -> None:
    with pytest.raises(LLMProviderError, match="GTM_ALLOW_BEDROCK"):
        build_llm_client(settings.model_copy(update={"llm_provider": "bedrock", "allow_bedrock": False}))


def test_the_dependency_builds_the_client_once_per_app(app: FastAPI, migrated_engine: Engine) -> None:
    seen: list[LlmService] = []

    @app.get("/api/_probe/llm")
    def probe(service: LlmServiceDep) -> dict[str, bool]:
        seen.append(service)
        return {"ok": True}

    with TestClient(app) as http:
        assert getattr(app.state, "llm_client", None) is None  # not built before it is needed
        assert http.get("/api/_probe/llm").status_code == 200
        client = app.state.llm_client
        assert isinstance(client, MockLLM)
        assert http.get("/api/_probe/llm").status_code == 200
        assert app.state.llm_client is client
    assert len(seen) == 2 and seen[0] is not seen[1]  # a service per request, over the one client


def test_a_client_set_on_the_app_answers_and_the_call_is_logged(
    app: FastAPI, migrated_engine: Engine
) -> None:
    canned = MockLLM([Answer(text="from the canned client")])

    @app.get("/api/_probe/llm-call")
    def probe(service: LlmServiceDep) -> dict[str, str]:
        request = GenerationRequest(
            purpose="smoke",
            route="writer",
            effort="low",
            system_blocks=[PromptBlock(text="s")],
            user="u",
            output_model=Answer,
            max_tokens=10,
        )
        result = service.generate(None, request)
        assert isinstance(result.parsed, Answer)
        return {"text": result.parsed.text}

    with TestClient(app) as http:
        app.state.llm_client = canned
        response = http.get("/api/_probe/llm-call")

    assert response.json() == {"text": "from the canned client"}
    assert len(canned.calls) == 1
    with Session(migrated_engine) as session:
        assert session.scalar(select(func.count()).select_from(LlmCall)) == 1
