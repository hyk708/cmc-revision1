from collections.abc import Callable

import pytest

from verifiable_mas.anchor import (
    AnchorBackend,
    AnchorError,
    InMemoryAnchorBackend,
    compute_snapshot_pin,
    verify_snapshot_pin,
)
from verifiable_mas.core import ChainSnapshot, DomainStatement, RegistryDomain, SignedCheckpoint

type Factory = Callable[[RegistryDomain, str, int], SignedCheckpoint]


def test_deterministic_task_history(checkpoint: Factory) -> None:
    def replay(backend: AnchorBackend) -> ChainSnapshot:
        genesis = backend.snapshot("task")
        assert genesis.block_number == 0 and genesis.registrations == ()
        backend.confirm_snapshot(genesis)
        records = tuple(
            backend.publish_checkpoint(checkpoint(backend.domain, name, i))
            for i, name in enumerate(("task", "other", "task"), 1)
        )
        assert [r.publication.index for r in records] == [0, 1, 2]
        assert [r.publication.block_number for r in records] == [1, 2, 3]
        old = backend.snapshot("task", block_number=2)
        assert old.block_hash == records[1].publication.block_hash
        assert old.registrations == records[:1]
        backend.confirm_snapshot(old)
        snap = backend.snapshot("task")
        assert snap.registrations == records[::2]
        backend.confirm_snapshot(ChainSnapshot.model_validate_json(snap.model_dump_json()))
        return snap

    first = replay(InMemoryAnchorBackend())
    assert verify_snapshot_pin(replay(InMemoryAnchorBackend()), compute_snapshot_pin(first))


def test_rejects_tampering(checkpoint: Factory) -> None:
    backend = InMemoryAnchorBackend()
    first, second = (
        backend.publish_checkpoint(checkpoint(backend.domain, "task", i)) for i in (1, 2)
    )
    snap = backend.snapshot("task")
    for altered in (
        snap.model_copy(update={"domain": backend.domain.model_copy(update={"chain_id": 999})}),
        snap.model_copy(update={"block_hash": "0x" + "ff" * 32}),
        snap.model_copy(update={"registrations": (first,)}),
        snap.model_copy(update={"ignored_registration_count": 1}),
        snap.model_copy(
            update={
                "registrations": (
                    first,
                    second.model_copy(update={"publication": first.publication}),
                )
            }
        ),
    ):
        with pytest.raises(AnchorError) as error:
            backend.confirm_snapshot(altered)
        assert error.value.status == "FALSIFIED"
    with pytest.raises(AnchorError):
        _ = backend.snapshot("task", block_number=3)


def test_confirmation_compares_checkpoint_wire_bytes(checkpoint: Factory) -> None:
    backend = InMemoryAnchorBackend()
    cp = checkpoint(backend.domain, "task", 1)
    record = backend.publish_checkpoint(cp)
    snap = backend.snapshot("task")
    claim = DomainStatement.model_validate({"kind": "result_count", "value": True})
    altered_cp = cp.model_copy(update={"header": cp.header.model_copy(update={"statement": claim})})
    altered = record.model_copy(update={"checkpoint": altered_cp})
    with pytest.raises(AnchorError, match="registrations_mismatch"):
        backend.confirm_snapshot(snap.model_copy(update={"registrations": (altered,)}))


def test_confirm_detached_empty_snapshot(checkpoint: Factory) -> None:
    backend = InMemoryAnchorBackend()
    _ = backend.publish_checkpoint(checkpoint(backend.domain, "present", 1))
    empty = ChainSnapshot.model_validate_json(backend.snapshot("absent").model_dump_json())
    with pytest.raises(AnchorError, match="requires_task_id"):
        backend.confirm_snapshot(empty)
    backend.confirm_snapshot(empty, task_id="absent")
    with pytest.raises(AnchorError, match="registrations_mismatch") as error:
        backend.confirm_snapshot(empty, task_id="present")
    assert error.value.status == "FALSIFIED"
