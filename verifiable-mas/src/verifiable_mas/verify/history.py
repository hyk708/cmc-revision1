from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from itertools import pairwise
from types import MappingProxyType
from typing import Final

from verifiable_mas.anchor.protocol import CheckpointPolicy
from verifiable_mas.anchor.snapshot import verify_snapshot_pin
from verifiable_mas.core import (
    ChainSnapshot,
    ChildDeclaration,
    DagViolationError,
    DomainStatement,
    EventKind,
    ExchangeStatement,
    ExecutionOpen,
    ExecutionPackage,
    ExecutionSeal,
    InvocationOpen,
    PublicEvent,
    RegisteredCheckpoint,
    Representation,
    ResultBinding,
    ScopeProof,
    SignedCheckpoint,
    Verdict,
    canonical_bytes,
    checkpoint_digest,
    consistency_proof,
    event_digest,
    public_leaf_bytes,
    statement_bytes,
    tree_root,
    verify_checkpoint_signature,
    verify_consistency,
    verify_dag,
    verify_opening,
    verify_receipt,
)

from .models import AxisVerdict, StatementValidator, VerifierTrust

_NO_VALIDATORS: Final[Mapping[str, StatementValidator]] = MappingProxyType({})


class _Invalid(Exception):
    def __init__(self, reason: str, status: Verdict = Verdict.FALSIFIED) -> None:
        self.verdict: AxisVerdict = AxisVerdict(status=status, reason=reason)
        super().__init__(reason)


type Anchors = dict[int, RegisteredCheckpoint]
type Position = tuple[int, int]


def _position(record: RegisteredCheckpoint) -> Position:
    return record.publication.block_number, record.publication.log_index


def _registrations(snapshot: ChainSnapshot, trust: VerifierTrust) -> dict[str, Anchors]:
    registered: dict[str, Anchors] = defaultdict(dict)
    for record in snapshot.registrations:
        cp = record.checkpoint
        header = cp.header
        scope = header.scope
        if (
            header.domain != trust.domain
            or scope.task != trust.task
            or scope.context != trust.context
            or scope.execution_id != trust.execution_id
            or not verify_checkpoint_signature(cp, trust.registry)
        ):
            continue
        if record.publication.block_number > snapshot.block_number:
            raise _Invalid("registration_outside_snapshot", Verdict.ERROR)
        anchors = registered[scope.scope_id]
        previous = anchors.get(header.tree_size)
        if previous is not None and previous.checkpoint != cp:
            raise _Invalid("checkpoint_equivocation")
        if previous is None or _position(record) < _position(previous):
            anchors[header.tree_size] = record
    for anchors in registered.values():
        ordered = [anchors[size] for size in sorted(anchors)]
        for left, right in pairwise(ordered):
            if left.checkpoint.header.scope != right.checkpoint.header.scope:
                raise _Invalid("scope_metadata_equivocation")
            if left.checkpoint.header.closed:
                raise _Invalid("post_closure_append")
            if _position(left) >= _position(right):
                raise _Invalid("checkpoint_registration_order_mismatch")
    return registered


@dataclass
class _Scope:
    proof: ScopeProof
    anchors: Anchors
    checkpoints: dict[int, SignedCheckpoint]
    events: dict[str, PublicEvent]
    leaves: tuple[bytes, ...]
    missing: str | None

    def position(self, event_id: str) -> Position:
        return _position(self.anchors[self.events[event_id].sequence])


