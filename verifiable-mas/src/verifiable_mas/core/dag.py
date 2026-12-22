from collections import defaultdict
from collections.abc import Mapping
from hashlib import sha256
from heapq import heapify, heappop, heappush

from .canonical import canonical_json
from .models import (
    MAX_EDGES,
    MAX_NODES,
    MAX_SCOPES,
    ClosureScope,
    DagBundle,
    DagNode,
    DagViolationError,
    InclusionWitness,
    NodeHeader,
    NodeLink,
    PublicEvent,
    RootManifest,
    RunContext,
    SignedEvent,
)
from .signatures import RegisteredKey, event_digest, to_public_event, verify_receipt

__all__ = [
    "ClosureScope",
    "DagBundle",
    "DagNode",
    "DagViolationError",
    "InclusionWitness",
    "NodeHeader",
    "NodeLink",
    "RootManifest",
    "build_dag",
    "node_hash",
    "receipt_hash",
    "root_hash",
    "verify_dag",
]


def receipt_hash(receipt: SignedEvent) -> str:
    return sha256(
        b"mas-receipt-v1\x00" + canonical_json(receipt.model_dump_json().encode())
    ).hexdigest()


def node_hash(header: NodeHeader) -> str:
    return sha256(
        b"mas-dag-node-v1\x00" + canonical_json(header.model_dump_json().encode())
    ).hexdigest()


def root_hash(manifest: RootManifest) -> str:
    return sha256(
        b"mas-dag-root-v1\x00" + canonical_json(manifest.model_dump_json().encode())
    ).hexdigest()


def _verify_ending(
    ending: PublicEvent,
    members: tuple[PublicEvent, ...],
    by_id: Mapping[str, PublicEvent],
) -> None:
    closure = ending.closure
    if closure is None:
        raise DagViolationError(code="missing_closure", detail="closure metadata is absent")
    if not closure.complete or closure.missing_sequences or closure.capture_errors:
        raise DagViolationError(
            code="incomplete_closure", detail="scope has missing records or capture errors"
        )
    count = len(members)
    if closure.event_count != count or closure.last_sequence != count:
        raise DagViolationError(
            code="closure_count", detail="closure count or final sequence does not match"
        )
    sequences = sorted(event.sequence for event in members)
    if ending.sequence != count + 1 or sequences != list(range(1, count + 1)):
        raise DagViolationError(
            code="closure_sequence", detail="closed scoped sequence is not contiguous"
        )
    ancestors: set[str] = set()
    pending = list(ending.parent_event_ids)
    while pending:
        event_id = pending.pop()
        if event_id in ancestors:
            continue
        ancestors.add(event_id)
        pending.extend(by_id[event_id].parent_event_ids)
    if not {event.event_id for event in members}.issubset(ancestors):
        raise DagViolationError(
            code="closure_coverage", detail="closure ancestry does not bind every scope event"
        )


def verify_closures(events: tuple[PublicEvent, ...]) -> None:
    grouped: dict[ClosureScope, list[PublicEvent]] = defaultdict(list)
    by_id = {str(event.event_id): event for event in events}
    for event in events:
        scope = ClosureScope(
            observer_id=event.observer.observer_id,
            logical_request_id=event.logical_request_id,
        )
        grouped[scope].append(event)
    if sum(event.closure is not None for event in events) > MAX_SCOPES:
        raise DagViolationError(code="scope_limit", detail="too many closures")
    for scoped_events in grouped.values():
        sequences = [event.sequence for event in scoped_events]
        if len(set(sequences)) != len(sequences):
            raise DagViolationError(
                code="duplicate_sequence", detail="observer/request sequences must be unique"
            )
        endings = [event for event in scoped_events if event.closure is not None]
        if not endings:
            continue
        if len(endings) != 1:
            raise DagViolationError(
                code="missing_closure", detail="a required or closing scope must close exactly once"
            )
        ending = endings[0]
        members = tuple(event for event in scoped_events if event.event_id != ending.event_id)
        _verify_ending(ending, members, by_id)


