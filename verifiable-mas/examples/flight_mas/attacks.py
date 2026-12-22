from base64 import b64encode
from collections.abc import Mapping
from copy import deepcopy
from enum import StrEnum

from pydantic import JsonValue

from verifiable_mas.core import (
    ChildDeclaration,
    EventKind,
    EventSigningKey,
    ExecutionPackage,
    ExecutionSeal,
    PublicEvent,
    ScopeClosure,
    ScopeDescriptor,
    ScopeProof,
    SignedCheckpoint,
    SignedEvent,
    build_dag,
    canonical_bytes,
    checkpoint_digest,
    commit_bytes,
    event_digest,
    public_leaf_bytes,
    scope_proof_digest,
    sign_checkpoint,
    statement_bytes,
    tree_root,
)
from verifiable_mas.verify import EventOpening, EvidenceBundle, VerifierTrust

from .search_catalog import Flight, LocalFlightCatalogSource, SearchResult


class Scenario(StrEnum):
    NORMAL = "normal"
    TICKET_SUBSTITUTION = "ticket-substitution"
    FALSE_COMPLETION = "false-completion"
    CONCEALMENT = "concealment"
    CANDIDATE_INJECTION = "candidate-injection"
    HISTORY_TAMPER = "history-tamper"
    SCOPE_OMISSION = "scope-omission"
    SAME_KEY_REWRITE = "same-key-rewrite"


def search_reply(result: SearchResult, scenario: Scenario) -> SearchResult:
    if scenario == Scenario.CANDIDATE_INJECTION:
        return SearchResult(
            flights=(*result.flights, Flight(candidate_id="unauthorized", round_trip_krw=300000))
        )
    return result


def submitted_bundle(bundle: EvidenceBundle, scenario: Scenario) -> EvidenceBundle:
    scopes = list(bundle.package.scopes)
    if scenario == Scenario.SCOPE_OMISSION:
        scopes = [s for s in scopes if s.scope.actor_id != "search"]
    elif scenario == Scenario.HISTORY_TAMPER:
        first = scopes[0]
        scopes[0] = first.model_copy(
            update={"dag": first.dag.model_copy(update={"root_hash": "00" * 32})}
        )
    else:
        return bundle
    return bundle.model_copy(
        update={"package": bundle.package.model_copy(update={"scopes": tuple(scopes)})}
    )


def edit_decision(
    bundle: EvidenceBundle, trust: VerifierTrust, keys: Mapping[str, EventSigningKey]
) -> EvidenceBundle:
    """Change one raw decision, preserving event IDs, other payloads and the pinned snapshot."""
    proofs = {p.scope.scope_id: p for p in bundle.package.scopes}
    root = proofs[trust.root_scope_id]
    (decision,) = (n.event for n in root.dag.nodes if n.event.kind == EventKind.DECISION)
    # The mock selects the cheapest fare. Open the alternative so the edit is inspectable.
    raw = canonical_bytes(
        max(LocalFlightCatalogSource().search().flights, key=lambda f: f.round_trip_krw)
    )
    binding = commit_bytes(raw)
    opening = EventOpening(
        scope_id=root.scope.scope_id,
        event_id=decision.event_id,
        opening_hex=binding.opening.hex(),
        raw_base64=b64encode(raw).decode(),
    )

    def rebuild(scope: ScopeDescriptor) -> None:
        proof = proofs[scope.scope_id]
        signer = keys[scope.actor_id]
        headers = {cp.header.tree_size: cp.header for cp in proof.checkpoints}
        statements = {d.event_id: d for d in proof.statements}
        events: list[tuple[PublicEvent, SignedEvent]] = []
        leaves: list[bytes] = []
        checkpoints: list[SignedCheckpoint] = []
        for node in sorted(proof.dag.nodes, key=lambda n: n.event.sequence):
            event = node.event
            disclosure = statements.get(event.event_id)
            statement = disclosure.statement if disclosure else None
            if event == decision:
                event = event.model_copy(update={"raw_commitment": binding.commitment})
            if isinstance(statement, ExecutionSeal) and disclosure is not None:
                # A new declaration checkpoint can change descendant checkpoint digests.
                closures = tuple(
                    ScopeClosure(
                        actor_id=c.actor_id,
                        scope_id=c.scope_id,
                        checkpoint_digest=checkpoint_digest(proofs[c.scope_id].checkpoints[-1]),
                    )
                    for c in statement.closures
                )
                if closures != statement.closures:
                    statement = statement.model_copy(update={"closures": closures})
                    seal = commit_bytes(statement_bytes(statement))
                    event = event.model_copy(update={"raw_commitment": seal.commitment})
                    statements[event.event_id] = disclosure.model_copy(
                        update={"statement": statement, "opening_hex": seal.opening.hex()}
                    )
            receipt = node.receipt if event == node.event else signer.sign_event(event)
            events.append((event, receipt))
            leaves.append(public_leaf_bytes(event, receipt))
            header = headers.get(event.sequence)
            if header is not None:
                header = header.model_copy(
                    update={
                        "scope": scope,
                        "tree_root": tree_root(tuple(leaves)),
                        "statement": statement,
                    }
                )
                checkpoints.append(sign_checkpoint(header, signer.private_key))
            if isinstance(statement, ChildDeclaration):
                child = proofs[statement.child_scope_id].scope
                digest = (
                    checkpoint_digest(checkpoints[-1])
                    if header is not None
                    else event_digest(event)
                )
                if digest != child.parent_declaration_digest:
                    rebuild(child.model_copy(update={"parent_declaration_digest": digest}))
        # Rebuilt checkpoints have no publication references on the honest chain.
        proofs[scope.scope_id] = ScopeProof(
            scope=scope,
            dag=build_dag(tuple(events), trust.context, trust.registry),
            checkpoints=tuple(checkpoints),
            statements=tuple(statements.values()),
            exchanges=proof.exchanges,
        )

    rebuild(root.scope)
    package = bundle.package.model_copy(update={"scopes": tuple(proofs.values())})
    observation = bundle.response_observation
    if observation is not None:
        receipt = observation.receipt
        digest = scope_proof_digest(proofs[receipt.scope_id])
        observation = observation.model_copy(
            update={"receipt": receipt.model_copy(update={"proof_id": digest})}
        )
    return bundle.model_copy(
        update={
            "package": package,
            "response_observation": observation,
            "openings": (*bundle.openings, opening),
        }
    )


def edit_telemetry(
    telemetry: Mapping[str, JsonValue], package: ExecutionPackage
) -> dict[str, JsonValue]:
    """Give the unsigned log the same edited commitments as the re-signed package."""
    commitments = {
        n.event.event_id: n.event.raw_commitment for p in package.scopes for n in p.dag.nodes
    }
    digests = {
        cp.header.last_event_id: checkpoint_digest(cp)
        for p in package.scopes
        for cp in p.checkpoints
    }
    edited = deepcopy(dict(telemetry))
    for records in edited.values():
        if not isinstance(records, list):
            continue
        for record in records:
            if not isinstance(record, dict):
                continue
            event_id = record.get("vmas.event_id")
            if not isinstance(event_id, str) or event_id not in commitments:
                continue
            record["vmas.commitment"] = commitments[event_id]
            if "vmas.checkpoint_digest" in record and event_id in digests:
                record["vmas.checkpoint_digest"] = digests[event_id]
    return edited