def _authenticate(proof: ScopeProof, anchors: Anchors, trust: VerifierTrust) -> _Scope:
    scope = proof.scope
    if (
        scope.task != trust.task
        or scope.context != trust.context
        or scope.execution_id != trust.execution_id
    ):
        raise _Invalid("scope_descriptor_mismatch")
    by_size = {size: record.checkpoint for size, record in anchors.items()}
    for cp in proof.checkpoints:
        header = cp.header
        if header.domain != trust.domain or header.scope != scope:
            raise _Invalid("checkpoint_domain_or_scope_mismatch")
        previous = by_size.get(header.tree_size)
        if previous == cp:
            continue
        if not verify_checkpoint_signature(cp, trust.registry):
            raise _Invalid("invalid_checkpoint_signature")
        if previous is not None:
            raise _Invalid("checkpoint_equivocation")
        by_size[header.tree_size] = cp

    nodes = sorted(proof.dag.nodes, key=lambda n: n.event.sequence)
    events = {n.event.event_id: n.event for n in nodes}
    if len(events) != len(nodes) or len({n.event.sequence for n in nodes}) != len(nodes):
        raise _Invalid("duplicate_event_identity_or_sequence")
    contiguous = next((i for i, n in enumerate(nodes) if n.event.sequence != i + 1), len(nodes))
    leaves = tuple(public_leaf_bytes(n.event, n.receipt) for n in nodes[:contiguous])
    for size, cp in by_size.items():
        header = cp.header
        if header.scope != scope:
            raise _Invalid("scope_descriptor_mismatch")
        if size <= contiguous:
            event = nodes[size - 1].event
            if (
                tree_root(leaves[:size]) != header.tree_root
                or event.event_id != header.last_event_id
            ):
                raise _Invalid("prefix_root_mismatch")
            if header.closed != (event.kind == EventKind.CLOSURE):
                raise _Invalid("checkpoint_closure_mismatch")
    for node in nodes:
        if (
            node.event.call_id != scope.scope_id
            or node.event.observer.actor_id != scope.actor_id
            or node.receipt.key_id != scope.key_id
        ):
            raise _Invalid("event_scope_identity_mismatch")

    missing = None
    if (
        contiguous != len(nodes)
        or proof.dag.manifest.node_count > len(nodes)
        or max(by_size, default=0) > len(nodes)
    ):
        missing = "missing_dag_evidence"
        if any(
            not verify_receipt(n.event, n.receipt, trust.registry, scope.context) for n in nodes
        ):
            raise _Invalid("invalid_event_signature")
    else:
        try:
            verify_dag(proof.dag, trust.context, trust.registry)
        except DagViolationError as exc:
            raise _Invalid(exc.code) from exc
        if len({(n.event.observer.observer_id, n.event.logical_request_id) for n in nodes}) != 1:
            raise _Invalid("mixed_scope_event_streams")
        if not nodes or nodes[-1].event.kind != EventKind.CLOSURE:
            missing = "missing_scope_closure"
    return _Scope(proof, anchors, by_size, events, leaves, missing)


def _boundaries(scope: _Scope, policy: CheckpointPolicy) -> None:
    size = len(scope.leaves)
    required = {size}
    if policy == CheckpointPolicy.PER_EVENT:
        required.update(range(1, size + 1))
    elif policy == CheckpointPolicy.TRANSITION:
        required.add(1)
        for disclosure in (*scope.proof.statements, *scope.proof.exchanges):
            event = scope.events.get(disclosure.event_id)
            if event is None:
                raise _Invalid("unexpected_disclosure")
            required.add(event.sequence)
        required.update(n for n, cp in scope.checkpoints.items() if cp.header.statement is not None)
    if required - scope.anchors.keys():
        raise _Invalid("missing_checkpoint", Verdict.INSUFFICIENT)
    supplied = {cp.header.tree_size for cp in scope.proof.checkpoints}
    if scope.anchors.keys() - supplied:
        raise _Invalid("missing_registered_checkpoint", Verdict.INSUFFICIENT)
    if policy == CheckpointPolicy.TRANSITION:
        for old, new in pairwise(sorted(scope.anchors)):
            proof = consistency_proof(scope.leaves[:new], old)
            if not verify_consistency(
                old,
                new,
                scope.anchors[old].checkpoint.header.tree_root,
                scope.anchors[new].checkpoint.header.tree_root,
                proof,
            ):
                raise _Invalid("prefix_consistency_mismatch")


