from enum import StrEnum
from typing import Literal

import pytest
from pydantic import BaseModel, Field, ValidationError

from gtm_studio.adapters.llm.mock import MockLLM, default_responder
from gtm_studio.domain.llm import (
    FACT_ID_PATTERN,
    GenerationRequest,
    LLMError,
    LLMProviderError,
    LLMRefusalError,
    PromptBlock,
    prompt_hash,
)


class Tone(StrEnum):
    PLAIN = "plain"
    BOLD = "bold"


class Claim(BaseModel):
    text: str
    fact_ids: list[str]


class Section(BaseModel):
    heading: str = Field(min_length=12)
    claims: list[Claim]


class Draft(BaseModel):
    title: str
    tone: Tone
    kind: Literal["brief", "guide"]
    score: int = Field(ge=3, le=9)
    ratio: float
    approved: bool
    sections: list[Section]
    notes: str | None = None
    tags: list[str] = Field(default_factory=list)


class Verdict(BaseModel):
    passed: bool
    reason: str


def _request(
    output_model: type[BaseModel], *, system: str = "", user: str = "Write it.", cache: bool = True
) -> GenerationRequest:
    return GenerationRequest(
        purpose="test",
        route="writer",
        effort="medium",
        system_blocks=[PromptBlock(text=system, cache=cache)],
        user=user,
        output_model=output_model,
        max_tokens=1000,
    )


# ------------------------------------------------------------------ the default responder


def test_the_default_responder_builds_a_valid_nested_instance() -> None:
    result = MockLLM().generate(_request(Draft))

    draft = result.parsed
    assert isinstance(draft, Draft)
    assert draft.tone is Tone.PLAIN and draft.kind == "brief"
    assert draft.score == 3  # the lower bound, because 0 is out of range
    assert draft.approved is False
    assert draft.notes is None and draft.tags == []  # optional fields stay at their defaults
    [section] = draft.sections  # a list gets one item
    assert len(section.heading) >= 12  # padded up to min_length
    [claim] = section.claims
    assert claim.text == "Mock text"


def test_the_default_responder_cites_the_fact_ids_in_the_prompt() -> None:
    request = _request(
        Draft,
        system=(
            "<context>\n[F:aha.target_ga_date] Target GA: May\n[F:note.2] A note\n"
            "[F:doc.1.pricing] x\n</context>"
        ),
        user="Also see F:note.2, and F:aha.target_ga_date.",
    )

    draft = MockLLM().generate(request).parsed

    assert isinstance(draft, Draft)
    # The first two distinct IDs, in the order they appear, each cited once.
    assert draft.sections[0].claims[0].fact_ids == ["F:aha.target_ga_date", "F:note.2"]


def test_a_prompt_without_facts_gives_an_empty_citation_list() -> None:
    draft = (
        MockLLM()
        .generate(_request(Draft, system="no facts here", user="F:<keypath> is only a format"))
        .parsed
    )

    assert isinstance(draft, Draft)
    assert draft.sections[0].claims[0].fact_ids == []


def test_different_schemas_give_different_results() -> None:
    mock = MockLLM()

    draft = mock.generate(_request(Draft)).parsed
    verdict = mock.generate(_request(Verdict)).parsed

    assert isinstance(draft, Draft) and isinstance(verdict, Verdict)
    assert verdict.reason == "Mock reason" and verdict.passed is False
    assert type(draft) is not type(verdict)


def test_the_default_responder_is_deterministic() -> None:
    request = _request(Draft, system="[F:note.1] x")

    assert default_responder(request) == default_responder(request)


def test_usage_is_an_estimate_from_the_text() -> None:
    result = MockLLM().generate(_request(Verdict, system="a" * 400, user="b" * 100))

    assert result.usage.input_tokens == (400 + 1 + 100 + 3) // 4
    assert result.usage.output_tokens > 0
    assert result.model == "mock" and result.stop_reason == "end_turn"


@pytest.mark.parametrize(
    ("text", "ids"),
    [
        ("[F:note.3] a", ["F:note.3"]),
        ("see F:aha.target_ga_date.", ["F:aha.target_ga_date"]),  # the full stop ends the sentence
        ("F:doc.2.pricing-overview, F:kb.a.b", ["F:doc.2.pricing-overview", "F:kb.a.b"]),
        ("REF:note.1 and F:<keypath> and F:", []),
        ("x:F:note.1", []),
    ],
)
def test_the_fact_id_pattern(text: str, ids: list[str]) -> None:
    assert FACT_ID_PATTERN.findall(text) == ids


# ------------------------------------------------------------------ responders, canned answers, errors


def test_a_custom_responder_decides_the_answer() -> None:
    mock = MockLLM(lambda request: Verdict(passed=True, reason=request.user))

    verdict = mock.generate(_request(Verdict, user="because")).parsed

    assert verdict == Verdict(passed=True, reason="because")


def test_canned_answers_are_used_in_order_and_errors_are_raised() -> None:
    first, third = Verdict(passed=True, reason="one"), Verdict(passed=False, reason="three")
    mock = MockLLM([first, LLMProviderError("throttled"), third])

    assert mock.generate(_request(Verdict)).parsed == first
    with pytest.raises(LLMProviderError, match="throttled"):
        mock.generate(_request(Verdict))
    assert mock.generate(_request(Verdict)).parsed == third
    with pytest.raises(RuntimeError, match="no canned answer left"):
        mock.generate(_request(Verdict))


def test_a_configured_refusal_is_raised_on_every_call() -> None:
    mock = MockLLM.raising(LLMRefusalError("declined", model="mock", request_id="r-1"))

    for _ in range(2):
        with pytest.raises(LLMRefusalError) as raised:
            mock.generate(_request(Verdict))
        assert raised.value.model == "mock" and raised.value.request_id == "r-1"
        assert isinstance(raised.value, LLMError)


def test_every_request_is_recorded_even_a_refused_one() -> None:
    mock = MockLLM.raising(LLMRefusalError("declined"))
    request = _request(Verdict, system="s", user="u")

    with pytest.raises(LLMRefusalError):
        mock.generate(request)

    assert mock.calls == [request]


def test_an_answer_of_the_wrong_model_is_a_test_bug() -> None:
    mock = MockLLM([Verdict(passed=True, reason="x")])

    with pytest.raises(TypeError, match="wants Draft"):
        mock.generate(_request(Draft))


# ------------------------------------------------------------------ the prompt hash


def test_the_prompt_hash_follows_the_text_and_the_cache_flag_only() -> None:
    base = _request(Verdict, system="policy", user="go")

    assert prompt_hash(base) == prompt_hash(_request(Verdict, system="policy", user="go"))
    assert prompt_hash(base) != prompt_hash(_request(Verdict, system="policy", user="stop"))
    assert prompt_hash(base) != prompt_hash(_request(Verdict, system="policy!", user="go"))
    assert prompt_hash(base) != prompt_hash(_request(Verdict, system="policy", user="go", cache=False))
    assert prompt_hash(base) == prompt_hash(base.model_copy(update={"route": "judge", "max_tokens": 5}))
    assert len(prompt_hash(base)) == 64


def test_a_purpose_or_route_longer_than_its_log_column_is_refused() -> None:
    base = _request(Verdict)

    with pytest.raises(ValidationError, match="purpose"):
        GenerationRequest(**{**base.model_dump(), "purpose": "p" * 101, "output_model": Verdict})
    with pytest.raises(ValidationError, match="route"):
        GenerationRequest(**{**base.model_dump(), "route": "r" * 51, "output_model": Verdict})
