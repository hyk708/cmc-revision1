from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from hashlib import sha256
from threading import RLock
from typing import Literal, Protocol

from verifiable_mas.anchor.protocol import AnchorBackend, CheckpointPolicy
from verifiable_mas.core import (
    CheckpointHeader,
    ChildDeclaration,
    DomainStatement,
    EventKind,
    EventSigningKey,
    ExchangeDisclosure,
    ExchangeStatement,
    ExecutionOpen,
    ExecutionSeal,
    InvocationOpen,
    ObservationClosure,
    Outcome,
    PackagePublication,
    PrivateResponseReceipt,
    PublicEvent,
    PublicStatement,
    RegisteredKey,
    Representation,
    ResultBinding,
    RunContext,
    ScopeClosure,
    ScopeDescriptor,
    ScopeProof,
    SignedCheckpoint,
    SignedEvent,
    StatementDisclosure,
    TaskBinding,
    build_dag,
    canonical_bytes,
    checkpoint_digest,
    commit_bytes,
    public_leaf_bytes,
    sign_checkpoint,
    tree_root,
)
from verifiable_mas.core.models import MAX_EDGES, MAX_NODES

from .store import WitnessStore


@dataclass(frozen=True, slots=True)
class RecordedEvent:
    event: PublicEvent
    receipt: SignedEvent
    checkpoint: SignedCheckpoint | None


@dataclass(frozen=True, slots=True)
class ChildDeclarationResult:
    statement: ChildDeclaration
    record: RecordedEvent
    declaration_digest: str


class ObservationSink(Protocol):
    def on_event_recorded(
        self, scope: ScopeDescriptor, record: RecordedEvent, *, traceparent: str | None = None
    ) -> None: ...


class ScopeRecorder:
    def __init__(
        self,
        signing_key: EventSigningKey,
        witness_store: WitnessStore,
        anchor_backend: AnchorBackend,
        *,
        policy: CheckpointPolicy = CheckpointPolicy.PER_EVENT,
        sinks: Sequence[ObservationSink] = (),
    ) -> None:
        self.signing_key: EventSigningKey = signing_key
        self.witness_store: WitnessStore = witness_store
        self.anchor_backend: AnchorBackend = anchor_backend
        self.policy: CheckpointPolicy = CheckpointPolicy(policy)
        self.sinks: tuple[ObservationSink, ...] = tuple(sinks)
        self.registered_key: RegisteredKey = RegisteredKey(
            observer=signing_key.observer,
            key_id=signing_key.key_id,
            public_key_hex=signing_key.private_key.public_key().public_bytes_raw().hex(),
        )

    def open_execution(
        self,
        task: TaskBinding,
        context: RunContext,
        execution_id: str,
        scope_id: str,
        operation: str,
        *,
        traceparent: str | None = None,
        logical_request_id: str | None = None,
    ) -> ScopeSession:
        scope = ScopeDescriptor(
            task=task,
            context=context,
            execution_id=execution_id,
            scope_id=scope_id,
            operation=operation,
            actor_id=self.signing_key.observer.actor_id,
            key_id=self.signing_key.key_id,
            role="execution",
        )
        return ScopeSession(self, scope, traceparent, logical_request_id)

    def open_invocation(
        self,
        task: TaskBinding,
        context: RunContext,
        execution_id: str,
        scope_id: str,
        operation: str,
        *,
        parent_scope_id: str,
        parent_declaration_digest: str,
        previous_scope_id: str | None = None,
        traceparent: str | None = None,
        logical_request_id: str | None = None,
    ) -> ScopeSession:
        scope = ScopeDescriptor(
            task=task,
            context=context,
            execution_id=execution_id,
            scope_id=scope_id,
            operation=operation,
            actor_id=self.signing_key.observer.actor_id,
            key_id=self.signing_key.key_id,
            role="invocation",
            parent_scope_id=parent_scope_id,
            parent_declaration_digest=parent_declaration_digest,
            previous_scope_id=previous_scope_id,
        )
        return ScopeSession(self, scope, traceparent, logical_request_id)