def _statements(
    scope: _Scope, trust: VerifierTrust, validators: Mapping[str, StatementValidator]
) -> None:
    proof = scope.proof
    disclosures = {d.event_id: d for d in proof.statements}
    if len(disclosures) != len(proof.statements):
        raise _Invalid("duplicate_statement_disclosure")
    for cp in scope.checkpoints.values():
        header = cp.header
        statement = header.statement
        if isinstance(statement, DomainStatement) and statement.kind not in validators:
            raise _Invalid("unregistered_statement_kind", Verdict.INSUFFICIENT)
        d = disclosures.get(header.last_event_id)
        if statement is not None and d is None:
            raise _Invalid("missing_statement_disclosure", Verdict.INSUFFICIENT)
        if d is not None and d.statement != statement:
            raise _Invalid("statement_event_mismatch")
    for event in scope.events.values():
        if (
            event.kind == EventKind.STATE
            and event.representation == Representation.NORMALIZED
            and event.sequence not in scope.checkpoints
            and event.event_id not in disclosures
        ):
            raise _Invalid("missing_statement_disclosure", Verdict.INSUFFICIENT)
    for d in proof.statements:
        event = scope.events.get(d.event_id)
        if (
            event is None
            or event.kind != EventKind.STATE
            or event.representation != Representation.NORMALIZED
        ):
            raise _Invalid("statement_event_mismatch")
        statement = d.statement
        if not verify_opening(
            event.raw_commitment, statement_bytes(statement), bytes.fromhex(d.opening_hex)
        ):
            raise _Invalid("statement_opening_mismatch")
        if isinstance(statement, ResultBinding):
            result = scope.events.get(statement.event_id)
            if result is None:
                raise _Invalid("missing_result_event", Verdict.INSUFFICIENT)
            if (
                statement.scope_id != proof.scope.scope_id
                or result.kind != EventKind.SEND
                or result.representation != Representation.RAW
                or result.sequence >= event.sequence
                or result.raw_commitment != statement.output_commitment
            ):
                raise _Invalid("result_event_mismatch")
        if isinstance(statement, DomainStatement):
            validator = validators.get(statement.kind)
            if validator is None:
                raise _Invalid("unregistered_statement_kind", Verdict.INSUFFICIENT)
            try:
                verdict = validator.validate(proof, d, trust)
            except Exception as exc:
                raise _Invalid("statement_validator_error", Verdict.ERROR) from exc
            if verdict is not None and verdict.status != Verdict.VERIFIED:
                failure = _Invalid(verdict.reason, verdict.status)
                failure.verdict = verdict
                raise failure
    expected_open = ExecutionOpen if proof.scope.role == "execution" else InvocationOpen
    opens = [
        d for d in proof.statements if isinstance(d.statement, (ExecutionOpen, InvocationOpen))
    ]
    if (
        len(opens) != 1
        or not isinstance(opens[0].statement, expected_open)
        or scope.events[opens[0].event_id].sequence != 1
    ):
        raise _Invalid("invalid_scope_open")
    results = [d for d in proof.statements if isinstance(d.statement, ResultBinding)]
    seals = [d for d in proof.statements if isinstance(d.statement, ExecutionSeal)]
    if proof.scope.role == "invocation":
        if len(results) > 1 or seals:
            raise _Invalid("invalid_invocation_lifecycle")
        if not results:
            raise _Invalid("missing_result_binding", Verdict.INSUFFICIENT)
    elif results or len(seals) > 1:
        raise _Invalid("invalid_execution_lifecycle")


def _discover(
    scopes: dict[str, _Scope], registered: dict[str, Anchors], trust: VerifierTrust
) -> None:
    root = scopes.get(trust.root_scope_id)
    if root is None:
        raise _Invalid("missing_root_scope", Verdict.INSUFFICIENT)
    if root.proof.scope.role != "execution" or root.proof.scope.actor_id != trust.root_actor_id:
        raise _Invalid("execution_root_mismatch")
    pending = [root]
    discovered = {trust.root_scope_id}
    while pending:
        parent = pending.pop()
        if trust.checkpoint_policy == CheckpointPolicy.SCOPE_CLOSE:
            declarations = [
                (parent.events[d.event_id].sequence, d.event_id, d.statement)
                for d in parent.proof.statements
                if isinstance(d.statement, ChildDeclaration)
            ]
        else:
            headers = (record.checkpoint.header for record in parent.anchors.values())
            declarations = [
                (h.tree_size, h.last_event_id, h.statement)
                for h in headers
                if isinstance(h.statement, ChildDeclaration)
            ]
        for sequence, event_id, statement in sorted(declarations, key=lambda entry: entry[0]):
            child_id = statement.child_scope_id
            if child_id in discovered:
                raise _Invalid("duplicate_child_declaration")
            child = scopes.get(child_id)
            if child is None:
                raise _Invalid("missing_declared_scope", Verdict.INSUFFICIENT)
            desc = child.proof.scope
            if (
                desc.role != "invocation"
                or desc.parent_scope_id != parent.proof.scope.scope_id
                or desc.actor_id != statement.child_actor_id
                or desc.key_id != statement.child_key_id
                or desc.operation != statement.operation
                or desc.previous_scope_id != statement.previous_scope_id
            ):
                raise _Invalid("declared_child_identity_mismatch")
            declaration_cp = parent.checkpoints.get(sequence)
            digest = (
                checkpoint_digest(declaration_cp)
                if declaration_cp is not None
                else event_digest(parent.events[event_id])
            )
            if desc.parent_declaration_digest != digest:
                raise _Invalid("declared_child_identity_mismatch")
            if desc.previous_scope_id is not None:
                previous = scopes.get(desc.previous_scope_id)
                if (
                    desc.previous_scope_id not in discovered
                    or previous is None
                    or previous.proof.scope.actor_id != desc.actor_id
                    or previous.proof.scope.operation != desc.operation
                ):
                    raise _Invalid("invalid_retry_link")
            if trust.checkpoint_policy != CheckpointPolicy.SCOPE_CLOSE and _position(
                child.anchors[1]
            ) <= _position(parent.anchors[sequence]):
                raise _Invalid("child_open_before_declaration")
            discovered.add(child_id)
            pending.append(child)
    if registered.keys() - discovered:
        raise _Invalid("unlinked_authenticated_scope", Verdict.INSUFFICIENT)
    if scopes.keys() != discovered:
        raise _Invalid("unexpected_scope_proof")


