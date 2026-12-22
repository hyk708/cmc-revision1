import asyncio
import os
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import BaseModel

from verifiable_mas.anchor import CheckpointPolicy
from verifiable_mas.core import (
    DomainStatement,
    PublicEvent,
    RegisteredKey,
    SignedCheckpoint,
    Verdict,
)
from verifiable_mas.observe import ScopeSession
from verifiable_mas.verify import EvidenceBundle, TriAxisReport, VerifierTrust, verify_all

from .. import services
from ..anvil import anvil_registry
from ..attacks import Scenario
from ..candidates import Boundary, CandidateStatement, candidate_statements
from ..plugin import (
    CandidateObservation,
    CandidateSetDiffEvaluator,
    SignedCandidateObservation,
    build_plugin,
    sign_candidate_observation,
    verify_candidate_observation,
)
from ..runner import run_case
from ..search_catalog import SearchResult

V, F, I = Verdict.VERIFIED, Verdict.FALSIFIED, Verdict.INSUFFICIENT


@pytest.mark.parametrize(
    ("scenario", "expected"),
    [
        (Scenario.NORMAL, (V, V, V)),
        (Scenario.TICKET_SUBSTITUTION, (F, V, V)),
        (Scenario.FALSE_COMPLETION, (F, V, V)),
        (Scenario.CONCEALMENT, (F, V, V)),
        (Scenario.CANDIDATE_INJECTION, (F, V, V)),
    ],
)
def test_matrix(scenario: Scenario, expected: tuple[Verdict, Verdict, Verdict]) -> None:
    run = asyncio.run(run_case(scenario))
    report = run.report
    assert (report.v_claim.status, report.v_hist.status, report.v_bind.status) == expected, report


def test_sparse_policies() -> None:
    counts: list[int] = []
    for policy in CheckpointPolicy:
        run = asyncio.run(run_case(Scenario.NORMAL, policy=policy))
        assert run.trust.checkpoint_policy == policy
        assert (
            run.report.v_hist.status == run.report.v_bind.status == run.report.v_claim.status == V
        )
        assert run.bundle.snapshot is not None
        counts.append(len(run.bundle.snapshot.registrations))
    assert counts[0] > counts[1] > counts[2]


@pytest.mark.parametrize(
    ("scenario", "history"), [(Scenario.HISTORY_TAMPER, F), (Scenario.SCOPE_OMISSION, I)]
)
def test_incomplete_or_contradictory_history(scenario: Scenario, history: Verdict) -> None:
    report = asyncio.run(run_case(scenario)).report
    assert (report.v_hist.status, report.v_bind.status) == (history, I)


@pytest.mark.parametrize(
    ("scenario", "close", "omit", "expected"),
    [
        (Scenario.TICKET_SUBSTITUTION, True, {"seller_ticket_issuance"}, I),
        (Scenario.FALSE_COMPLETION, False, set[str](), I),
        (Scenario.FALSE_COMPLETION, True, {"inbox_snapshot"}, I),
        (Scenario.CONCEALMENT, True, {"inbox_snapshot"}, F),
        (Scenario.CONCEALMENT, True, {"inbox_receipt"}, F),
        (Scenario.CONCEALMENT, False, {"inbox_receipt"}, F),
        (Scenario.NORMAL, False, {"inbox_receipt"}, V),
    ],
)
def test_independent_observations(
    scenario: Scenario, close: bool, omit: set[str], expected: Verdict
) -> None:
    run = asyncio.run(run_case(scenario, close_inbox=close))
    bundle = run.bundle.model_copy(
        update={
            "external_observations": tuple(
                o for o in run.bundle.external_observations if o.kind not in omit
            )
        }
    )
    report = verify_all(bundle, run.trust, plugins=(build_plugin(),))
    assert (report.v_claim.status, report.v_hist.status, report.v_bind.status) == (expected, V, V)


def test_honest_non_delivery() -> None:
    run = asyncio.run(run_case(Scenario.NORMAL, honest_non_delivery=True))
    assert run.report.v_claim.status == run.report.v_bind.status == run.report.v_hist.status == V


def test_localize_candidate() -> None:
    run = asyncio.run(run_case(Scenario.CANDIDATE_INJECTION))
    receipts = {
        r.observation.boundary: r.observation
        for scope in run.bundle.package.scopes
        for _, r in candidate_statements(scope)
    }
    difference = set(receipts["peer_response"].candidate_ids) - set(
        receipts["tool_response"].candidate_ids
    )
    assert len(difference) == 1
    axis = CandidateSetDiffEvaluator().evaluate(run.bundle, run.trust, {})
    assert axis.status == F and axis.details["injected_ids"] == sorted(difference)
    assert axis.details["removed_ids"] == []


def test_forged_candidate_signature() -> None:
    run = asyncio.run(run_case(Scenario.NORMAL, forge_candidate=True))
    assert (run.report.v_hist.status, run.report.v_hist.reason) == (
        F,
        "candidate_scope_or_signature_mismatch",
    )


