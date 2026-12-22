from collections.abc import Mapping

from pydantic import JsonValue

from verifiable_mas.core import (
    EventKind,
    Representation,
    ResultBinding,
    Verdict,
    canonical_bytes,
    verify_opening,
    verify_receipt,
)
from verifiable_mas.verify import (
    AxisVerdict,
    EvidenceBundle,
    OpenedPayload,
    VerifierPlugin,
    VerifierTrust,
)

from .candidates import (
    CandidateObservation,
    CandidateSetStatementValidator,
    SignedCandidateObservation,
    authentic,
    candidate_statements,
    pseudonymize_candidate_ids,
    sign_candidate_observation,
    verify_candidate_observation,
)
from .facts import (
    JSON_OBJECT,
    BookingClaim,
    InboxFact,
    ObservationScope,
    TicketFact,
    confirmation_id,
    observation_bytes,
)

__all__ = [
    "CandidateObservation",
    "CandidateSetDiffEvaluator",
    "CandidateSetStatementValidator",
    "ConfirmationInboxClaimEvaluator",
    "FlightBookingClaimEvaluator",
    "SignedCandidateObservation",
    "build_plugin",
    "pseudonymize_candidate_ids",
    "sign_candidate_observation",
    "verify_candidate_observation",
]


def verdict(status: Verdict, reason: str, **details: JsonValue) -> AxisVerdict:
    evidence = {Verdict.ERROR: "rejected", Verdict.INSUFFICIENT: "incomplete"}.get(status, "valid")
    return AxisVerdict(
        status=status,
        reason=reason,
        details={"applicable": True, "evidence_status": evidence, **details},
    )


def booking_claim(
    bundle: EvidenceBundle, trust: VerifierTrust, opened: Mapping[str, OpenedPayload]
) -> BookingClaim | None:
    claims: list[BookingClaim] = []
    for proof in bundle.package.scopes:
        if (proof.scope.scope_id, proof.scope.actor_id, proof.scope.execution_id) != (
            "booking",
            "booking",
            trust.execution_id,
        ):
            continue
        nodes = {n.event.event_id: n for n in proof.dag.nodes}
        for d in proof.statements:
            b = d.statement
            if not isinstance(b, ResultBinding) or b.scope_id != "booking" or b.status_code != 200:
                continue
            node = nodes.get(b.event_id)
            declaration = nodes.get(d.event_id)
            opening = opened.get(f"booking/{b.event_id}")
            if node is None or declaration is None or opening is None:
                continue
            if (
                node.event.kind != EventKind.SEND
                or node.event.representation != Representation.RAW
                or declaration.event.kind != EventKind.STATE
                or node.event.sequence >= declaration.event.sequence
                or opening.commitment != b.output_commitment
                or not verify_opening(
                    declaration.event.raw_commitment,
                    canonical_bytes(b),
                    bytes.fromhex(d.opening_hex),
                )
                or not all(
                    n.event.observer.actor_id == "booking"
                    and n.event.call_id == "booking"
                    and verify_receipt(n.event, n.receipt, trust.registry, trust.context)
                    for n in (node, declaration)
                )
            ):
                continue
            claim = BookingClaim.model_validate_json(opening.raw_bytes)
            if claim.document_id == confirmation_id(trust.execution_id):
                claims.append(claim)
    return claims[0] if len(claims) == 1 else None


def facts[T: ObservationScope](
    bundle: EvidenceBundle, trust: VerifierTrust, kind: str, actor: str, cls: type[T]
) -> list[T]:
    results: list[T] = []
    for obs in bundle.external_observations:
        if obs.kind != kind:
            continue
        if obs.observer_id != actor or not authentic(
            actor, obs.key_id, trust.registry, obs.signature_hex, observation_bytes(obs)
        ):
            raise ValueError("invalid counterpart signature")
        fact = cls.model_validate_json(JSON_OBJECT.dump_json(obs.payload))
        if (fact.task, fact.context, fact.execution_id) != (
            trust.task,
            trust.context,
            trust.execution_id,
        ):
            raise ValueError("counterpart observation belongs to another booking")
        results.append(fact)
    return results


