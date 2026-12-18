"""``MockLLM``: a deterministic stand-in for the model, for tests, CI and demos without AWS (invariant 8).

By default it builds the smallest valid instance of the request's ``output_model`` from that model's JSON
schema, so any schema a later step defines works without a line of mock code. A test that needs a specific
answer passes its own responder, or a list of canned answers and errors.
"""

from collections import deque
from collections.abc import Callable, Sequence
from functools import partial
from typing import Any

from pydantic import BaseModel

from gtm_studio.domain.llm import (
    FACT_ID_PATTERN,
    MOCK_MODEL,
    GenerationRequest,
    LLMError,
    LLMResult,
    Usage,
)

MAX_CITED_FACTS = 2
_MAX_DEPTH = 24  # a schema nested deeper than this is recursive, and no finite instance is "minimal"

Responder = Callable[[GenerationRequest], BaseModel]
Canned = BaseModel | LLMError

_STRING_FORMATS = {
    "date-time": "2026-01-01T00:00:00Z",
    "date": "2026-01-01",
    "uuid": "00000000-0000-4000-8000-000000000000",
    "uri": "https://example.test/mock",
    "email": "mock@example.test",
}


class MockLLM:
    """Records every request in ``calls`` (also the ones it then refuses) and answers each one with

    - ``responder(request)``, when given a callable;
    - the next item of a list, when given one: a model instance is returned, an ``LLMError`` is raised, and
      running out of items is a ``RuntimeError`` (an unexpected extra call is a bug in the test);
    - ``default_responder`` otherwise.

    Token counts are a deterministic estimate (four characters a token), so a test can rely on them.
    """

    provider = "mock"  # what a worker's heartbeat reports (``describe_client``)

    def __init__(self, responder: Responder | Sequence[Canned] | None = None) -> None:
        self.calls: list[GenerationRequest] = []
        if responder is None:
            self._responder: Responder = default_responder
        elif isinstance(responder, Sequence):
            self._responder = partial(_next_canned, deque(responder))
        else:
            self._responder = responder

    @classmethod
    def raising(cls, error: LLMError) -> "MockLLM":
        """A client that fails every call with ``error``."""

        def fail(_request: GenerationRequest) -> BaseModel:
            raise error

        return cls(fail)

    def generate(self, request: GenerationRequest) -> LLMResult:
        self.calls.append(request)
        parsed = self._responder(request)
        if not isinstance(parsed, request.output_model):
            raise TypeError(
                f"MockLLM answered with {type(parsed).__name__}, but the request wants "
                f"{request.output_model.__name__}"
            )
        return LLMResult(
            parsed=parsed,
            usage=Usage(
                input_tokens=_estimate_tokens(request_text(request)),
                output_tokens=_estimate_tokens(parsed.model_dump_json()),
            ),
            model=MOCK_MODEL,
            stop_reason="end_turn",
            latency_ms=0,
            request_id=f"mock-{len(self.calls)}",
        )


def request_text(request: GenerationRequest) -> str:
    """Every word the model would read: the system blocks, then the user text."""
    return "\n".join([*(block.text for block in request.system_blocks), request.user])


def default_responder(request: GenerationRequest) -> BaseModel:
    """The smallest valid instance of ``request.output_model``. Required fields get a placeholder built from
    the field's name, a list gets one item, and a field named ``fact_ids`` cites the first
    ``MAX_CITED_FACTS`` distinct fact IDs found in the request text (none when it has none), so grounding
    checks pass for a prompt that carries facts."""
    cited = list(dict.fromkeys(FACT_ID_PATTERN.findall(request_text(request))))[:MAX_CITED_FACTS]
    schema = request.output_model.model_json_schema()
    value = _Builder(schema.get("$defs", {}), cited).build(schema, request.output_model.__name__)
    return request.output_model.model_validate(value)


def _next_canned(queue: deque[Canned], _request: GenerationRequest) -> BaseModel:
    if not queue:
        raise RuntimeError("MockLLM has no canned answer left for this call")
    item = queue.popleft()
    if isinstance(item, LLMError):
        raise item
    return item


def _estimate_tokens(text: str) -> int:
    return (len(text) + 3) // 4


class _Builder:
    """Walks a JSON schema (what ``model_json_schema()`` returns) and produces a value that satisfies it."""

    def __init__(self, defs: dict[str, Any], fact_ids: list[str]) -> None:
        self._defs = defs
        self._fact_ids = fact_ids

    def build(self, schema: dict[str, Any], name: str, depth: int = 0) -> Any:
        if depth > _MAX_DEPTH:
            raise ValueError(f"cannot build a minimal value for {name!r}: the schema is recursive")
        if "$ref" in schema:
            return self.build(self._defs[schema["$ref"].rsplit("/", 1)[-1]], name, depth + 1)
        if "const" in schema:
            return schema["const"]
        if "enum" in schema:
            return schema["enum"][0]
        for key in ("allOf", "anyOf", "oneOf"):
            options = [o for o in schema.get(key, []) if o.get("type") != "null"]
            if options:
                return self.build(options[0], name, depth + 1)
        kind = schema.get("type")
        if kind == "object" or "properties" in schema:
            return self._object(schema, depth)
        if kind == "array":
            return self._array(schema, name, depth)
        if kind == "integer":
            return _number(schema, integer=True)
        if kind == "number":
            return _number(schema, integer=False)
        if kind == "boolean":
            return False
        if kind == "null":
            return None
        return self._string(schema, name)

    def _object(self, schema: dict[str, Any], depth: int) -> dict[str, Any]:
        required = set(schema.get("required", []))
        out: dict[str, Any] = {}
        for key, sub in schema.get("properties", {}).items():
            if key == "fact_ids":
                out[key] = list(self._fact_ids)
            elif key in required:
                out[key] = self.build(sub, key, depth + 1)
        return out

    def _array(self, schema: dict[str, Any], name: str, depth: int) -> list[Any]:
        count = max(schema.get("minItems", 0), 1)
        if "maxItems" in schema:
            count = min(count, schema["maxItems"])
        return [self.build(schema.get("items", {}), name, depth + 1) for _ in range(count)]

    @staticmethod
    def _string(schema: dict[str, Any], name: str) -> str:
        if schema.get("format") in _STRING_FORMATS:
            return _STRING_FORMATS[schema["format"]]
        text = f"Mock {name.replace('_', ' ')}"
        text = text.ljust(schema.get("minLength", 0), ".")
        return text[: schema["maxLength"]] if "maxLength" in schema else text


def _number(schema: dict[str, Any], *, integer: bool) -> int | float:
    step = 1 if integer else 0.5
    low = schema.get("minimum")
    if "exclusiveMinimum" in schema:
        low = schema["exclusiveMinimum"] + step
    high = schema.get("maximum")
    if "exclusiveMaximum" in schema:
        high = schema["exclusiveMaximum"] - step
    value: int | float = 0 if integer else 0.0
    if low is not None and value < low:
        value = low
    if high is not None and value > high:
        value = high
    return value
