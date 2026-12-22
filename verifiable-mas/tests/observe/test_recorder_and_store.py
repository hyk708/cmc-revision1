import base64
from pathlib import Path

import pytest

from verifiable_mas.anchor.protocol import CheckpointPolicy
from verifiable_mas.core import (
    DomainStatement,
    EventKind,
    PublicEvent,
    ResultBinding,
    canonical_bytes,
    checkpoint_digest,
    public_leaf_bytes,
    tree_root,
    verify_dag,
    verify_opening,
)
from verifiable_mas.observe import OpenCaptureError, WitnessStore

from .conftest import CONTEXT, TASK, TRACE, TestLedger, recorder


def test_persistent_append_only_witness_and_capture(tmp_path: Path) -> None:
    store = WitnessStore(tmp_path)
    store.begin_capture("stream")
    witness = store.record_private("scope", "e", b"secret")
    reopened = WitnessStore(tmp_path)
    assert reopened.has_open_captures()
    with pytest.raises(ValueError):
        _ = reopened.record_private("scope", "e", b"replacement")
    opening = reopened.get_opening("scope", "e")
    assert verify_opening(
        witness.commitment, base64.b64decode(opening.raw_base64), bytes.fromhex(opening.opening_hex)
    )
    reopened.finish_capture("stream")
    assert not store.has_open_captures()


@pytest.mark.parametrize(
    ("policy", "sizes"),
    [
        (CheckpointPolicy.PER_EVENT, tuple(range(1, 9))),
        (CheckpointPolicy.TRANSITION, (1, 3, 4, 6, 7, 8)),
        (CheckpointPolicy.SCOPE_CLOSE, (8,)),
    ],
)
def test_checkpoint_prefixes_disclosures_and_dag(
    policy: CheckpointPolicy, sizes: tuple[int, ...]
) -> None:
    ledger = TestLedger()
    rec = recorder(policy=policy, ledger=ledger)
    session = rec.open_execution(TASK, CONTEXT, "run1", "scope", "compute")
    result = session.record_event(EventKind.RETURN, b"private-result").event
    stmt = DomainStatement(kind="review")
    _ = session.record_event(
        EventKind.STATE, canonical_bytes(stmt), statement=stmt, predecessors=()
    )
    declaration = session.declare_child("child", "key", "child1", "operation")
    _ = session.record_exchange("x", "request", "send", "child", b"private-request")
    binding = ResultBinding(
        scope_id="scope",
        event_id=result.event_id,
        output_commitment=result.raw_commitment,
        status_code=200,
        media_type="text/plain",
    )
    rec.witness_store.begin_capture("c1")
    with pytest.raises(OpenCaptureError):
        _ = session.close_scope()
    with pytest.raises(OpenCaptureError):
        _ = session.seal_and_close(binding, ())
    rec.witness_store.finish_capture("c1")
    proof = session.seal_and_close(binding, ())
    assert session.close_scope() == proof
    assert tuple(entry.checkpoint for entry in ledger.entries) == proof.checkpoints
    assert tuple(entry.publication for entry in ledger.entries) == proof.references
    assert tuple(cp.header.tree_size for cp in proof.checkpoints) == sizes
    assert [cp.header.closed for cp in proof.checkpoints] == [False] * (len(sizes) - 1) + [True]
    events = sorted(proof.dag.nodes, key=lambda n: n.event.sequence)
    leaves = tuple(public_leaf_bytes(n.event, n.receipt) for n in events)
    for cp in proof.checkpoints:
        assert cp.header.tree_root == tree_root(leaves[: cp.header.tree_size])
        if cp.header.tree_size == 4:
            assert declaration.declaration_digest == checkpoint_digest(cp)
    for item in (*proof.statements, *proof.exchanges):
        ev = next(node.event for node in events if node.event.event_id == item.event_id)
        assert verify_opening(
            ev.raw_commitment, canonical_bytes(item.statement), bytes.fromhex(item.opening_hex)
        )
    verify_dag(proof.dag, CONTEXT, (rec.registered_key,))
    assert len(proof.dag.manifest.tips) == 1
    assert all(type(n.event) is PublicEvent for n in events)
    receipt = session.build_private_response_receipt(result.event_id, binding, "e" * 64)
    assert verify_opening(
        binding.output_commitment, b"private-result", bytes.fromhex(receipt.opening_hex)
    )
    assert receipt.opening_hex not in proof.model_dump_json()
    assert "private-result" not in proof.model_dump_json()
    with pytest.raises(RuntimeError):
        _ = session.record_event(EventKind.STATE, b"late")


def test_sync_async_and_failed_in_process_boundaries() -> None:
    import asyncio

    from verifiable_mas.observe import ScopeSession, observed_invocation, observed_scope

    ledger = TestLedger()
    rec = recorder(ledger=ledger)

    @observed_scope(rec, TASK, CONTEXT, "exec", operation="add")
    def add(session: ScopeSession, a: int) -> int:
        _ = session.record_event(EventKind.PROCESS, bytes([a]))
        return a + 1

    @observed_scope(rec, TASK, CONTEXT, "exec", operation="echo")
    async def echo(session: ScopeSession, a: bytes) -> bytes:
        _ = session.record_event(EventKind.PROCESS, a)
        return a

    assert add(2) == 3 and add(3) == 4
    assert asyncio.run(echo(b"result")) == b"result"
    assert (
        len(
            {
                entry.checkpoint.header.scope.scope_id
                for entry in ledger.entries
                if entry.checkpoint.header.closed
            }
        )
        == 3
    )
    with (
        pytest.raises(ArithmeticError),
        observed_invocation(
            rec,
            TASK,
            CONTEXT,
            "exec",
            "inv",
            "compute",
            parent_scope_id="root",
            parent_declaration_digest="c" * 64,
        ) as invocation,
    ):
        _ = invocation.record_event(EventKind.PROCESS, b"incomplete")
        raise ArithmeticError
    assert rec.witness_store.has_open_captures()
    assert not ledger.entries[-1].checkpoint.header.closed


def test_trace_metadata_does_not_change_public_digest() -> None:
    from verifiable_mas.observe import ScopeRecorder

    rec = recorder()
    plain = rec.open_execution(TASK, CONTEXT, "exec", "root", "run")
    other = ScopeRecorder(rec.signing_key, WitnessStore(), TestLedger())
    traced = other.open_execution(TASK, CONTEXT, "exec", "root", "run", traceparent=TRACE)
    raw = b"identical"
    salt = bytes(range(32))
    first = plain.record_event(EventKind.PROCESS, raw, opening=salt)
    second = traced.record_event(EventKind.PROCESS, raw, opening=salt)
    assert first.event == second.event
    assert first.receipt == second.receipt
