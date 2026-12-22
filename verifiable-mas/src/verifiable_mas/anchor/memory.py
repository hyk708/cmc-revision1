from abc import ABC
from collections import defaultdict
from hashlib import sha256
from threading import Lock
from typing import override
from weakref import finalize

from verifiable_mas.core import (
    ChainSnapshot,
    PackagePublication,
    RegisteredCheckpoint,
    RegistryDomain,
    SignedCheckpoint,
    canonical_bytes,
    checkpoint_bytes,
    checkpoint_digest,
)

from .protocol import AnchorBackend, AnchorError


def same_domain(left: RegistryDomain, right: RegistryDomain) -> bool:
    return (
        left.chain_id == right.chain_id
        and left.registry_address.lower() == right.registry_address.lower()
        and left.code_hash == right.code_hash
    )


class ConfirmableAnchorBackend(AnchorBackend, ABC):
    def __init__(self) -> None:
        self._empty_tasks: dict[int, str] = {}

    def _remember_query(self, snapshot: ChainSnapshot, task_id: str) -> ChainSnapshot:
        if not snapshot.registrations:
            key = id(snapshot)
            self._empty_tasks[key] = task_id
            _ = finalize(snapshot, self._empty_tasks.pop, key, None)
        return snapshot

    @override
    def confirm_snapshot(self, snapshot: ChainSnapshot, *, task_id: str | None = None) -> None:
        """Supply task_id when confirming an empty snapshot loaded from the wire."""
        if not same_domain(snapshot.domain, self.domain):
            raise AnchorError("snapshot_domain_mismatch", status="FALSIFIED")
        if task_id is None:
            if snapshot.registrations:
                task_id = snapshot.registrations[0].checkpoint.header.scope.task.task_id
            else:
                task_id = self._empty_tasks.get(id(snapshot))
        if task_id is None:
            raise AnchorError("empty_snapshot_requires_task_id", status="INSUFFICIENT")
        actual = self.snapshot(task_id, block_number=snapshot.block_number)
        if actual.block_hash.lower() != snapshot.block_hash.lower():
            raise AnchorError("snapshot_block_hash_mismatch", status="FALSIFIED")
        if (
            len(actual.registrations) != len(snapshot.registrations)
            or any(
                left.publication != right.publication
                or checkpoint_bytes(left.checkpoint) != checkpoint_bytes(right.checkpoint)
                for left, right in zip(actual.registrations, snapshot.registrations, strict=True)
            )
            or actual.ignored_registration_count != snapshot.ignored_registration_count
        ):
            raise AnchorError("snapshot_registrations_mismatch", status="FALSIFIED")


class InMemoryAnchorBackend(ConfirmableAnchorBackend):
    def __init__(self, domain: RegistryDomain | None = None) -> None:
        super().__init__()
        self._domain: RegistryDomain = domain or RegistryDomain(
            chain_id=31337,
            registry_address="0x" + "00" * 20,
            code_hash=sha256(b"InMemoryAnchorBackend").hexdigest(),
        )
        self._blocks: list[str] = ["0x" + sha256(canonical_bytes(self.domain)).hexdigest()]
        self._records: defaultdict[str, list[RegisteredCheckpoint]] = defaultdict(list)
        self._lock: Lock = Lock()

    @property
    @override
    def domain(self) -> RegistryDomain:
        return self._domain

    @override
    def publish_checkpoint(self, checkpoint: SignedCheckpoint) -> RegisteredCheckpoint:
        if not same_domain(checkpoint.header.domain, self.domain):
            raise AnchorError("checkpoint_domain_mismatch", status="FALSIFIED")
        checkpoint = checkpoint.model_copy(deep=True)
        digest = bytes.fromhex(checkpoint_digest(checkpoint))
        with self._lock:
            height = len(self._blocks)
            parent = bytes.fromhex(self._blocks[-1][2:])
            tx = sha256(parent + digest).digest()
            block = "0x" + sha256(parent + tx).hexdigest()
            record = RegisteredCheckpoint(
                checkpoint=checkpoint,
                publication=PackagePublication(
                    tx_hash="0x" + tx.hex(),
                    log_index=0,
                    block_number=height,
                    block_hash=block,
                    index=height - 1,
                ),
            )
            self._records[checkpoint.header.scope.task.task_id].append(record)
            self._blocks.append(block)
        return record.model_copy(deep=True)

    @override
    def snapshot(self, task_id: str, *, block_number: int | None = None) -> ChainSnapshot:
        with self._lock:
            height = len(self._blocks) - 1 if block_number is None else block_number
            if not 0 <= height < len(self._blocks):
                raise AnchorError("unknown_block", status="INSUFFICIENT")
            records = tuple(
                r.model_copy(deep=True)
                for r in self._records.get(task_id, ())
                if r.publication.block_number <= height
            )
            snap = ChainSnapshot(
                domain=self.domain,
                block_number=height,
                block_hash=self._blocks[height],
                registrations=records,
            )
        return self._remember_query(snap, task_id)
