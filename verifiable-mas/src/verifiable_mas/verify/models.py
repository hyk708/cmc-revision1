from collections.abc import Mapping
from dataclasses import dataclass
from typing import Annotated, Protocol

from pydantic import Field, JsonValue

from verifiable_mas.anchor.protocol import CheckpointPolicy
from verifiable_mas.core.models import (
    ChainSnapshot,
    Digest,
    ExecutionPackage,
    Identifier,
    PrivateResponseObservation,
    RegistryDomain,
    RunContext,
    ScopeProof,
    StatementDisclosure,
    TaskBinding,
    Verdict,
    WireModel,
)
from verifiable_mas.core.signatures import RegisteredKey


class VerifierTrust(WireModel):
    task: TaskBinding
    context: RunContext
    execution_id: Identifier
    root_scope_id: Identifier
    root_actor_id: Identifier
    registry: tuple[RegisteredKey, ...]
    domain: RegistryDomain
    checkpoint_policy: CheckpointPolicy = CheckpointPolicy.PER_EVENT
    expected_snapshot_pin: Digest | None = None
    claim_context: dict[str, JsonValue] = Field(default_factory=dict)


class ExternalObservation(WireModel):
    observer_id: Identifier
    key_id: Identifier
    kind: Identifier
    payload: dict[str, JsonValue]
    signature_hex: Annotated[str, Field(pattern=r"^[a-f0-9]{128}$")]


class EventOpening(WireModel):
    scope_id: Identifier
    event_id: Identifier
    opening_hex: Digest
    raw_base64: str


class OpenedPayload(WireModel):
    scope_id: Identifier
    event_id: Identifier
    commitment: Digest
    raw_bytes: bytes


class EvidenceBundle(WireModel):
    package: ExecutionPackage
    snapshot: ChainSnapshot | None = None
    response_observation: PrivateResponseObservation | None = None
    openings: tuple[EventOpening, ...] = ()
    external_observations: tuple[ExternalObservation, ...] = ()


class AxisVerdict(WireModel):
    status: Verdict
    reason: str
    checks: tuple[str, ...] = ()
    details: dict[str, JsonValue] = Field(default_factory=dict)


class TriAxisReport(WireModel):
    v_claim: AxisVerdict
    v_hist: AxisVerdict
    v_bind: AxisVerdict


class StatementValidator(Protocol):
    kind: str

    def validate(
        self, scope_proof: ScopeProof, disclosure: StatementDisclosure, trust: VerifierTrust
    ) -> AxisVerdict | None: ...


class ClaimEvaluator(Protocol):
    name: str

    def evaluate(
        self, bundle: EvidenceBundle, trust: VerifierTrust, openings: Mapping[str, OpenedPayload]
    ) -> AxisVerdict: ...


@dataclass(frozen=True, slots=True)
class VerifierPlugin:
    statement_validators: tuple[StatementValidator, ...] = ()
    claim_evaluators: tuple[ClaimEvaluator, ...] = ()