def _exchanges(scopes: dict[str, _Scope], trust: VerifierTrust) -> None:
    groups: dict[tuple[str, str], dict[str, tuple[ExchangeStatement, Position | None]]] = (
        defaultdict(dict)
    )
    for scope in scopes.values():
        proof = scope.proof
        expected = {
            e.event_id
            for e in scope.events.values()
            if e.kind in (EventKind.SEND, EventKind.RECEIVE)
            and e.representation == Representation.NORMALIZED
        }
        for d in proof.exchanges:
            if d.event_id not in expected:
                raise _Invalid("unexpected_exchange_disclosure")
            expected.remove(d.event_id)
            event = scope.events[d.event_id]
            stmt = d.statement
            actor = stmt.sender_actor if stmt.direction == "send" else stmt.receiver_actor
            if (
                stmt.task_id != trust.task.task_id
                or actor != proof.scope.actor_id
                or stmt.direction != event.kind.value
                or stmt.sender_actor == stmt.receiver_actor
            ):
                raise _Invalid("exchange_identity_mismatch")
            if not verify_opening(
                event.raw_commitment, canonical_bytes(stmt), bytes.fromhex(d.opening_hex)
            ):
                raise _Invalid("exchange_opening_mismatch")
            if stmt.phase == "response" and stmt.direction == "send":
                results = [
                    d.statement.output_commitment
                    for d in proof.statements
                    if isinstance(d.statement, ResultBinding)
                ]
                if stmt.exchange_id != proof.scope.scope_id or results != [stmt.payload_commitment]:
                    raise _Invalid("response_exchange_result_mismatch")
            group = groups[stmt.exchange_id, stmt.phase]
            if stmt.direction in group:
                raise _Invalid("duplicate_exchange_direction")
            group[stmt.direction] = (
                stmt,
                None
                if trust.checkpoint_policy == CheckpointPolicy.SCOPE_CLOSE
                else scope.position(d.event_id),
            )
        if expected:
            raise _Invalid("missing_exchange_disclosure", Verdict.INSUFFICIENT)
    for (exchange_id, phase), group in groups.items():
        if group.keys() != {"send", "receive"}:
            raise _Invalid("missing_exchange_counterpart", Verdict.INSUFFICIENT)
        sent, send_pos = group["send"]
        received, recv_pos = group["receive"]
        if sent.model_copy(update={"direction": "receive"}) != received:
            raise _Invalid("exchange_payload_or_endpoint_mismatch")
        if send_pos is not None and recv_pos is not None and send_pos >= recv_pos:
            raise _Invalid("exchange_registration_order_mismatch")
        peer = groups.get((exchange_id, "response" if phase == "request" else "request"))
        if not peer:
            raise _Invalid("missing_exchange_phase", Verdict.INSUFFICIENT)
        other = next(iter(peer.values()))[0]
        if (sent.sender_actor, sent.receiver_actor) != (other.receiver_actor, other.sender_actor):
            raise _Invalid("exchange_response_endpoint_mismatch")


