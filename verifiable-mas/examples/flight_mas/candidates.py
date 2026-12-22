import hmac
from typing import Annotated, Literal, Self

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from pydantic import Field, TypeAdapter, model_validator

from verifiable_mas.core import (
    DomainStatement,
    EventKind,
    RegisteredKey,
    Representation,
    RunContext,
    ScopeProof,
    StatementDisclosure,
    TaskBinding,
    Verdict,
    WireModel,
    canonical_bytes,
    canonical_json,
    event_digest,
)
from verifiable_mas.verify import AxisVerdict, VerifierTrust

type Identifier = Annotated[
    str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$", min_length=1, max_length=160)
]
type Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
type Boundary = Literal["tool_response", "peer_response"]
_IDS = TypeAdapter(Annotated[tuple[Identifier, ...], Field(max_length=10000)])


class CandidateProjectionConfig(WireModel):
    task: TaskBinding
    execution_id: Identifier
    receiver_actor: Identifier
    key_hex: Annotated[Digest, Field(repr=False)]

    def scope_bytes(self) -> bytes:
        return canonical_json(self.model_dump_json(exclude={"key_hex"}).encode())

    def projection_key_id(self) -> str:
        return hmac.digest(
            bytes.fromhex(self.key_hex),
            b"mas-candidate-projection-key-v1\0" + self.scope_bytes(),
            "sha256",
        ).hex()


def pseudonymize_candidate_ids(
    ids: tuple[str, ...], config: CandidateProjectionConfig
) -> tuple[str, ...]:
    checked = _IDS.validate_python(ids)
    if len(set(checked)) != len(checked):
        raise ValueError("duplicate_candidate_ids")
    scope = config.scope_bytes()
    prefix = b"mas-candidate-id-v1\0" + len(scope).to_bytes(8, "big") + scope
    key = bytes.fromhex(config.key_hex)
    return tuple(
        sorted(
            hmac.digest(key, prefix + len(raw).to_bytes(8, "big") + raw, "sha256").hex()
            for raw in (i.encode() for i in checked)
        )
    )


class CandidateObservation(WireModel):
    profile: Literal["candidate-set-observation-v1"] = "candidate-set-observation-v1"
    context: RunContext
    task: TaskBinding
    execution_id: Identifier
    invocation_id: Identifier
    query_id: Identifier
    source_id: Identifier
    observer_actor: Identifier
    key_id: Identifier
    peer_actor: Identifier
    receiver_actor: Identifier
    boundary: Boundary
    call_id: Identifier
    raw_commitment: Digest
    raw_event_id: Identifier | None = None
    witness_id: Digest | None = None
    projection_key_id: Digest
    candidate_ids: Annotated[tuple[Digest, ...], Field(max_length=10000)]
    candidate_count: Annotated[int, Field(ge=0, le=10000)]
    status: Literal["success", "failure", "partial"]
    query_complete: bool
    upstream_complete: bool

    @model_validator(mode="after")
    def coherent(self) -> Self:
        peer = self.boundary == "peer_response"
        if (
            self.candidate_ids != tuple(sorted(set(self.candidate_ids)))
            or self.candidate_count != len(self.candidate_ids)
            or peer != (self.raw_event_id is not None)
            or peer == (self.witness_id is not None)
            or (peer and self.receiver_actor != self.observer_actor)
            or (self.status == "success" and not self.query_complete)
            or (self.status == "failure" and self.query_complete)
            or (self.upstream_complete and self.status != "success")
        ):
            raise ValueError("incoherent candidate observation")
        return self


class SignedCandidateObservation(WireModel):
    observation: CandidateObservation
    signature_hex: Annotated[str, Field(pattern=r"^[a-f0-9]{128}$")]


class CandidateStatement(WireModel):
    kind: Literal["candidate_set"] = "candidate_set"
    receipt: SignedCandidateObservation


def sign_candidate_observation(
    observation: CandidateObservation, key: Ed25519PrivateKey
) -> SignedCandidateObservation:
    observation = CandidateObservation.model_validate_json(
        observation.model_dump_json(warnings="error")
    )
    signature = key.sign(b"mas-candidate-set-observation-v1\0" + canonical_bytes(observation))
    return SignedCandidateObservation(observation=observation, signature_hex=signature.hex())


def authentic(
    actor: str, key_id: str, registry: tuple[RegisteredKey, ...], signature: str, message: bytes
) -> bool:
    keys = [k for k in registry if k.observer.actor_id == actor and k.key_id == key_id]
    if len(keys) != 1:
        return False
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(keys[0].public_key_hex)).verify(
            bytes.fromhex(signature), message
        )
    except (ValueError, InvalidSignature):
        return False
    return True