class ScopeSession:
    def __init__(
        self,
        recorder: ScopeRecorder,
        scope: ScopeDescriptor,
        traceparent: str | None,
        logical_request_id: str | None,
    ) -> None:
        self.scope: ScopeDescriptor = scope
        self.recorder: ScopeRecorder = recorder
        self.traceparent: str | None = traceparent
        self._logical_id: str = scope.scope_id if logical_request_id is None else logical_request_id
        self._lock: RLock = RLock()
        self._events: dict[str, RecordedEvent] = {}
        self._leaves: list[bytes] = []
        self._tips: set[str] = set()
        self._edges: int = 0
        self._publications: list[PackagePublication] = []
        self._statements: list[StatementDisclosure] = []
        self._exchanges: list[ExchangeDisclosure] = []
        self._closed: bool = False
        self._failed: bool = False
        opening = ExecutionOpen() if scope.role == "execution" else InvocationOpen()
        _ = self._statement(opening)

    def _statement(
        self, statement: PublicStatement, *, traceparent: str | None = None
    ) -> RecordedEvent:
        return self.record_event(
            EventKind.STATE,
            canonical_bytes(statement),
            statement=statement,
            traceparent=traceparent,
        )

    def record_event(
        self,
        kind: EventKind,
        raw_bytes: bytes,
        *,
        representation: Representation | None = None,
        outcome: Outcome = Outcome.SUCCESS,
        call_id: str | None = None,
        attempt_id: str | None = None,
        logical_request_id: str | None = None,
        predecessors: Sequence[str] | None = None,
        statement: PublicStatement | None = None,
        exchange: ExchangeStatement | None = None,
        opening: bytes | None = None,
        traceparent: str | None = None,
    ) -> RecordedEvent:
        if kind == EventKind.CLOSURE:
            raise ValueError("use close_scope for closure events")
        if logical_request_id is not None and logical_request_id != self._logical_id:
            raise ValueError("logical_request_id must match the scope stream")
        if statement is not None and exchange is not None:
            raise ValueError("an event can disclose only one statement")
        if isinstance(statement, DomainStatement):
            statement = statement.model_copy(deep=True)
        disclosed = statement if statement is not None else exchange
        if disclosed is not None and raw_bytes != canonical_bytes(disclosed):
            raise ValueError("event bytes must match the canonical statement")
        if representation is None:
            representation = Representation.RAW if disclosed is None else Representation.NORMALIZED
        if disclosed is not None and representation != Representation.NORMALIZED:
            raise ValueError("statement events require normalized representation")
        if statement is not None and kind != EventKind.STATE:
            raise ValueError("public statements require state events")
        if exchange is not None and kind.value != exchange.direction:
            raise ValueError("exchange event kind must match direction")
        with self._lock:
            return self._append(
                kind,
                raw_bytes,
                representation=representation,
                outcome=outcome,
                call_id=call_id,
                attempt_id=attempt_id,
                predecessors=predecessors,
                statement=statement,
                exchange=exchange,
                opening=opening,
                traceparent=traceparent,
            )

    def _append(
        self,
        kind: EventKind,
        raw: bytes,
        *,
        representation: Representation = Representation.RAW,
        outcome: Outcome = Outcome.SUCCESS,
        call_id: str | None = None,
        attempt_id: str | None = None,
        predecessors: Sequence[str] | None = None,
        statement: PublicStatement | None = None,
        exchange: ExchangeStatement | None = None,
        opening: bytes | None = None,
        traceparent: str | None = None,
        closure: ObservationClosure | None = None,
    ) -> RecordedEvent:
        if self._closed or self._failed:
            raise RuntimeError("scope closed or publication incomplete")
        sequence = len(self._events) + 1
        parents = tuple(predecessors) if predecessors is not None else tuple(sorted(self._tips))
        if not self._events.keys() >= set(parents):
            raise ValueError("unknown predecessor")
        if sequence > MAX_NODES or (sequence == MAX_NODES and closure is None):
            raise ValueError("scope node limit")
        remaining_tips = self._tips.difference(parents)
        edges = self._edges + len(parents)
        if edges + (len(remaining_tips) + 1 if closure is None else 0) > MAX_EDGES:
            raise ValueError("scope edge limit")
        scope_id = self.scope.scope_id
        event_id = f"{sha256(scope_id.encode()).hexdigest()}-{sequence:05d}"
        binding = commit_bytes(raw, opening=opening)
        key = self.recorder.signing_key
        event = PublicEvent(
            context=self.scope.context,
            event_id=event_id,
            sequence=sequence,
            call_id=scope_id if call_id is None else call_id,
            attempt_id="1" if attempt_id is None else attempt_id,
            logical_request_id=self._logical_id,
            observer=key.observer,
            kind=kind,
            representation=representation,
            outcome=outcome,
            raw_commitment=binding.commitment,
            parent_event_ids=parents,
            closure=closure,
        )
        receipt = key.sign_event(event)
        leaf = public_leaf_bytes(event, receipt)
        policy = self.recorder.policy
        anchor = (
            closure is not None
            or policy == CheckpointPolicy.PER_EVENT
            or (
                policy == CheckpointPolicy.TRANSITION
                and (statement is not None or exchange is not None)
            )
        )
        cp = None
        if anchor:
            cp = sign_checkpoint(
                CheckpointHeader(
                    domain=self.recorder.anchor_backend.domain,
                    scope=self.scope,
                    tree_size=sequence,
                    tree_root=tree_root((*self._leaves, leaf)),
                    last_event_id=event_id,
                    closed=closure is not None,
                    statement=statement,
                ),
                key.private_key,
            )
        witness = self.recorder.witness_store.record_private(
            scope_id, event_id, raw, opening=binding.opening
        )
        if cp is not None:
            self._failed = True
            registration = self.recorder.anchor_backend.publish_checkpoint(cp)
            if registration.checkpoint != cp:
                raise RuntimeError("anchor returned a different checkpoint")
            self._publications.append(registration.publication)
            self._failed = False
        record = RecordedEvent(event, receipt, cp)
        self._events[event_id] = record
        self._leaves.append(leaf)
        self._edges = edges
        self._tips = remaining_tips | {event_id}
        self._closed = closure is not None
        if statement is not None:
            self._statements.append(
                StatementDisclosure(
                    event_id=event_id, statement=statement, opening_hex=witness.opening.hex()
                )
            )
        if exchange is not None:
            self._exchanges.append(
                ExchangeDisclosure(
                    event_id=event_id, statement=exchange, opening_hex=witness.opening.hex()
                )
            )
        for sink in self.recorder.sinks:
            try:
                sink.on_event_recorded(
                    self.scope,
                    self._export_record(record),
                    traceparent=self.traceparent if traceparent is None else traceparent,
                )
            except Exception:
                logging.getLogger(__name__).exception(
                    "Observation sink failed for event %s", event_id
                )
        return self._export_record(record)

    @staticmethod
    def _export_record(record: RecordedEvent) -> RecordedEvent:
        cp = record.checkpoint
        if cp is not None and isinstance(cp.header.statement, DomainStatement):
            return RecordedEvent(record.event, record.receipt, cp.model_copy(deep=True))
        return record

    def declare_child(
        self,
        child_actor_id: str,
        child_key_id: str,
        child_scope_id: str,
        operation: str,
        *,
        previous_scope_id: str | None = None,
        traceparent: str | None = None,
    ) -> ChildDeclarationResult:
        declaration = ChildDeclaration(
            child_actor_id=child_actor_id,
            child_key_id=child_key_id,
            child_scope_id=child_scope_id,
            operation=operation,
            previous_scope_id=previous_scope_id,
        )
        record = self._statement(declaration, traceparent=traceparent)
        digest = (
            checkpoint_digest(record.checkpoint)
            if record.checkpoint
            else record.receipt.event_commitment
        )
        return ChildDeclarationResult(declaration, record, digest)

    def record_exchange(
        self,
        exchange_id: str,
        phase: Literal["request", "response"],
        direction: Literal["send", "receive"],
        peer_actor: str,
        raw_bytes: bytes,
        *,
        opening: bytes | None = None,
        traceparent: str | None = None,
    ) -> RecordedEvent:
        """Record private payload bytes and separately disclose the signed exchange statement."""
        binding = commit_bytes(raw_bytes, opening=opening)
        actor = self.scope.actor_id
        statement = ExchangeStatement(
            task_id=self.scope.task.task_id,
            exchange_id=exchange_id,
            phase=phase,
            direction=direction,
            sender_actor=actor if direction == "send" else peer_actor,
            receiver_actor=peer_actor if direction == "send" else actor,
            payload_commitment=binding.commitment,
        )
        kind = EventKind(direction)
        with self._lock:
            payload = self.record_event(
                kind, raw_bytes, opening=binding.opening, traceparent=traceparent
            )
            _ = self.record_event(
                kind, canonical_bytes(statement), exchange=statement, traceparent=traceparent
            )
            return payload

    def _validate_result(self, binding: ResultBinding) -> None:
        record = self._events.get(binding.event_id)
        if (
            binding.scope_id != self.scope.scope_id
            or record is None
            or binding.output_commitment != record.event.raw_commitment
        ):
            raise ValueError("result binding does not match a recorded event")

    def seal_and_close(
        self, result_binding: ResultBinding, closures: Sequence[ScopeClosure]
    ) -> ScopeProof:
        with self._lock, self.recorder.witness_store.closure_guard():
            if self.scope.role != "execution":
                raise ValueError("only an execution can seal its selected result")
            if result_binding.scope_id == self.scope.scope_id:
                self._validate_result(result_binding)
            elif result_binding.scope_id not in {closure.scope_id for closure in closures}:
                raise ValueError("selected result scope absent from closures")
            seal = ExecutionSeal(result=result_binding, closures=tuple(closures))
            if self._closed:
                if not self._statements or self._statements[-1].statement != seal:
                    raise RuntimeError("scope already closed with different statements")
            else:
                _ = self._statement(seal)
                self._close()
            return self.build_scope_proof()

    def _close(self) -> None:
        count = len(self._events)
        closure = ObservationClosure(
            context=self.scope.context,
            observer_id=self.recorder.signing_key.observer.observer_id,
            logical_request_id=self._logical_id,
            event_count=count,
            last_sequence=count,
            complete=True,
        )
        _ = self._append(EventKind.CLOSURE, canonical_bytes(closure), closure=closure)

    def close_scope(self) -> ScopeProof:
        with self._lock, self.recorder.witness_store.closure_guard():
            if not self._closed:
                self._close()
            return self.build_scope_proof()

    def build_scope_proof(self) -> ScopeProof:
        with self._lock:
            dag = build_dag(
                tuple((r.event, r.receipt) for r in self._events.values()),
                self.scope.context,
                (self.recorder.registered_key,),
            )
            return ScopeProof(
                scope=self.scope,
                dag=dag,
                checkpoints=tuple(
                    cp
                    for r in self._events.values()
                    if (cp := self._export_record(r).checkpoint) is not None
                ),
                references=tuple(self._publications),
                statements=tuple(
                    d.model_copy(deep=True) if isinstance(d.statement, DomainStatement) else d
                    for d in self._statements
                ),
                exchanges=tuple(self._exchanges),
            )

    def build_private_response_receipt(
        self, event_id: str, result_binding: ResultBinding, proof_id: str
    ) -> PrivateResponseReceipt:
        with self._lock:
            self._validate_result(result_binding)
            if event_id != result_binding.event_id:
                raise ValueError("receipt event must match result binding")
            opening = self.recorder.witness_store.get_opening(self.scope.scope_id, event_id)
            return PrivateResponseReceipt(
                task=self.scope.task,
                execution_id=self.scope.execution_id,
                scope_id=self.scope.scope_id,
                proof_id=proof_id,
                result=result_binding,
                opening_hex=opening.opening_hex,
            )
