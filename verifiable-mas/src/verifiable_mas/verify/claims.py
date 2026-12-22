from collections.abc import Mapping
from types import MappingProxyType

from pydantic import JsonValue

from verifiable_mas.core import EvidenceStatus, Verdict

from .models import AxisVerdict, ClaimEvaluator, EvidenceBundle, OpenedPayload, VerifierTrust


def _gate(result: AxisVerdict) -> AxisVerdict:
    evidence = result.details.get("evidence_status")
    if evidence == EvidenceStatus.REJECTED:
        return result.model_copy(
            update={"status": Verdict.ERROR, "reason": "claim_evidence_rejected"}
        )
    if result.status not in (Verdict.VERIFIED, Verdict.FALSIFIED):
        return result
    if result.details.get("applicable") is not True or evidence != EvidenceStatus.VALID:
        return result.model_copy(
            update={"status": Verdict.INSUFFICIENT, "reason": "missing_applicable_valid_evidence"}
        )
    return result


def evaluate_claims(
    bundle: EvidenceBundle,
    trust: VerifierTrust,
    verified_openings: Mapping[str, OpenedPayload],
    evaluators: tuple[ClaimEvaluator, ...],
) -> AxisVerdict:
    """Conclusive plugin results attest applicable=True and evidence_status='valid' in details."""
    if not evaluators:
        return AxisVerdict(status=Verdict.INSUFFICIENT, reason="no_claim_evaluator")
    inputs = bundle.model_copy(update={"openings": ()})
    openings = MappingProxyType(dict(verified_openings))
    results: list[AxisVerdict] = []
    details: list[JsonValue] = []
    for evaluator in evaluators:
        try:
            result = _gate(evaluator.evaluate(inputs, trust, openings))
        except Exception as exc:
            result = AxisVerdict(
                status=Verdict.ERROR,
                reason="claim_evaluator_error",
                details={"exception": type(exc).__name__},
            )
        results.append(result)
        details.append(
            {
                "name": evaluator.name,
                "status": result.status.value,
                "reason": result.reason,
                "checks": list(result.checks),
                "details": result.details,
            }
        )
    priority = (Verdict.VERIFIED, Verdict.INSUFFICIENT, Verdict.FALSIFIED, Verdict.ERROR)
    decisive = max(results, key=lambda result: priority.index(result.status))
    return AxisVerdict(
        status=decisive.status,
        reason=decisive.reason,
        checks=tuple(e.name for e in evaluators),
        details={"evaluators": details},
    )