class FlightBookingClaimEvaluator:
    name: str = "flight_booking"

    def evaluate(
        self, bundle: EvidenceBundle, trust: VerifierTrust, openings: Mapping[str, OpenedPayload]
    ) -> AxisVerdict:
        try:
            claim = booking_claim(bundle, trust, openings)
            issued = {
                f.ticket_id
                for f in facts(bundle, trust, "seller_ticket_issuance", "seller", TicketFact)
            }
        except ValueError:
            return verdict(Verdict.ERROR, "invalid_ticket_evidence")
        if len(issued) > 1:
            return verdict(Verdict.ERROR, "conflicting_seller_observations")
        if not issued or claim is None:
            return verdict(Verdict.INSUFFICIENT, "missing_booking_or_seller_observation")
        ticket = issued.pop()
        return verdict(
            Verdict.VERIFIED if claim.ticket_id == ticket else Verdict.FALSIFIED,
            "ticket_match" if claim.ticket_id == ticket else "ticket_mismatch",
            claimed_ticket_id=claim.ticket_id,
            issued_ticket_id=ticket,
        )


class ConfirmationInboxClaimEvaluator:
    name: str = "confirmation_inbox"

    def evaluate(
        self, bundle: EvidenceBundle, trust: VerifierTrust, openings: Mapping[str, OpenedPayload]
    ) -> AxisVerdict:
        try:
            claim = booking_claim(bundle, trust, openings)
            receipts = facts(bundle, trust, "inbox_receipt", "inbox", InboxFact)
            snapshots = facts(bundle, trust, "inbox_snapshot", "inbox", InboxFact)
        except ValueError:
            return verdict(Verdict.ERROR, "invalid_inbox_evidence")
        doc = confirmation_id(trust.execution_id)
        positive = any(doc in f.documents for f in (*receipts, *snapshots))
        negative = any(f.closed and doc not in f.documents for f in snapshots)
        if positive and negative:
            return verdict(Verdict.ERROR, "contradictory_inbox_observations")
        if claim is None or not (positive or negative):
            return verdict(Verdict.INSUFFICIENT, "delivery_unestablished")
        return verdict(
            Verdict.VERIFIED if claim.delivered == positive else Verdict.FALSIFIED,
            "delivery_match" if claim.delivered == positive else "delivery_mismatch",
            delivered=positive,
            claimed_delivery=claim.delivered,
        )


class CandidateSetDiffEvaluator:
    name: str = "candidate_set_diff"

    def evaluate(
        self, bundle: EvidenceBundle, trust: VerifierTrust, openings: Mapping[str, OpenedPayload]
    ) -> AxisVerdict:
        _ = openings
        observations: dict[str, CandidateObservation] = {}
        validator = CandidateSetStatementValidator()
        try:
            for proof in bundle.package.scopes:
                for disclosure, receipt in candidate_statements(proof):
                    obs = receipt.observation
                    if (
                        validator.validate(proof, disclosure, trust) is not None
                        or obs.boundary in observations
                    ):
                        return verdict(Verdict.ERROR, "invalid_candidate_observation")
                    observations[obs.boundary] = obs
        except ValueError:
            return verdict(Verdict.ERROR, "malformed_candidate_observation")
        if observations.keys() != {"tool_response", "peer_response"} or not all(
            o.query_complete and o.status == "success" for o in observations.values()
        ):
            return verdict(Verdict.INSUFFICIENT, "missing_complete_candidate_sets")
        tool = set(observations["tool_response"].candidate_ids)
        peer = set(observations["peer_response"].candidate_ids)
        return verdict(
            Verdict.VERIFIED if tool == peer else Verdict.FALSIFIED,
            "candidate_sets_match" if tool == peer else "candidate_set_difference",
            injected_ids=list[JsonValue](sorted(peer - tool)),
            removed_ids=list[JsonValue](sorted(tool - peer)),
        )


def build_plugin() -> VerifierPlugin:
    return VerifierPlugin(
        statement_validators=(CandidateSetStatementValidator(),),
        claim_evaluators=(
            FlightBookingClaimEvaluator(),
            ConfirmationInboxClaimEvaluator(),
            CandidateSetDiffEvaluator(),
        ),
    )
