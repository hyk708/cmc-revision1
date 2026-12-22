from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from hmac import compare_digest
from secrets import token_bytes
from typing import cast, override
from uuid import uuid4

import httpx
from pydantic import TypeAdapter
from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from verifiable_mas.core import (
    EventKind,
    ResultBinding,
    RunContext,
    ScopeDescriptor,
    ScopeProof,
    TaskBinding,
    canonical_bytes,
    verify_opening,
)
from verifiable_mas.core.commitment import MAX_RAW_BYTES
from verifiable_mas.core.models import Digest, Identifier

from .recorder import ScopeRecorder, ScopeSession
from .store import OpenCaptureError

_ID = TypeAdapter(Identifier)
_DIGEST = TypeAdapter(Digest)
_PROOFS = "/_vmas/scopes/"


@dataclass(frozen=True, slots=True)
class RoutePolicy:
    path: str
    operation: str
    methods: tuple[str, ...] = ("POST",)
    match_prefix: bool = False

    def matches(self, method: str, path: str) -> bool:
        return method.upper() in (m.upper() for m in self.methods) and (
            path == self.path or self.match_prefix and path.startswith(self.path.rstrip("/") + "/")
        )


@dataclass(frozen=True, slots=True)
class _Inbound:
    scope: ScopeDescriptor
    peer_actor: str
    exchange_id: str
    opening: bytes

    @classmethod
    def parse(cls, headers: Headers, recorder: ScopeRecorder, operation: str) -> "_Inbound":
        def required(name: str) -> str:
            values = headers.getlist("x-vmas-" + name)
            if len(values) != 1:
                raise ValueError(f"expected one x-vmas-{name}")
            return values[0]

        scope = ScopeDescriptor(
            task=TaskBinding(
                task_id=required("task-id"),
                plan_commitment=required("plan-commitment"),
                conversation_commitment=required("conversation-commitment"),
            ),
            context=RunContext.model_validate_json(required("context")),
            execution_id=required("execution-id"),
            scope_id=required("scope-id"),
            operation=operation,
            role="invocation",
            actor_id=required("child-actor-id"),
            key_id=required("child-key-id"),
            parent_scope_id=required("parent-scope-id"),
            parent_declaration_digest=required("parent-declaration-digest"),
            previous_scope_id=headers.get("x-vmas-previous-scope-id"),
        )
        if (scope.actor_id, scope.key_id) != (
            recorder.signing_key.observer.actor_id,
            recorder.signing_key.key_id,
        ):
            raise ValueError("child identity mismatch")
        return cls(
            scope,
            _ID.validate_python(required("parent-actor-id")),
            _ID.validate_python(required("exchange-id")),
            bytes.fromhex(_DIGEST.validate_python(required("request-opening"))),
        )


class VerifiableBoundaryMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        recorder: ScopeRecorder,
        *,
        routes: tuple[RoutePolicy, ...],
        control_token: str,
        expose_proof_endpoint: bool = True,
    ) -> None:
        if not control_token:
            raise ValueError("empty control token")
        self.app: ASGIApp = app
        self.recorder: ScopeRecorder = recorder
        self.routes: tuple[RoutePolicy, ...] = routes
        self._authorization: bytes = ("Bearer " + control_token).encode()
        self._expose: bool = expose_proof_endpoint
        self._proofs: dict[str, ScopeProof] = {}
        self._pending: dict[str, ScopeSession] = {}

    def _finish_completed(self) -> None:
        for scope_id, session in tuple(self._pending.items()):
            try:
                self._proofs[scope_id] = session.close_scope()
            except OpenCaptureError:
                return
            del self._pending[scope_id]

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope, receive)
        path = cast(str, scope["path"])
        if self._expose and request.method == "GET" and path.startswith(_PROOFS):
            if not compare_digest(
                request.headers.get("authorization", "").encode(), self._authorization
            ):
                response = Response(status_code=401, headers={"WWW-Authenticate": "Bearer"})
            else:
                self._finish_completed()
                scope_id = path.removeprefix(_PROOFS)
                proof = self._proofs.get(scope_id)
                if proof is None:
                    response = Response(status_code=409 if scope_id in self._pending else 404)
                else:
                    response = Response(proof.model_dump_json(), media_type="application/json")
            await response(scope, receive, send)
            return
        route = next((r for r in self.routes if r.matches(request.method, path)), None)
        if route is None:
            await self.app(scope, receive, send)
            return
        try:
            inbound = _Inbound.parse(request.headers, self.recorder, route.operation)
        except ValueError:
            await Response("Invalid VMAS request headers", status_code=400)(scope, receive, send)
            return
        descriptor = inbound.scope
        assert (
            descriptor.parent_scope_id is not None
            and descriptor.parent_declaration_digest is not None
        )
        trace = request.headers.get("traceparent")
        session = self.recorder.open_invocation(
            descriptor.task,
            descriptor.context,
            descriptor.execution_id,
            descriptor.scope_id,
            route.operation,
            parent_scope_id=descriptor.parent_scope_id,
            parent_declaration_digest=descriptor.parent_declaration_digest,
            previous_scope_id=descriptor.previous_scope_id,
            traceparent=trace,
        )
        capture_id = uuid4().hex
        self.recorder.witness_store.begin_capture(capture_id)
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_RAW_BYTES:
                await Response(status_code=413)(scope, receive, send)
                return
            body.extend(chunk)
        _ = session.record_exchange(
            inbound.exchange_id,
            "request",
            "receive",
            inbound.peer_actor,
            bytes(body),
            opening=inbound.opening,
        )

        replayed = False

        async def replay() -> Message:
            nonlocal replayed
            if replayed:
                return await receive()
            replayed = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        start: Message = {}
        output = bytearray()
        complete = False

        async def collect(message: Message) -> None:
            nonlocal complete
            if message["type"] == "http.response.start" and not start:
                start.update(message)
            elif message["type"] == "http.response.body" and start and not complete:
                part = cast(bytes, message.get("body", b""))
                if len(output) + len(part) > MAX_RAW_BYTES:
                    raise ValueError("response exceeds capture limit")
                output.extend(part)
                complete = not message.get("more_body", False)
            else:
                raise RuntimeError("unsupported ASGI response sequence")

        state = cast(Mapping[str, object], scope.get("state", {}))
        app_scope = dict(scope)
        app_scope["state"] = {**state, "vmas_session": session}
        app_scope["extensions"] = {}
        await self.app(app_scope, replay, collect)
        if not complete:
            raise RuntimeError("incomplete ASGI response body")
        raw = b"" if request.method == "HEAD" else bytes(output)
        opening = token_bytes(32)
        record = session.record_exchange(
            inbound.exchange_id, "response", "send", inbound.peer_actor, raw, opening=opening
        )
        headers = MutableHeaders(scope=start)
        result = ResultBinding(
            scope_id=descriptor.scope_id,
            event_id=record.event.event_id,
            output_commitment=record.event.raw_commitment,
            status_code=cast(int, start["status"]),
            media_type=headers.get("content-type", "application/octet-stream"),
        )
        _ = session.record_event(EventKind.STATE, canonical_bytes(result), statement=result)
        headers["x-vmas-scope-id"] = descriptor.scope_id
        headers["x-vmas-exchange-id"] = inbound.exchange_id
        headers["x-vmas-response-opening"] = opening.hex()
        headers["x-vmas-response-commitment"] = record.event.raw_commitment
        await send(start)
        await send({"type": "http.response.body", "body": raw, "more_body": False})
        self.recorder.witness_store.finish_capture(capture_id)
        self._pending[descriptor.scope_id] = session
        self._finish_completed()


class _ResponseStream(httpx.AsyncByteStream):
    """Keep the encoded bytes for the commitment as HTTPX decodes the caller's response."""

    def __init__(self, stream: httpx.AsyncByteStream) -> None:
        self._stream: httpx.AsyncByteStream = stream
        self.raw: bytearray = bytearray()

    @override
    async def __aiter__(self) -> AsyncIterator[bytes]:
        async for part in self._stream:
            if len(self.raw) + len(part) > MAX_RAW_BYTES:
                raise ValueError("response exceeds capture limit")
            self.raw.extend(part)
            yield part

    @override
    async def aclose(self) -> None:
        await self._stream.aclose()


