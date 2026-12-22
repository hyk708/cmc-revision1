from collections.abc import Mapping
from dataclasses import dataclass, field

import pytest
from pydantic import JsonValue

from verifiable_mas import core
from verifiable_mas.verify import (
    AxisVerdict,
    EvidenceBundle,
    OpenedPayload,
    VerifierPlugin,
    VerifierTrust,
    evaluate_claims,
    verify_all,
    verify_openings,
)

from .fixtures import BODY, evidence


@dataclass
class Counterparty:
    name: str = "counterparty"
    observed: list[bytes] = field(default_factory=list)

    def evaluate(
        self, bundle: EvidenceBundle, trust: VerifierTrust, openings: Mapping[str, OpenedPayload]
    ) -> AxisVerdict:
        assert trust.task == bundle.package.task
        assert not bundle.openings
        self.observed.extend(p.raw_bytes for p in openings.values())
        return AxisVerdict(
            status=core.Verdict.FALSIFIED,
            reason="disputed",
            details={"applicable": True, "evidence_status": "valid"},
        )


@dataclass
class Reject:
    kind: str = "domain_test"

    def validate(
        self,
        scope_proof: core.ScopeProof,
        disclosure: core.StatementDisclosure,
        trust: VerifierTrust,
    ) -> AxisVerdict:
        assert scope_proof.scope.task == trust.task
        assert disclosure.statement.kind == self.kind
        return AxisVerdict(status=core.Verdict.FALSIFIED, reason="forged_statement")


def test_domain_statements() -> None:
    bundle, trust = evidence(domain_kind="domain_test")
    report = verify_all(bundle, trust)
    assert (report.v_hist.status, report.v_hist.reason) == (
        core.Verdict.INSUFFICIENT,
        "unregistered_statement_kind",
    )
    report = verify_all(bundle, trust, plugins=(VerifierPlugin(statement_validators=(Reject(),)),))
    assert (report.v_hist.status, report.v_hist.reason) == (
        core.Verdict.FALSIFIED,
        "forged_statement",
    )
    assert report.v_bind.reason == "execution_integrity_not_verified"


def test_axis_independence() -> None:
    bundle, trust = evidence()
    claim = Counterparty()
    plugin = VerifierPlugin(claim_evaluators=(claim,))
    report = verify_all(bundle, trust, plugins=(plugin,))
    assert (report.v_claim.status, report.v_hist.status, report.v_bind.status) == (
        core.Verdict.FALSIFIED,
        core.Verdict.VERIFIED,
        core.Verdict.VERIFIED,
    )
    assert claim.observed == [BODY]
    report = verify_all(bundle.model_copy(update={"snapshot": None}), trust, plugins=(plugin,))
    assert report.v_bind.status == core.Verdict.INSUFFICIENT
    assert report.v_claim.status == core.Verdict.FALSIFIED


def test_invalid_openings_withheld() -> None:
    bundle, trust = evidence()
    invalid = bundle.openings[0].model_copy(update={"opening_hex": "f" * 64})
    bundle = bundle.model_copy(update={"openings": (invalid,)})
    opened, rejected = verify_openings(bundle.package, bundle.openings)
    assert not opened and rejected
    claim = Counterparty()
    report = verify_all(bundle, trust, plugins=(VerifierPlugin(claim_evaluators=(claim,)),))
    assert not claim.observed
    assert report.v_bind.status == core.Verdict.FALSIFIED
    assert report.v_claim.status == core.Verdict.FALSIFIED


def test_response_and_claim_gates() -> None:
    bundle, trust = evidence()
    obs = bundle.response_observation
    assert obs is not None
    report = verify_all(
        bundle.model_copy(
            update={"response_observation": obs.model_copy(update={"body_base64": "b29wcw=="})}
        ),
        trust,
    )
    assert report.v_bind.status == core.Verdict.FALSIFIED
    assert (report.v_claim.status, report.v_claim.reason) == (
        core.Verdict.INSUFFICIENT,
        "no_claim_evaluator",
    )
    assert (
        verify_all(bundle.model_copy(update={"response_observation": None}), trust).v_bind.reason
        == "missing_response_observation"
    )


@dataclass
class FixedClaim:
    name: str
    verdict: AxisVerdict

    def evaluate(
        self, bundle: EvidenceBundle, trust: VerifierTrust, openings: Mapping[str, OpenedPayload]
    ) -> AxisVerdict:
        assert bundle.package.task == trust.task and not openings
        return self.verdict


def test_claim_priority_and_evidence_gate() -> None:
    bundle, trust = evidence()
    definitive: dict[str, JsonValue] = {"applicable": True, "evidence_status": "valid"}
    votes = (
        FixedClaim(
            "one", AxisVerdict(status=core.Verdict.VERIFIED, reason="yes", details=definitive)
        ),
        FixedClaim("two", AxisVerdict(status=core.Verdict.VERIFIED, reason="no_evidence")),
        FixedClaim(
            "three",
            AxisVerdict(status=core.Verdict.FALSIFIED, reason="dispute", details=definitive),
        ),
        FixedClaim(
            "four",
            AxisVerdict(
                status=core.Verdict.FALSIFIED,
                reason="bad_signature",
                details={"applicable": True, "evidence_status": "rejected"},
            ),
        ),
    )
    expected = (
        core.Verdict.VERIFIED,
        core.Verdict.INSUFFICIENT,
        core.Verdict.FALSIFIED,
        core.Verdict.ERROR,
    )
    for count, status in enumerate(expected, 1):
        for evaluators in (votes[:count], tuple(reversed(votes[:count]))):
            result = evaluate_claims(bundle, trust, {}, evaluators)
            assert result.status == status
            assert result.checks == tuple(e.name for e in evaluators)
            checks = result.details["evaluators"]
            assert isinstance(checks, list) and len(checks) == count


@pytest.mark.parametrize(
    "defect", ["status", "media", "receipt_context", "proof_id", "selected_result", "base64"]
)
def test_response_identity_and_metadata(defect: str) -> None:
    bundle, trust = evidence()
    obs = bundle.response_observation
    assert obs is not None
    if defect == "proof_id":
        obs = obs.model_copy(
            update={"receipt": obs.receipt.model_copy(update={"proof_id": "0" * 64})}
        )
    elif defect == "selected_result":
        changed = obs.receipt.result.model_copy(update={"event_id": "unselected"})
        obs = obs.model_copy(update={"receipt": obs.receipt.model_copy(update={"result": changed})})
    elif defect == "receipt_context":
        obs = obs.model_copy(
            update={"receipt": obs.receipt.model_copy(update={"execution_id": "elsewhere"})}
        )
    elif defect == "base64":
        obs = obs.model_copy(update={"body_base64": obs.body_base64 + "@"})
    elif defect == "status":
        obs = obs.model_copy(update={"status_code": 200})
    else:
        obs = obs.model_copy(update={"media_type": "application/json"})
    report = verify_all(bundle.model_copy(update={"response_observation": obs}), trust)
    assert report.v_hist.status == core.Verdict.VERIFIED
    assert report.v_bind.status == core.Verdict.FALSIFIED