def verify_candidate_observation(
    receipt: SignedCandidateObservation,
    registry: tuple[RegisteredKey, ...],
    *,
    expected_observer: str,
    expected_boundary: Boundary,
) -> bool:
    try:
        receipt = SignedCandidateObservation.model_validate_json(
            receipt.model_dump_json(warnings="error")
        )
    except ValueError:
        return False
    obs = receipt.observation
    return (
        obs.observer_actor == expected_observer
        and obs.boundary == expected_boundary
        and authentic(
            expected_observer,
            obs.key_id,
            registry,
            receipt.signature_hex,
            b"mas-candidate-set-observation-v1\0" + canonical_bytes(obs),
        )
    )


def candidate_statements(
    proof: ScopeProof,
) -> list[tuple[StatementDisclosure, SignedCandidateObservation]]:
    return [
        (d, CandidateStatement.model_validate_json(d.statement.model_dump_json()).receipt)
        for d in proof.statements
        if isinstance(d.statement, DomainStatement) and d.statement.kind == "candidate_set"
    ]


class CandidateSetStatementValidator:
    kind: str = "candidate_set"

    def validate(
        self, scope_proof: ScopeProof, disclosure: StatementDisclosure, trust: VerifierTrust
    ) -> AxisVerdict | None:
        scope = scope_proof.scope
        try:
            items = candidate_statements(scope_proof)
            receipt = CandidateStatement.model_validate_json(
                disclosure.statement.model_dump_json()
            ).receipt
        except ValueError:
            return AxisVerdict(status=Verdict.FALSIFIED, reason="malformed_candidate_statement")
        obs = receipt.observation
        tool = obs.boundary == "tool_response"
        actor = "source" if tool else "orchestrator"
        expected_scope = "lookup" if tool else trust.root_scope_id
        keys = [
            (r.observation.boundary, r.observation.invocation_id, r.observation.query_id)
            for _, r in items
        ]
        if len(keys) != len(set(keys)):
            return AxisVerdict(status=Verdict.FALSIFIED, reason="duplicate_candidate_statement")
        if (
            scope.scope_id != expected_scope
            or scope.parent_scope_id != ("search" if tool else None)
            or scope.actor_id != actor
            or obs.key_id != scope.key_id
            or obs.context != trust.context
            or scope.context != obs.context
            or obs.task != trust.task
            or scope.task != obs.task
            or obs.execution_id != trust.execution_id
            or scope.execution_id != obs.execution_id
            or obs.receiver_actor != "orchestrator"
            or obs.peer_actor != "search"
            or obs.call_id != ("lookup" if tool else "search")
            or obs.invocation_id != "search"
            or obs.query_id != "ICN-TAK"
            or obs.source_id != trust.claim_context.get("source_id")
            or obs.projection_key_id != trust.claim_context.get("projection_key_id")
            or not verify_candidate_observation(
                receipt, trust.registry, expected_observer=actor, expected_boundary=obs.boundary
            )
        ):
            return AxisVerdict(
                status=Verdict.FALSIFIED, reason="candidate_scope_or_signature_mismatch"
            )
        events = {n.event.event_id: n.event for n in scope_proof.dag.nodes}
        event = events.get(disclosure.event_id)
        raw = [
            e
            for e in events.values()
            if e.kind == (EventKind.RETURN if tool else EventKind.RECEIVE)
            and e.representation == Representation.RAW
            and e.raw_commitment == obs.raw_commitment
            and (event_digest(e) == obs.witness_id if tool else e.event_id == obs.raw_event_id)
        ]
        if len(raw) != 1 or event is None or raw[0].sequence >= event.sequence:
            return AxisVerdict(
                status=Verdict.FALSIFIED, reason="candidate_reference_or_order_mismatch"
            )
        if not tool and not any(
            x.statement.exchange_id == "search"
            and x.statement.phase == "response"
            and x.statement.direction == "receive"
            and x.statement.sender_actor == "search"
            and x.statement.receiver_actor == actor
            and x.statement.payload_commitment == obs.raw_commitment
            and x.event_id in events
            and raw[0].sequence < events[x.event_id].sequence < event.sequence
            for x in scope_proof.exchanges
        ):
            return AxisVerdict(
                status=Verdict.FALSIFIED, reason="candidate_response_exchange_mismatch"
            )
        return None
