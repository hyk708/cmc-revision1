import asyncio
from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI, Request
from starlette.responses import StreamingResponse

from verifiable_mas.anchor.protocol import CheckpointPolicy
from verifiable_mas.core import (
    ChildDeclaration,
    EventKind,
    ExecutionSeal,
    ResultBinding,
    ScopeClosure,
    ScopeDescriptor,
    checkpoint_digest,
    event_digest,
    verify_dag,
    verify_opening,
)
from verifiable_mas.observe import OpenCaptureError, RecordedEvent
from verifiable_mas.observe.http_middleware import (
    RoutePolicy,
    VerifiableBoundaryMiddleware,
    VerifiableHttpClient,
)

from .conftest import CONTEXT, TASK, TRACE, TestLedger, recorder


class Collector:
    def __init__(self) -> None:
        self.records: list[tuple[RecordedEvent, str | None]] = []

    def on_event_recorded(
        self, scope: ScopeDescriptor, record: RecordedEvent, *, traceparent: str | None = None
    ) -> None:
        assert record.event.observer.actor_id == scope.actor_id
        self.records.append((record, traceparent))


@pytest.mark.parametrize(
    ("policy", "abort"),
    [
        (CheckpointPolicy.PER_EVENT, False),
        (CheckpointPolicy.TRANSITION, False),
        (CheckpointPolicy.SCOPE_CLOSE, False),
        (CheckpointPolicy.PER_EVENT, True),
    ],
)
def test_two_sided_asgi(policy: CheckpointPolicy, abort: bool) -> None:
    async def exercise() -> None:
        ledger = TestLedger()
        sink = Collector()
        parent = recorder(ledger=ledger, policy=policy)
        child = recorder("child", ledger=ledger, policy=policy, sinks=(sink,))
        session = parent.open_execution(TASK, CONTEXT, "execution", "root", "root-op")
        app = FastAPI()

        @app.post("/convert")
        async def convert(request: Request) -> StreamingResponse:
            assert await request.body() == b"private-input"
            assert request.headers["traceparent"] == TRACE

            async def chunks() -> AsyncIterator[bytes]:
                yield b"private-"
                if abort:
                    raise RuntimeError("stream interrupted")
                yield b"output"

            return StreamingResponse(chunks(), media_type="application/octet-stream")

        boundary = VerifiableBoundaryMiddleware(
            app, child, routes=(RoutePolicy("/convert", "transform"),), control_token="secret"
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=boundary), base_url="http://peer"
        ) as http:
            client = VerifiableHttpClient(parent, session, client=http, peer_control_token="secret")
            call = client.request(
                "POST",
                "/convert",
                child_actor_id="child",
                child_key_id="child-key",
                child_scope_id="child1",
                operation="transform",
                content=b"private-input",
                traceparent=TRACE,
            )
            if abort:
                with pytest.raises(RuntimeError, match="stream interrupted"):
                    _ = await call
                assert child.witness_store.has_open_captures()
                with pytest.raises(OpenCaptureError):
                    _ = session.close_scope()
                assert all(not e.checkpoint.header.closed for e in ledger.entries)
                return
            response = await call
            assert response.content == b"private-output"
            assert (await http.get("/_vmas/scopes/child1")).status_code == 401
            child_proof = await client.fetch_child_scope_proof("http://peer", "child1")
            result = next(
                d.statement
                for d in child_proof.statements
                if isinstance(d.statement, ResultBinding)
            )
            assert verify_opening(
                result.output_commitment,
                response.content,
                bytes.fromhex(response.headers["x-vmas-response-opening"]),
            )
            closure = ScopeClosure(
                actor_id=child_proof.scope.actor_id,
                scope_id=child_proof.scope.scope_id,
                checkpoint_digest=checkpoint_digest(child_proof.checkpoints[-1]),
            )
            proof = session.seal_and_close(result, (closure,))
            assert proof.statements[-1].statement == ExecutionSeal(
                result=result, closures=(closure,)
            )
            declaration = next(
                d.statement for d in proof.statements if isinstance(d.statement, ChildDeclaration)
            )
            assert declaration.child_scope_id == child_proof.scope.scope_id
            child_open = next(n.event for n in child_proof.dag.nodes if n.event.sequence == 1)
            declaration_event_id = next(
                d.event_id for d in proof.statements if d.statement == declaration
            )
            by_event = {e.checkpoint.header.last_event_id: i for i, e in enumerate(ledger.entries)}
            if policy != CheckpointPolicy.SCOPE_CLOSE:
                assert by_event[declaration_event_id] < by_event[child_open.event_id]
            for p in (proof, child_proof):
                assert (
                    "private-input" not in p.model_dump_json()
                    and "private-output" not in p.model_dump_json()
                )
            for a, b in zip(proof.exchanges, child_proof.exchanges, strict=True):
                if policy != CheckpointPolicy.SCOPE_CLOSE:
                    sent, received = (a, b) if a.statement.direction == "send" else (b, a)
                    assert by_event[sent.event_id] < by_event[received.event_id]
                assert a.statement.payload_commitment == b.statement.payload_commitment
                assert (
                    a.statement.exchange_id == b.statement.exchange_id
                    and a.statement.direction != b.statement.direction
                )
            assert len(proof.exchanges) == 2
            assert all(
                trace == TRACE and rec.receipt.event_commitment == event_digest(rec.event)
                for rec, trace in sink.records
            )
            verify_dag(child_proof.dag, CONTEXT, (child.registered_key,))
            assert sink.records[-1][0].event.kind == EventKind.CLOSURE

    asyncio.run(exercise())


