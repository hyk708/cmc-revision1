from base64 import b64decode
from collections import Counter

from verifiable_mas.core import (
    ExecutionPackage,
    ExecutionSeal,
    PrivateResponseObservation,
    ResultBinding,
    Verdict,
    scope_proof_digest,
    verify_opening,
)

from .models import AxisVerdict, EventOpening, OpenedPayload, VerifierTrust


def verify_openings(
    package: ExecutionPackage, openings: tuple[EventOpening, ...]
) -> tuple[dict[str, OpenedPayload], list[str]]:
    """Index by scope/event. The slash separator is excluded from wire identifiers."""
    commitments: dict[tuple[str, str], str] = {}
    counts = Counter(proof.scope.scope_id for proof in package.scopes)
    for proof in package.scopes:
        if counts[proof.scope.scope_id] != 1:
            continue
        for node in proof.dag.nodes:
            identity = (proof.scope.scope_id, node.event.event_id)
            commitments[identity] = "" if identity in commitments else node.event.raw_commitment
    verified: dict[str, OpenedPayload] = {}
    rejected: list[str] = []
    for item in openings:
        key = f"{item.scope_id}/{item.event_id}"
        commitment = commitments.get((item.scope_id, item.event_id))
        if not commitment:
            rejected.append(f"{key}:unknown_or_ambiguous_event")
            continue
        try:
            raw = b64decode(item.raw_base64, validate=True)
            valid = verify_opening(commitment, raw, bytes.fromhex(item.opening_hex))
        except ValueError:
            rejected.append(f"{key}:invalid_event_opening")
            continue
        if valid:
            verified[key] = OpenedPayload(
                scope_id=item.scope_id, event_id=item.event_id, commitment=commitment, raw_bytes=raw
            )
        else:
            rejected.append(f"{key}:invalid_event_opening")
    return verified, rejected


def verify_response_binding(
    package: ExecutionPackage,
    observation: PrivateResponseObservation | None,
    v_hist: AxisVerdict,
    trust: VerifierTrust,
) -> AxisVerdict:
    if v_hist.status != Verdict.VERIFIED:
        return AxisVerdict(status=Verdict.INSUFFICIENT, reason="execution_integrity_not_verified")
    if observation is None:
        return AxisVerdict(status=Verdict.INSUFFICIENT, reason="missing_response_observation")
    receipt = observation.receipt
    if (
        package.task != trust.task
        or receipt.task != trust.task
        or package.context != trust.context
        or package.execution_id != trust.execution_id
        or receipt.execution_id != trust.execution_id
        or package.root_scope_id != trust.root_scope_id
        or receipt.scope_id != observation.expected_scope_id
        or receipt.result.scope_id != receipt.scope_id
    ):
        return AxisVerdict(status=Verdict.FALSIFIED, reason="response_context_mismatch")
    selected = [
        item.statement.result
        for proof in package.scopes
        if proof.scope.scope_id == trust.root_scope_id
        for item in proof.statements
        if isinstance(item.statement, ExecutionSeal)
    ]
    if selected != [receipt.result]:
        return AxisVerdict(
            status=Verdict.FALSIFIED, reason="response_not_execution_selected_result"
        )
    proofs = [proof for proof in package.scopes if proof.scope.scope_id == receipt.scope_id]
    if len(proofs) != 1:
        return AxisVerdict(status=Verdict.FALSIFIED, reason="response_scope_not_in_execution")
    proof = proofs[0]
    try:
        digest = scope_proof_digest(proof)
    except ValueError:
        return AxisVerdict(status=Verdict.FALSIFIED, reason="malformed_scope_proof")
    if receipt.proof_id != digest:
        return AxisVerdict(status=Verdict.FALSIFIED, reason="response_proof_id_mismatch")
    if [d.statement for d in proof.statements if isinstance(d.statement, ResultBinding)] != [
        receipt.result
    ]:
        return AxisVerdict(status=Verdict.FALSIFIED, reason="response_result_mismatch")
    if (
        receipt.result.status_code != observation.status_code
        or receipt.result.media_type != observation.media_type
    ):
        return AxisVerdict(status=Verdict.FALSIFIED, reason="response_metadata_mismatch")
    try:
        raw = b64decode(observation.body_base64, validate=True)
        valid = verify_opening(
            receipt.result.output_commitment, raw, bytes.fromhex(receipt.opening_hex)
        )
    except ValueError:
        valid = False
    if not valid:
        return AxisVerdict(status=Verdict.FALSIFIED, reason="response_body_mismatch")
    return AxisVerdict(status=Verdict.VERIFIED, reason="private_response_bytes_verified")
