from base64 import urlsafe_b64encode
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal, Protocol
from uuid import uuid4

import httpx
from pydantic import BaseModel

from verifiable_mas.core import CallContext, RunContext, WireModel

from .search_catalog import SearchResult


class LLMMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class LLMResponse(BaseModel):
    content: str


class LLMClient(Protocol):
    def complete(
        self, messages: Sequence[LLMMessage], *, temperature: float = 0.0
    ) -> LLMResponse: ...


class _Choice(BaseModel):
    message: LLMResponse


class _Completion(BaseModel):
    choices: list[_Choice]


class ProviderRegistration(WireModel):
    context: RunContext
    logical_request_id: str

    def new_call_header(self) -> str:
        call = CallContext(
            context=self.context,
            logical_request_id=self.logical_request_id,
            call_id=uuid4().hex,
            attempt_id=uuid4().hex,
        )
        return urlsafe_b64encode(call.model_dump_json().encode()).rstrip(b"=").decode("ascii")


@dataclass(frozen=True)
class OpenAICompatClient:
    base_url: str
    model: str
    api_key: str | None = field(default=None, repr=False)
    timeout_seconds: float = 60.0
    registration: ProviderRegistration | None = None

    def complete(self, messages: Sequence[LLMMessage], *, temperature: float = 0.0) -> LLMResponse:
        headers = {"Authorization": "Bearer " + self.api_key} if self.api_key else {}
        if self.registration is not None:
            headers["x-mas-call-context"] = self.registration.new_call_header()
        response = httpx.post(
            self.base_url.rstrip("/") + "/chat/completions",
            headers=headers,
            json={
                "model": self.model,
                "temperature": temperature,
                "messages": [m.model_dump() for m in messages],
            },
            timeout=self.timeout_seconds,
            trust_env=httpx.URL(self.base_url).host not in {"localhost", "127.0.0.1", "::1"},
        )
        _ = response.raise_for_status()
        reply = _Completion.model_validate_json(response.content)
        if not reply.choices:
            raise ValueError("LLM returned no choices")
        return reply.choices[0].message


class MockLLMClient:
    def complete(self, messages: Sequence[LLMMessage], *, temperature: float = 0.0) -> LLMResponse:
        _ = temperature
        flights = SearchResult.model_validate_json(messages[-1].content).flights
        return LLMResponse(
            content=min(flights, key=lambda f: (f.round_trip_krw, f.candidate_id)).candidate_id
        )