def _seal(scopes: dict[str, _Scope], trust: VerifierTrust) -> None:
    root = scopes[trust.root_scope_id]
    seals = [
        (d.event_id, d.statement)
        for d in root.proof.statements
        if isinstance(d.statement, ExecutionSeal)
    ]
    if not seals:
        raise _Invalid("missing_execution_seal", Verdict.INSUFFICIENT)
    event_id, seal = seals[0]
    if root.events[event_id].sequence != len(root.leaves) - 1:
        raise _Invalid("execution_seal_not_final_statement")
    closures = {c.scope_id: c for c in seal.closures}
    if len(closures) != len(seal.closures) or closures.keys() != scopes.keys() - {
        trust.root_scope_id
    }:
        raise _Invalid("execution_seal_scope_set_mismatch")
    root_close = _position(root.anchors[len(root.leaves)])
    for scope_id, closure in closures.items():
        child = scopes[scope_id]
        end = child.anchors[len(child.leaves)]
        if (
            closure.actor_id != child.proof.scope.actor_id
            or closure.checkpoint_digest != checkpoint_digest(end.checkpoint)
        ):
            raise _Invalid("execution_seal_closure_mismatch")
        if _position(end) >= root_close:
            raise _Invalid("checkpoint_after_execution_close")
        if trust.checkpoint_policy != CheckpointPolicy.SCOPE_CLOSE and _position(
            end
        ) >= root.position(event_id):
            raise _Invalid("execution_seal_before_child_closure")
    selected = scopes.get(seal.result.scope_id)
    if selected is None or not any(d.statement == seal.result for d in selected.proof.statements):
        raise _Invalid("selected_result_mismatch")


def verify_history(
    package: ExecutionPackage,
    snapshot: ChainSnapshot | None,
    trust: VerifierTrust,
    *,
    statement_validators: Mapping[str, StatementValidator] = _NO_VALIDATORS,
) -> AxisVerdict:
    if snapshot is None:
        return AxisVerdict(status=Verdict.INSUFFICIENT, reason="missing_snapshot")
    if trust.expected_snapshot_pin is None:
        return AxisVerdict(status=Verdict.INSUFFICIENT, reason="missing_snapshot_pin")
    if snapshot.domain != trust.domain:
        return AxisVerdict(status=Verdict.INSUFFICIENT, reason="snapshot_domain_mismatch")
    try:
        pinned = verify_snapshot_pin(snapshot, trust.expected_snapshot_pin)
    except ValueError:
        pinned = False
    if not pinned:
        return AxisVerdict(status=Verdict.INSUFFICIENT, reason="snapshot_pin_mismatch")
    keys = trust.registry
    if (
        not keys
        or len({(k.observer.actor_id, k.key_id) for k in keys}) != len(keys)
        or len({(k.observer.observer_id, k.key_id) for k in keys}) != len(keys)
    ):
        return AxisVerdict(status=Verdict.ERROR, reason="ambiguous_pinned_registry")
    try:
        if (
            package.task != trust.task
            or package.context != trust.context
            or package.execution_id != trust.execution_id
            or package.root_scope_id != trust.root_scope_id
        ):
            raise _Invalid("execution_binding_mismatch")
        package = ExecutionPackage.model_validate_json(
            package.model_dump_json(warnings="error", serialize_as_any=True)
        )
        registered = _registrations(snapshot, trust)
        scopes: dict[str, _Scope] = {}
        for proof in package.scopes:
            identity = proof.scope.scope_id
            if identity in scopes:
                raise _Invalid("duplicate_scope_proof")
            scopes[identity] = _authenticate(proof, registered.get(identity, {}), trust)
        for scope in scopes.values():
            if scope.missing:
                raise _Invalid(scope.missing, Verdict.INSUFFICIENT)
            _boundaries(scope, trust.checkpoint_policy)
            _statements(scope, trust, statement_validators)
        _discover(scopes, registered, trust)
        _exchanges(scopes, trust)
        _seal(scopes, trust)
    except _Invalid as exc:
        return exc.verdict
    except ValueError:
        return AxisVerdict(status=Verdict.FALSIFIED, reason="malformed_public_package")
    checks = (
        "actor_signatures",
        "registered_prefixes",
        "declared_scope_closure",
        "reciprocal_exchanges",
        "execution_seal",
        "result_membership",
    )
    if trust.checkpoint_policy == CheckpointPolicy.SCOPE_CLOSE:
        checks += ("ordering_mode:offchain_fallback",)
    if trust.checkpoint_policy == CheckpointPolicy.TRANSITION:
        checks += ("prefix_consistency",)
    return AxisVerdict(
        status=Verdict.VERIFIED, reason="public_execution_integrity_verified", checks=checks
    )