def test_overlapping_captures_defer_closure_until_idle() -> None:
    from starlette.responses import Response

    async def exercise() -> None:
        parent = recorder()
        child = recorder("child")
        root = parent.open_execution(TASK, CONTEXT, "exec", "root", "batch")
        app = FastAPI()
        underway = asyncio.Event()
        resume = asyncio.Event()

        @app.post("/work/{name}")
        async def work(name: str) -> Response:
            if name == "first":
                underway.set()
                _ = await resume.wait()
            return Response(name)

        boundary = VerifiableBoundaryMiddleware(
            app, child, routes=(RoutePolicy("/work", "work", match_prefix=True),), control_token="t"
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=boundary), base_url="http://peer"
        ) as http:
            client = VerifiableHttpClient(parent, root, client=http, peer_control_token="t")

            async def invoke(name: str) -> httpx.Response:
                return await client.request(
                    "POST",
                    "/work/" + name,
                    child_actor_id="child",
                    child_key_id="child-key",
                    child_scope_id=name,
                    operation="work",
                )

            first = asyncio.create_task(invoke("first"))
            _ = await asyncio.wait_for(underway.wait(), 2)
            assert (await invoke("second")).content == b"second"
            pending = await http.get("/_vmas/scopes/second", headers={"Authorization": "Bearer t"})
            assert pending.status_code == 409
            resume.set()
            assert (await first).content == b"first"
            for name in ("first", "second"):
                proof = await client.fetch_child_scope_proof("http://peer", name)
                assert proof.checkpoints[-1].header.closed
            assert not child.witness_store.has_open_captures()

    asyncio.run(exercise())


def test_client_rejects_mismatched_response_commitment() -> None:
    async def exercise() -> None:
        rec = recorder()
        root = rec.open_execution(TASK, CONTEXT, "exec", "root", "run")

        def peer(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                content=b"corrupted",
                headers={
                    "x-vmas-scope-id": request.headers["x-vmas-scope-id"],
                    "x-vmas-exchange-id": request.headers["x-vmas-exchange-id"],
                    "x-vmas-response-opening": "00" * 32,
                    "x-vmas-response-commitment": "ab" * 32,
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(peer)) as http:
            client = VerifiableHttpClient(rec, root, client=http, peer_control_token="t")
            with pytest.raises(ValueError, match="response commitment mismatch"):
                _ = await client.request(
                    "POST",
                    "http://peer/work",
                    child_actor_id="child",
                    child_key_id="key",
                    child_scope_id="child",
                    operation="work",
                )
        with pytest.raises(OpenCaptureError):
            _ = root.close_scope()
        assert [d.statement.phase for d in root.build_scope_proof().exchanges] == ["request"]

    asyncio.run(exercise())