class VerifiableHttpClient:
    def __init__(
        self,
        recorder: ScopeRecorder,
        session: ScopeSession,
        *,
        client: httpx.AsyncClient,
        peer_control_token: str,
    ) -> None:
        if recorder is not session.recorder:
            raise ValueError("session belongs to another recorder")
        self.recorder: ScopeRecorder = recorder
        self.session: ScopeSession = session
        self.client: httpx.AsyncClient = client
        self._token: str = peer_control_token

    async def request(
        self,
        method: str,
        url: str,
        *,
        child_actor_id: str,
        child_key_id: str,
        child_scope_id: str,
        operation: str,
        content: bytes = b"",
        headers: Mapping[str, str] | None = None,
        previous_scope_id: str | None = None,
        traceparent: str | None = None,
    ) -> httpx.Response:
        scope = self.session.scope
        request = self.client.build_request(method, url, content=content, headers=headers)
        trace = (
            traceparent
            if traceparent is not None
            else request.headers.get("traceparent", self.session.traceparent)
        )
        opening = token_bytes(32)
        exchange_id = child_scope_id
        self.recorder.witness_store.begin_capture(exchange_id)
        declaration = self.session.declare_child(
            child_actor_id,
            child_key_id,
            child_scope_id,
            operation,
            previous_scope_id=previous_scope_id,
            traceparent=trace,
        )
        _ = self.session.record_exchange(
            exchange_id,
            "request",
            "send",
            child_actor_id,
            content,
            opening=opening,
            traceparent=trace,
        )
        request.headers.update(
            {
                "X-VMAS-Task-Id": scope.task.task_id,
                "X-VMAS-Plan-Commitment": scope.task.plan_commitment,
                "X-VMAS-Conversation-Commitment": scope.task.conversation_commitment,
                "X-VMAS-Context": scope.context.model_dump_json(),
                "X-VMAS-Execution-Id": scope.execution_id,
                "X-VMAS-Scope-Id": child_scope_id,
                "X-VMAS-Child-Actor-Id": child_actor_id,
                "X-VMAS-Child-Key-Id": child_key_id,
                "X-VMAS-Parent-Actor-Id": scope.actor_id,
                "X-VMAS-Parent-Scope-Id": scope.scope_id,
                "X-VMAS-Parent-Declaration-Digest": declaration.declaration_digest,
                "X-VMAS-Exchange-Id": exchange_id,
                "X-VMAS-Request-Opening": opening.hex(),
            }
        )
        if previous_scope_id is not None:
            request.headers["x-vmas-previous-scope-id"] = previous_scope_id
        if trace is not None:
            request.headers["traceparent"] = trace
        response = await self.client.send(request, stream=True, follow_redirects=False)
        try:
            if response.is_stream_consumed:
                body = response.content
            else:
                assert isinstance(response.stream, httpx.AsyncByteStream)
                stream = _ResponseStream(response.stream)
                response.stream = stream
                _ = await response.aread()
                body = bytes(stream.raw)
        finally:
            await response.aclose()
        if (
            response.headers.get("x-vmas-scope-id") != child_scope_id
            or response.headers.get("x-vmas-exchange-id") != exchange_id
        ):
            raise ValueError("response scope or exchange mismatch")
        nonce = bytes.fromhex(
            _DIGEST.validate_python(response.headers.get("x-vmas-response-opening"))
        )
        if not verify_opening(
            _DIGEST.validate_python(response.headers.get("x-vmas-response-commitment")), body, nonce
        ):
            raise ValueError("response commitment mismatch")
        _ = self.session.record_exchange(
            exchange_id,
            "response",
            "receive",
            child_actor_id,
            body,
            opening=nonce,
            traceparent=trace,
        )
        self.recorder.witness_store.finish_capture(exchange_id)
        return response

    async def fetch_child_scope_proof(self, base_url: str, scope_id: str) -> ScopeProof:
        _ = _ID.validate_python(scope_id)
        response = await self.client.get(
            base_url.rstrip("/") + _PROOFS + scope_id,
            headers={"Authorization": "Bearer " + self._token},
            follow_redirects=False,
        )
        _ = response.raise_for_status()
        proof = ScopeProof.model_validate_json(response.content)
        parent = self.session.scope
        if (
            proof.scope.scope_id,
            proof.scope.parent_scope_id,
            proof.scope.task,
            proof.scope.context,
            proof.scope.execution_id,
        ) != (scope_id, parent.scope_id, parent.task, parent.context, parent.execution_id):
            raise ValueError("unexpected child proof")
        return proof
