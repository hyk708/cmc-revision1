from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import BaseModel, JsonValue

from verifiable_mas.core.checkpoint import (
    checkpoint_bytes,
    checkpoint_digest,
    header_bytes,
    public_leaf_bytes,
    sign_checkpoint,
    verify_checkpoint_signature,
)
from verifiable_mas.core.dag import build_dag, verify_dag
from verifiable_mas.core.models import (
    DomainStatement,
    ExecutionPackage,
    PublicEvent,
    SignedCheckpoint,
    SignedEvent,
)
from verifiable_mas.core.package import (
    package_bytes,
    package_digest,
    scope_proof_bytes,
    scope_proof_digest,
)
from verifiable_mas.core.signatures import (
    EventSigningKey,
    RegisteredKey,
    event_digest,
    verify_receipt,
)


class ReceiptCase(BaseModel):
    event: PublicEvent
    registered: RegisteredKey
    seed_hex: str
    event_digest: str
    receipt: JsonValue
    leaf_hex: str


class DagCase(BaseModel):
    bundle: JsonValue
    root_hash: str


class CheckpointCase(BaseModel):
    checkpoint: SignedCheckpoint
    header_hex: str
    checkpoint_hex: str
    digest: str


class PackageCase(BaseModel):
    package: ExecutionPackage
    package_hex: str
    digest: str
    scope_hex: str
    scope_digest: str


class ProtocolVectors(BaseModel):
    event_receipt_cases: tuple[ReceiptCase, ...]
    dag_cases: tuple[DagCase, ...]
    checkpoint_cases: tuple[CheckpointCase, ...]
    candidate_statement_case: CheckpointCase
    package_case: PackageCase


VECTORS = ProtocolVectors.model_validate_json(
    Path(__file__).with_name("thesis_v2_vectors.json").read_bytes()
)


def test_signed_events_and_dag() -> None:
    events = VECTORS.event_receipt_cases
    registry = (events[0].registered,)
    pairs: list[tuple[PublicEvent, SignedEvent]] = []
    for case in events:
        key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(case.seed_hex))
        signer = EventSigningKey(case.event.observer, case.registered.key_id, key)
        receipt = signer.sign_event(case.event)
        assert event_digest(case.event) == case.event_digest
        assert receipt.model_dump(mode="json") == case.receipt
        assert public_leaf_bytes(case.event, receipt).hex() == case.leaf_hex
        assert verify_receipt(case.event, receipt, registry, case.event.context)
        pairs.append((case.event, receipt))
    assert len(VECTORS.dag_cases) == 1
    dag = build_dag(tuple(reversed(pairs)), events[0].event.context, registry)
    assert dag.model_dump(mode="json") == VECTORS.dag_cases[0].bundle
    assert dag.root_hash == VECTORS.dag_cases[0].root_hash
    verify_dag(dag, events[0].event.context, registry)


def test_checkpoints_and_flat_statement() -> None:
    actor = VECTORS.event_receipt_cases[0]
    key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(actor.seed_hex))
    for case in (*VECTORS.checkpoint_cases, VECTORS.candidate_statement_case):
        cp = sign_checkpoint(case.checkpoint.header, key)
        assert header_bytes(cp.header).hex() == case.header_hex
        assert cp == case.checkpoint
        assert checkpoint_bytes(cp).hex() == case.checkpoint_hex
        assert checkpoint_digest(cp) == case.digest
        assert verify_checkpoint_signature(cp, (actor.registered,))
    candidate = VECTORS.candidate_statement_case.checkpoint.header.statement
    assert isinstance(candidate, DomainStatement)
    assert candidate.kind == "candidate_set"
    assert set(candidate.model_dump()) == {"kind", "receipt"}
    assert DomainStatement.model_validate_json(candidate.model_dump_json()) == candidate


def test_package_serialization() -> None:
    case = VECTORS.package_case
    scope = case.package.scopes[0]
    assert scope_proof_bytes(scope).hex() == case.scope_hex
    assert scope_proof_digest(scope) == case.scope_digest
    assert package_bytes(case.package).hex() == case.package_hex
    assert package_digest(case.package) == case.digest
