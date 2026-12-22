from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import BaseModel, ValidationError

from verifiable_mas.anchor.snapshot import compute_snapshot_pin, verify_snapshot_pin
from verifiable_mas.core.checkpoint import public_leaf_bytes, verify_checkpoint_signature
from verifiable_mas.core.dag import DagBundle, DagViolationError, build_dag, verify_dag
from verifiable_mas.core.models import (
    ChainSnapshot,
    DomainStatement,
    EventEnvelope,
    PackagePublication,
    PublicEvent,
    RawReference,
    RegisteredCheckpoint,
    ScopeProof,
    SignedCheckpoint,
)
from verifiable_mas.core.signatures import EventSigningKey, RegisteredKey, verify_receipt


class Receipt(BaseModel):
    event: PublicEvent
    registered: RegisteredKey
    seed_hex: str


class Dag(BaseModel):
    bundle: DagBundle


class Checkpoint(BaseModel):
    checkpoint: SignedCheckpoint


class Cases(BaseModel):
    event_receipt_cases: tuple[Receipt, ...]
    dag_cases: tuple[Dag, ...]
    checkpoint_cases: tuple[Checkpoint, ...]


CASES = Cases.model_validate_json(
    (Path(__file__).parents[1] / "golden/thesis_v2_vectors.json").read_bytes()
)
DAG = CASES.dag_cases[0].bundle
CP = CASES.checkpoint_cases[0].checkpoint
ACTOR = CASES.event_receipt_cases[0]


@pytest.mark.parametrize(
    ("defect", "code"),
    [
        ("cycle", "causal_sequence"),
        ("parent", "missing_parent"),
        ("gap", "closure_sequence"),
        ("orphan", "closure_coverage"),
    ],
)
def test_dag_rejects_invalid_topology(defect: str, code: str) -> None:
    events = [node.event for node in DAG.nodes]
    if defect == "cycle":
        events[0] = events[0].model_copy(update={"parent_event_ids": ("e3",)})
    elif defect == "parent":
        events[2] = events[2].model_copy(update={"parent_event_ids": ("absent",)})
    elif defect == "gap":
        events[2] = events[2].model_copy(update={"sequence": 4})
    else:
        events[2] = events[2].model_copy(update={"parent_event_ids": ("e1",)})
    signer = EventSigningKey(
        ACTOR.event.observer,
        ACTOR.registered.key_id,
        Ed25519PrivateKey.from_private_bytes(bytes.fromhex(ACTOR.seed_hex)),
    )
    with pytest.raises(DagViolationError, match=code):
        _ = build_dag(
            tuple((ev, signer.sign_event(ev)) for ev in events),
            ACTOR.event.context,
            (ACTOR.registered,),
        )


def test_tampering_and_ambiguous_registry() -> None:
    registry = (ACTOR.registered,)
    with pytest.raises(DagViolationError):
        verify_dag(DAG.model_copy(update={"root_hash": "0" * 64}), ACTOR.event.context, registry)
    node = DAG.nodes[0]
    assert not verify_receipt(
        node.event,
        node.receipt.model_copy(update={"signature": "00" * 64}),
        registry,
        ACTOR.event.context,
    )
    assert not verify_receipt(node.event, node.receipt, registry * 2, ACTOR.event.context)
    assert not verify_checkpoint_signature(
        CP.model_copy(update={"signature_hex": "00" * 64}), registry
    )
    assert not verify_checkpoint_signature(CP, registry * 2)


def test_public_only_boundary() -> None:
    node = DAG.nodes[0]
    raw_ref = RawReference(
        sha256="a" * 64, byte_length=1, media_type="text/plain", storage_key="private/1"
    )
    private = EventEnvelope.model_validate(node.event.model_dump() | {"raw_ref": raw_ref})
    with pytest.raises(ValueError, match="private_event_envelope_forbidden"):
        _ = public_leaf_bytes(private, node.receipt)
    dag = DAG.model_copy(
        update={"nodes": (node.model_copy(update={"event": private}), *DAG.nodes[1:])}
    )
    with pytest.raises(ValidationError, match="private_event_envelope_forbidden"):
        _ = ScopeProof(scope=CP.header.scope, dag=dag, checkpoints=())


def test_reserved_domain_statement() -> None:
    with pytest.raises(ValidationError):
        _ = DomainStatement(kind="declare_child")


def test_snapshot_pin() -> None:
    h = "0x" + "ab" * 32
    pub = PackagePublication(tx_hash=h, log_index=0, block_number=1, block_hash=h, index=0)
    one = RegisteredCheckpoint(checkpoint=CP, publication=pub)
    two = one.model_copy(update={"publication": pub.model_copy(update={"index": 1})})
    snap = ChainSnapshot(
        domain=CP.header.domain, block_number=1, block_hash=h, registrations=(one, two)
    )
    pin = compute_snapshot_pin(snap)
    upper = "0x" + "AB" * 32
    upper_domain = CP.header.domain.model_copy(update={"registry_address": "0x" + "AB" * 20})
    upper_cp = CP.model_copy(
        update={"header": CP.header.model_copy(update={"domain": upper_domain})}
    )
    upper_one = one.model_copy(
        update={
            "publication": pub.model_copy(update={"tx_hash": upper, "block_hash": upper}),
            "checkpoint": upper_cp,
        }
    )
    equivalent = snap.model_copy(
        update={
            "block_hash": upper,
            "registrations": (two, upper_one),
            "domain": snap.domain.model_copy(update={"registry_address": "0x" + "AB" * 20}),
        }
    )
    assert verify_snapshot_pin(equivalent, pin)
    assert not verify_snapshot_pin(snap.model_copy(update={"block_hash": h[:-2] + "00"}), pin)


def test_statement_dispatch_requires_explicit_wire_kind() -> None:
    from verifiable_mas.core.models import StatementDisclosure

    for malformed in ("{}", '{"kind":"declare_child"}', '{"kind":"plugin","value":1.5}'):
        with pytest.raises(ValidationError):
            _ = StatementDisclosure.model_validate_json(
                '{"event_id":"e","opening_hex":"' + "a" * 64 + '","statement":' + malformed + "}"
            )


def test_locked_contract_defaults() -> None:
    from verifiable_mas.anchor.protocol import AnchorError, CheckpointPolicy
    from verifiable_mas.core.models import ExecutionPackage
    from verifiable_mas.verify.models import EvidenceBundle, VerifierPlugin, VerifierTrust

    scope = CP.header.scope
    trust = VerifierTrust(
        task=scope.task,
        context=scope.context,
        execution_id=scope.execution_id,
        root_scope_id=scope.scope_id,
        root_actor_id=scope.actor_id,
        registry=(ACTOR.registered,),
        domain=CP.header.domain,
    )
    assert trust.checkpoint_policy is CheckpointPolicy.PER_EVENT
    assert trust.expected_snapshot_pin is None
    package = ExecutionPackage(
        task=scope.task,
        context=scope.context,
        execution_id=scope.execution_id,
        root_scope_id=scope.scope_id,
        scopes=(ScopeProof(scope=scope, dag=DAG, checkpoints=(CP,)),),
    )
    bundle = EvidenceBundle(package=package)
    assert EvidenceBundle.model_validate_json(bundle.model_dump_json()) == bundle
    assert bundle.openings == () and bundle.external_observations == ()
    assert VerifierPlugin().claim_evaluators == ()
    assert AnchorError("missing", status="INSUFFICIENT").reason == "missing"