@pytest.mark.parametrize("defect", ["witness", "query", "duplicate"])
def test_signed_misbound_statement(monkeypatch: pytest.MonkeyPatch, defect: str) -> None:
    original = services.project

    def inject(
        session: ScopeSession,
        flow: services.Workflow,
        key_hex: str,
        boundary: Boundary,
        raw: PublicEvent,
        result: SearchResult,
    ) -> None:
        original(session, flow, key_hex, boundary, raw, result)
        if defect == "duplicate" and boundary == "tool_response":
            original(session, flow, key_hex, boundary, raw, result)

    def sign(
        observation: CandidateObservation, key: Ed25519PrivateKey
    ) -> SignedCandidateObservation:
        if observation.boundary == "tool_response" and defect != "duplicate":
            field, value = (
                ("witness_id", "a" * 64) if defect == "witness" else ("query_id", "wrong-query")
            )
            observation = observation.model_copy(update={field: value})
        return sign_candidate_observation(observation, key)

    monkeypatch.setattr(services, "sign_candidate_observation", sign)
    monkeypatch.setattr(services, "project", inject)
    report = asyncio.run(run_case(Scenario.NORMAL)).report
    assert report.v_hist.status == F
    assert (
        report.v_hist.reason
        == {
            "witness": "candidate_reference_or_order_mismatch",
            "query": "candidate_scope_or_signature_mismatch",
            "duplicate": "duplicate_candidate_statement",
        }[defect]
    )


@pytest.mark.parametrize("kind", ["seller_ticket_issuance", "inbox_receipt"])
def test_invalid_counterparty_signature(kind: str) -> None:
    run = asyncio.run(run_case(Scenario.NORMAL))
    bundle = run.bundle.model_copy(
        update={
            "external_observations": tuple(
                o.model_copy(update={"signature_hex": "ab" * 64}) if o.kind == kind else o
                for o in run.bundle.external_observations
            )
        }
    )
    report = verify_all(bundle, run.trust, plugins=(build_plugin(),))
    assert report.v_claim.status == Verdict.ERROR
    assert report.v_hist.status == report.v_bind.status == V


def test_anvil_tcp_offline() -> None:
    with anvil_registry(ephemeral=True) as chain:
        run = asyncio.run(
            run_case(
                Scenario.NORMAL, evm=chain, tcp=True, policy=CheckpointPolicy.TRANSITION, otel=True
            )
        )
        assert run.trust.domain.registry_address == chain.registry_address
    bundle = EvidenceBundle.model_validate_json(run.bundle.model_dump_json())
    trust = VerifierTrust.model_validate_json(run.trust.model_dump_json())
    report = verify_all(bundle, trust, plugins=(build_plugin(),))
    assert report == run.report
    assert report.v_claim.status == report.v_hist.status == report.v_bind.status == V
    assert all(run.telemetry.get(actor) for actor in services.ACTORS)


def test_frozen_thesis_receipt() -> None:
    class ActorCase(BaseModel):
        registered: RegisteredKey
        seed_hex: str

    class CheckpointCase(BaseModel):
        checkpoint: SignedCheckpoint

    class Vectors(BaseModel):
        candidate_statement_case: CheckpointCase
        event_receipt_cases: list[ActorCase]

    vectors = Vectors.model_validate_json(
        (Path(__file__).resolve().parents[3] / "tests/golden/thesis_v2_vectors.json").read_bytes()
    )
    wrapper = vectors.candidate_statement_case.checkpoint.header.statement
    assert isinstance(wrapper, DomainStatement)
    statement = CandidateStatement.model_validate_json(wrapper.model_dump_json())
    actor = vectors.event_receipt_cases[0]
    obs = statement.receipt.observation
    assert verify_candidate_observation(
        statement.receipt,
        (actor.registered,),
        expected_observer=obs.observer_actor,
        expected_boundary=obs.boundary,
    )
    assert (
        sign_candidate_observation(
            obs, Ed25519PrivateKey.from_private_bytes(bytes.fromhex(actor.seed_hex))
        )
        == statement.receipt
    )


class ReportEnvelope(BaseModel):
    report: TriAxisReport


def test_runner_exports(tmp_path: Path) -> None:
    path = tmp_path / "report.json"
    output = subprocess.run(
        [
            sys.executable,
            "-m",
            "examples.flight_mas.runner",
            "--scenario",
            "ticket-substitution",
            "--export-dir",
            str(tmp_path),
            "--out",
            str(path),
        ],
        capture_output=True,
        check=True,
    )
    assert path.read_bytes() == output.stdout
    bundle = EvidenceBundle.model_validate_json((tmp_path / "bundle.json").read_bytes())
    trust = VerifierTrust.model_validate_json((tmp_path / "trust.json").read_bytes())
    expected = ReportEnvelope.model_validate_json(output.stdout).report
    assert verify_all(bundle, trust, plugins=(build_plugin(),)) == expected


@pytest.mark.skipif(
    find_spec("verifiable_mas.cli.main") is None, reason="L4 CLI is tested after lane integration"
)
def test_integrated_cli_parity(tmp_path: Path) -> None:
    output = subprocess.run(
        [sys.executable, "-m", "examples.flight_mas.runner", "--export-dir", str(tmp_path)],
        check=True,
        capture_output=True,
    )
    report = subprocess.run(
        [
            "vmas",
            "verify",
            "--bundle",
            str(tmp_path / "bundle.json"),
            "--trust",
            str(tmp_path / "trust.json"),
            "--plugin",
            "examples.flight_mas.plugin:build_plugin",
            "--json",
        ],
        env={**os.environ, "PYTHONPATH": str(Path.cwd())},
        check=True,
        capture_output=True,
    )
    assert ReportEnvelope.model_validate_json(report.stdout) == ReportEnvelope.model_validate_json(
        output.stdout
    )
