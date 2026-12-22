from verifiable_mas.core import Verdict

from .binding import verify_openings, verify_response_binding
from .claims import evaluate_claims
from .history import verify_history
from .models import AxisVerdict, EvidenceBundle, TriAxisReport, VerifierPlugin, VerifierTrust


def verify_all(
    bundle: EvidenceBundle, trust: VerifierTrust, *, plugins: tuple[VerifierPlugin, ...] = ()
) -> TriAxisReport:
    validators = [v for plugin in plugins for v in plugin.statement_validators]
    by_kind = {v.kind: v for v in validators}
    if len(by_kind) != len(validators):
        history = AxisVerdict(status=Verdict.ERROR, reason="ambiguous_statement_validator")
    else:
        history = verify_history(
            bundle.package, bundle.snapshot, trust, statement_validators=by_kind
        )
    binding = verify_response_binding(bundle.package, bundle.response_observation, history, trust)
    opened, rejected = verify_openings(bundle.package, bundle.openings)
    if rejected and history.status == Verdict.VERIFIED and binding.status != Verdict.FALSIFIED:
        binding = AxisVerdict(
            status=Verdict.FALSIFIED, reason="invalid_event_opening", checks=tuple(rejected)
        )
    evaluators = tuple(e for plugin in plugins for e in plugin.claim_evaluators)
    claim = evaluate_claims(bundle, trust, opened, evaluators)
    return TriAxisReport(v_hist=history, v_bind=binding, v_claim=claim)