def _ordered_events(events: tuple[PublicEvent, ...]) -> tuple[PublicEvent, ...]:
    """Return one deterministic presentation without inventing additional causal edges."""
    by_id = {str(event.event_id): event for event in events}
    edge_count = sum(len(event.parent_event_ids) for event in events)
    if edge_count > MAX_EDGES:
        raise DagViolationError(code="edge_limit", detail="too many causal edges")
    children: dict[str, list[str]] = defaultdict(list)
    indegrees: dict[str, int] = {}
    for event in events:
        parents = event.parent_event_ids
        if not set(parents).issubset(by_id):
            raise DagViolationError(code="missing_parent", detail="parent event is absent")
        indegrees[event.event_id] = len(parents)
        for parent_id in parents:
            parent = by_id[parent_id]
            same_scope = (
                parent.observer.observer_id == event.observer.observer_id
                and parent.logical_request_id == event.logical_request_id
            )
            if same_scope and parent.sequence >= event.sequence:
                raise DagViolationError(
                    code="causal_sequence", detail="parent sequence must precede child sequence"
                )
            children[parent_id].append(event.event_id)
    ready = [event_id for event_id, count in indegrees.items() if count == 0]
    heapify(ready)
    ordered: list[PublicEvent] = []
    while ready:
        event_id = heappop(ready)
        ordered.append(by_id[event_id])
        for child_id in children[event_id]:
            indegrees[child_id] -= 1
            if indegrees[child_id] == 0:
                heappush(ready, child_id)
    if len(ordered) != len(events):
        raise DagViolationError(code="cycle", detail="event instances contain a causal cycle")
    return tuple(ordered)


def build_dag(
    events: tuple[tuple[PublicEvent, SignedEvent], ...],
    expected_context: RunContext,
    registry: tuple[RegisteredKey, ...],
) -> DagBundle:
    """Authenticate every event, bind exact topology, then verify declared closed scopes."""
    if not events or len(events) > MAX_NODES:
        raise DagViolationError(code="node_limit", detail="event count must be between 1 and 10000")
    by_id = {event.event_id: receipt for event, receipt in events}
    if len(by_id) != len(events):
        raise DagViolationError("duplicate_event", "event IDs must be unique")
    ordered = _ordered_events(tuple(to_public_event(event) for event, _ in events))
    nodes: dict[str, DagNode] = {}
    parents_used: set[str] = set()
    for event in ordered:
        if event.context != expected_context:
            raise DagViolationError(
                code="context_mismatch", detail="run or policy/rule version differs"
            )
        receipt = by_id[event.event_id]
        if not verify_receipt(event, receipt, registry, expected_context):
            raise DagViolationError(
                code="invalid_receipt", detail="event receipt is absent or not authentic"
            )
        links = tuple(
            NodeLink(event_id=parent_id, node_hash=nodes[parent_id].node_hash)
            for parent_id in sorted(event.parent_event_ids)
        )
        header = NodeHeader(
            event_id=event.event_id,
            event_commitment=event_digest(event),
            receipt_commitment=receipt_hash(receipt),
            parents=links,
        )
        nodes[event.event_id] = DagNode(
            event=event, receipt=receipt, header=header, node_hash=node_hash(header)
        )
        parents_used.update(event.parent_event_ids)
    verify_closures(ordered)
    tips = tuple(
        NodeLink(event_id=event_id, node_hash=nodes[event_id].node_hash)
        for event_id in sorted(nodes.keys() - parents_used)
    )
    manifest = RootManifest(
        context=expected_context,
        node_count=len(nodes),
        tips=tips,
        closure_event_ids=tuple(sorted(event.event_id for event in ordered if event.closure)),
    )
    return DagBundle(nodes=tuple(nodes.values()), manifest=manifest, root_hash=root_hash(manifest))


def verify_dag(
    bundle: DagBundle, expected_context: RunContext, registry: tuple[RegisteredKey, ...]
) -> None:
    rebuilt = build_dag(
        tuple((node.event, node.receipt) for node in bundle.nodes), expected_context, registry
    )
    if (
        rebuilt.root_hash != bundle.root_hash
        or rebuilt.manifest != bundle.manifest
        or sorted(rebuilt.nodes, key=lambda n: n.event.event_id)
        != sorted(bundle.nodes, key=lambda n: n.event.event_id)
    ):
        raise DagViolationError("dag_mismatch", "submitted graph differs from authenticated events")
