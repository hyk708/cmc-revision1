from enum import StrEnum
from typing import Annotated, ClassVar, Final, Literal, Self, assert_never

from pydantic import BaseModel, ConfigDict, Field, JsonValue, TypeAdapter, model_validator

from .canonical import canonical_bytes

type Identifier = Annotated[
    str, Field(min_length=1, max_length=160, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
]
type Text = Annotated[str, Field(min_length=1, max_length=16384)]
type Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
type PositiveInt = Annotated[int, Field(gt=0)]
type NonNegativeInt = Annotated[int, Field(ge=0)]


class WireModel(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(
        frozen=True,
        strict=True,
        extra="forbid",
        validate_default=True,
    )


class ProtocolViolationError(ValueError):
    def __init__(self, field: str, reason: str) -> None:
        self.field: str = field
        self.reason: str = reason
        super().__init__(f"{field}: {reason}")


class RunContext(WireModel):
    run_id: Identifier
    policy_id: Identifier
    policy_version: PositiveInt
    contract_id: Literal["MAS-TRUTH-2026-09-30"] = "MAS-TRUTH-2026-09-30"
    schema_version: Annotated[int, Field(ge=1, le=1)] = 1
    rule_version: Literal["1"] = "1"


class CallContext(WireModel):
    context: RunContext
    call_id: Identifier
    attempt_id: Identifier
    logical_request_id: Identifier
    query_id: Identifier | None = None


class RawReference(WireModel):
    sha256: Digest
    byte_length: NonNegativeInt
    media_type: Text
    storage_key: Annotated[
        str, Field(min_length=1, max_length=1024, pattern=r"^[A-Za-z0-9][A-Za-z0-9_./-]*$")
    ]

    @model_validator(mode="after")
    def safe_storage_key(self) -> Self:
        if any(part in {"", ".", ".."} for part in self.storage_key.split("/")):
            raise ProtocolViolationError(field="storage_key", reason="must be a safe relative key")
        return self


class EventKind(StrEnum):
    SEND = "send"
    RECEIVE = "receive"
    PROCESS = "process"
    RETURN = "return"
    STATE = "state"
    DECISION = "decision"
    APPROVAL = "approval"
    CLOSURE = "closure"


class Representation(StrEnum):
    RAW = "raw"
    PARSED = "parsed"
    NORMALIZED = "normalized"
    RENDERED = "rendered"


class Outcome(StrEnum):
    SUCCESS = "success"
    FAILURE = "failure"
    PARTIAL = "partial"
    CANCELLED = "cancelled"
    UNKNOWN = "unknown"


class EventPurpose(StrEnum):
    TASK = "task"
    HEALTH = "health"
    WARMUP = "warmup"
    REPLAY = "replay"


class ObserverIdentity(WireModel):
    observer_id: Identifier
    actor_id: Identifier
    authenticated_subject: Identifier
    control_domain: Identifier
    observation_point: Identifier


class ObservationClosure(WireModel):
    context: RunContext
    observer_id: Identifier
    logical_request_id: Identifier
    event_count: NonNegativeInt
    last_sequence: NonNegativeInt
    complete: bool
    missing_sequences: tuple[PositiveInt, ...] = ()
    capture_errors: tuple[Text, ...] = ()

    @model_validator(mode="after")
    def coherent_completeness(self) -> Self:
        if self.complete and (self.missing_sequences or self.capture_errors):
            raise ProtocolViolationError(
                field="complete", reason="cannot hold with gaps or capture errors"
            )
        if self.event_count > self.last_sequence:
            raise ProtocolViolationError(field="event_count", reason="cannot exceed last_sequence")
        if self.complete and self.event_count != self.last_sequence:
            raise ProtocolViolationError(
                field="complete", reason="requires count equal to last sequence in this stream"
            )
        if len(set(self.missing_sequences)) != len(self.missing_sequences):
            raise ProtocolViolationError(field="missing_sequences", reason="must be unique")
        if any(sequence > self.last_sequence for sequence in self.missing_sequences):
            raise ProtocolViolationError(
                field="missing_sequences", reason="cannot exceed last_sequence"
            )
        return self


class PublicEvent(WireModel):
    projection_version: Annotated[int, Field(ge=1, le=1)] = 1
    context: RunContext
    event_id: Identifier
    call_id: Identifier
    attempt_id: Identifier
    logical_request_id: Identifier
    observer: ObserverIdentity
    sequence: PositiveInt
    kind: EventKind
    representation: Representation
    outcome: Outcome
    raw_commitment: Digest
    parent_event_ids: tuple[
        Identifier,
        ...,
    ] = ()
    query_id: Identifier | None = None
    closure: ObservationClosure | None = None
    purpose: EventPurpose = EventPurpose.TASK

    @model_validator(mode="after")
    def coherent_parents(self) -> Self:
        if self.event_id in self.parent_event_ids:
            raise ProtocolViolationError(
                field="parent_event_ids", reason="cannot include this occurrence"
            )
        if len(set(self.parent_event_ids)) != len(self.parent_event_ids):
            raise ProtocolViolationError(field="parent_event_ids", reason="must be unique")
        if any(not parent for parent in self.parent_event_ids):
            raise ProtocolViolationError(field="parent_event_ids", reason="must be nonempty")
        return self

    @model_validator(mode="after")
    def coherent_closure(self) -> Self:
        match self.kind:
            case EventKind.CLOSURE:
                if self.closure is None:
                    raise ProtocolViolationError(
                        field="closure", reason="is required for a closure event"
                    )
                if self.closure.context != self.context:
                    raise ProtocolViolationError(
                        field="closure.context", reason="must match enclosing event"
                    )
                if self.closure.observer_id != self.observer.observer_id:
                    raise ProtocolViolationError(
                        field="closure.observer_id", reason="must match observer"
                    )
                if self.closure.logical_request_id != self.logical_request_id:
                    raise ProtocolViolationError(
                        field="closure.logical_request_id", reason="must match request"
                    )
            case (
                EventKind.SEND
                | EventKind.RECEIVE
                | EventKind.PROCESS
                | EventKind.RETURN
                | EventKind.STATE
                | EventKind.DECISION
                | EventKind.APPROVAL
            ):
                if self.closure is not None:
                    raise ProtocolViolationError(
                        field="closure", reason="only belongs in closure events"
                    )
            case _:
                assert_never(self.kind)
        return self


class EventEnvelope(PublicEvent):
    raw_ref: RawReference


class SignedEvent(WireModel):
    event_id: Identifier
    observer_id: Identifier
    key_id: Identifier
    event_commitment: Digest
    signature: Text


class Verdict(StrEnum):
    VERIFIED = "VERIFIED"
    FALSIFIED = "FALSIFIED"
    INSUFFICIENT = "INSUFFICIENT"
    ERROR = "ERROR"


class EvidenceStatus(StrEnum):
    VALID = "valid"
    REJECTED = "rejected"
    INCOMPLETE = "incomplete"


MAX_NODES: Final = 10_000
MAX_EDGES: Final = 100_000
MAX_SCOPES: Final = 128


class DagViolationError(ValueError):
    code: str
    detail: str

    def __init__(self, code: str, detail: str) -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}")


class ClosureScope(WireModel):
    observer_id: Identifier
    logical_request_id: Identifier


class NodeLink(WireModel):
    event_id: Identifier
    node_hash: Digest


class NodeHeader(WireModel):
    event_id: Identifier
    event_commitment: Digest
    receipt_commitment: Digest
    parents: Annotated[tuple[NodeLink, ...], Field(max_length=MAX_NODES)]


class DagNode(WireModel):
    event: PublicEvent
    receipt: SignedEvent
    header: NodeHeader
    node_hash: Digest


class RootManifest(WireModel):
    context: RunContext
    node_count: Annotated[int, Field(ge=1, le=MAX_NODES)]
    tips: Annotated[tuple[NodeLink, ...], Field(min_length=1, max_length=MAX_NODES)]
    closure_event_ids: Annotated[tuple[Identifier, ...], Field(max_length=MAX_SCOPES)]


class DagBundle(WireModel):
    nodes: Annotated[tuple[DagNode, ...], Field(min_length=1, max_length=MAX_NODES)]
    manifest: RootManifest
    root_hash: Digest


class InclusionWitness(WireModel):
    target: NodeHeader
    path: Annotated[tuple[NodeHeader, ...], Field(max_length=MAX_NODES)]
    manifest: RootManifest


class TaskBinding(WireModel):
    task_id: Identifier
    plan_commitment: Digest
    conversation_commitment: Digest


class ExchangeStatement(WireModel):
    profile: Literal["method-exchange-v1"] = "method-exchange-v1"
    task_id: Identifier
    exchange_id: Identifier
    phase: Literal["request", "response"]
    direction: Literal["send", "receive"]
    sender_actor: Identifier
    receiver_actor: Identifier
    payload_commitment: Digest


class ExchangeDisclosure(WireModel):
    event_id: Identifier
    statement: ExchangeStatement
    opening_hex: Digest


class PackagePublication(WireModel):
    tx_hash: Annotated[str, Field(pattern=r"^0x[a-fA-F0-9]{64}$")]
    log_index: Annotated[int, Field(ge=0)]
    block_number: Annotated[int, Field(gt=0)]
    block_hash: Annotated[str, Field(pattern=r"^0x[a-fA-F0-9]{64}$")]
    index: Annotated[int, Field(ge=0, lt=2**256)]


class RegistryDomain(WireModel):
    chain_id: Annotated[int, Field(gt=0)]
    registry_address: Annotated[str, Field(pattern=r"^0x[a-fA-F0-9]{40}$")]
    code_hash: Digest


class ScopeDescriptor(WireModel):
    task: TaskBinding
    context: RunContext
    execution_id: Identifier
    actor_id: Identifier
    key_id: Identifier
    scope_id: Identifier
    operation: Annotated[str, Field(min_length=1, max_length=160)]
    role: Literal["execution", "invocation"]
    parent_scope_id: Identifier | None = None
    parent_declaration_digest: Digest | None = None
    previous_scope_id: Identifier | None = None

    @model_validator(mode="after")
    def parent_binding(self) -> Self:
        if self.role == "execution":
            if self.parent_scope_id is not None or self.parent_declaration_digest is not None:
                msg = "execution_root_has_parent"
                raise ValueError(msg)
        elif self.parent_scope_id is None or self.parent_declaration_digest is None:
            msg = "invocation_requires_parent"
            raise ValueError(msg)
        return self


class ExecutionOpen(WireModel):
    kind: Literal["execution_open"] = "execution_open"


class InvocationOpen(WireModel):
    kind: Literal["invocation_open"] = "invocation_open"


class ChildDeclaration(WireModel):
    kind: Literal["declare_child"] = "declare_child"
    child_actor_id: Identifier
    child_key_id: Identifier
    child_scope_id: Identifier
    operation: Annotated[str, Field(min_length=1, max_length=160)]
    previous_scope_id: Identifier | None = None


class ResultBinding(WireModel):
    kind: Literal["result"] = "result"
    scope_id: Identifier
    event_id: Identifier
    output_commitment: Digest
    status_code: Annotated[int, Field(ge=100, le=599)]
    media_type: Annotated[str, Field(min_length=1, max_length=256)]


class ScopeClosure(WireModel):
    actor_id: Identifier
    scope_id: Identifier
    checkpoint_digest: Digest


class ExecutionSeal(WireModel):
    kind: Literal["execution_seal"] = "execution_seal"
    closures: Annotated[tuple[ScopeClosure, ...], Field(max_length=1024)]
    result: ResultBinding


_DOMAIN_FIELDS: Final = TypeAdapter(dict[str, JsonValue])


class DomainStatement(WireModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="allow")
    kind: Identifier

    @model_validator(mode="before")
    @classmethod
    def json_fields(cls, data: object) -> object:
        return _DOMAIN_FIELDS.validate_python(data, strict=True)

    @model_validator(mode="after")
    def validate_domain_fields(self) -> Self:
        if self.kind in {
            "execution_open",
            "invocation_open",
            "declare_child",
            "result",
            "execution_seal",
        }:
            raise ValueError("reserved_statement_kind")
        _ = canonical_bytes(self)
        return self


type CoreStatement = Annotated[
    ExecutionOpen | InvocationOpen | ChildDeclaration | ResultBinding | ExecutionSeal,
    Field(discriminator="kind"),
]


type PublicStatement = CoreStatement | DomainStatement


class CheckpointHeader(WireModel):
    profile: Literal["method-checkpoint-v2"] = "method-checkpoint-v2"
    domain: RegistryDomain
    scope: ScopeDescriptor
    tree_size: Annotated[int, Field(ge=1, le=10000)]
    tree_root: Digest
    last_event_id: Identifier
    closed: bool
    statement: PublicStatement | None = None


class SignedCheckpoint(WireModel):
    header: CheckpointHeader
    signature_hex: Annotated[str, Field(pattern=r"^[a-f0-9]{128}$")]


class RegisteredCheckpoint(WireModel):
    checkpoint: SignedCheckpoint
    publication: PackagePublication


class ChainSnapshot(WireModel):
    domain: RegistryDomain
    block_number: Annotated[int, Field(ge=0)]
    block_hash: Annotated[str, Field(pattern=r"^0x[a-fA-F0-9]{64}$")]
    registrations: tuple[RegisteredCheckpoint, ...]
    ignored_registration_count: Annotated[int, Field(ge=0)] = 0


class StatementDisclosure(WireModel):
    event_id: Identifier
    statement: PublicStatement
    opening_hex: Digest


class ScopeProof(WireModel):
    scope: ScopeDescriptor
    dag: DagBundle
    checkpoints: Annotated[tuple[SignedCheckpoint, ...], Field(max_length=10000)]
    references: Annotated[tuple[PackagePublication, ...], Field(max_length=10000)] = ()
    statements: Annotated[tuple[StatementDisclosure, ...], Field(max_length=10000)] = ()
    exchanges: Annotated[tuple[ExchangeDisclosure, ...], Field(max_length=10000)] = ()

    @model_validator(mode="after")
    def public_events_only(self) -> Self:
        if any(type(node.event) is not PublicEvent for node in self.dag.nodes):
            msg = "private_event_envelope_forbidden"
            raise ValueError(msg)
        return self


class ExecutionPackage(WireModel):
    profile: Literal["method-package-v2"] = "method-package-v2"
    task: TaskBinding
    context: RunContext
    execution_id: Identifier
    root_scope_id: Identifier
    scopes: Annotated[tuple[ScopeProof, ...], Field(max_length=1024)]


class PublicIntegrityProof(WireModel):
    profile: Literal["method-public-proof-v2"] = "method-public-proof-v2"
    package_digest: Digest
    package: ExecutionPackage


class PrivateResponseReceipt(WireModel):
    profile: Literal["method-private-response-v2"] = "method-private-response-v2"
    task: TaskBinding
    execution_id: Identifier
    scope_id: Identifier
    proof_id: Digest
    result: ResultBinding
    opening_hex: Digest


class PrivateResponseObservation(WireModel):
    expected_scope_id: Identifier
    receipt: PrivateResponseReceipt
    body_base64: str
    status_code: Annotated[int, Field(ge=100, le=599)]
    media_type: Annotated[str, Field(min_length=1, max_length=256)]
