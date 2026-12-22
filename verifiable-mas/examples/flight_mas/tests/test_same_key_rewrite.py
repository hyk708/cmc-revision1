import asyncio
import json
import os
import secrets
import subprocess
import sys
from base64 import b64encode
from pathlib import Path

import pytest
from pydantic import BaseModel, TypeAdapter

from verifiable_mas.anchor import (
    CheckpointPolicy,
    EvmIntegrityRegistryBackend,
    InMemoryAnchorBackend,
    compute_snapshot_pin,
)
from verifiable_mas.core import (
    EventKind,
    ExecutionPackage,
    Representation,
    ScopeProof,
    SignedCheckpoint,
    Verdict,
    build_dag,
    verify_checkpoint_signature,
    verify_receipt,
)
from verifiable_mas.verify import (
    AxisVerdict,
    EvidenceBundle,
    TriAxisReport,
    VerifierTrust,
    verify_all,
    verify_openings,
)

from .. import runner, services
from ..anvil import anvil_registry
from ..attacks import Scenario
from ..baselines import (
    replay_original_checkpoints,
    run_same_key_comparison,
    verify_otel_trace,
    verify_signed_log_only,
)
from ..plugin import build_plugin
from ..runner import Run, run_case, run_same_key_cases
from ..search_catalog import Flight, LocalFlightCatalogSource

V, F, I = Verdict.VERIFIED, Verdict.FALSIFIED, Verdict.INSUFFICIENT


@pytest.fixture(scope="module")
def paired() -> dict[CheckpointPolicy, dict[str, Run]]:
    return {
        policy: asyncio.run(run_same_key_cases(policy=policy, evm=None, tcp=False))
        for policy in CheckpointPolicy
    }


def _assert_anchored_rejection(run: Run) -> None:
    snapshot = run.bundle.snapshot
    trust = run.trust
    assert snapshot is not None and compute_snapshot_pin(snapshot) == trust.expected_snapshot_pin
    assert all(
        verify_checkpoint_signature(r.checkpoint, trust.registry) for r in snapshot.registrations
    )
    signed = verify_signed_log_only(run.bundle.package, trust)
    assert (signed.status, signed.reason) == (V, "signed_log_signatures_and_dag_verified")
    assert verify_all(run.bundle, trust, plugins=(build_plugin(),)) == run.report
    assert (run.report.v_hist.status, run.report.v_hist.reason) == (F, "checkpoint_equivocation")
    assert run.report.v_bind.status == I
    diagnostic = replay_original_checkpoints(run.bundle, trust)
    assert (diagnostic.status, diagnostic.reason) == (F, "prefix_root_mismatch")

    # Positive control: the identical package must pass the full history and binding
    # checks if its own checkpoints are registered in the honest publication order.
    copies = {
        (p.scope.scope_id, cp.header.tree_size): cp
        for p in run.bundle.package.scopes
        for cp in p.checkpoints
    }
    assert len(copies) == len(snapshot.registrations)
    control = InMemoryAnchorBackend(domain=trust.domain)
    for record in snapshot.registrations:
        h = record.checkpoint.header
        _ = control.publish_checkpoint(copies[h.scope.scope_id, h.tree_size])
    own = control.snapshot(trust.task.task_id)
    report = verify_all(
        run.bundle.model_copy(update={"snapshot": own}),
        trust.model_copy(update={"expected_snapshot_pin": compute_snapshot_pin(own)}),
        plugins=(build_plugin(),),
    )
    assert report.v_hist.status == report.v_bind.status == V, report
    assert report.v_claim == run.report.v_claim


@pytest.mark.parametrize("policy", list(CheckpointPolicy))
def test_same_key_rewrite_fools_signed_log_but_fails_anchored(
    policy: CheckpointPolicy, paired: dict[CheckpointPolicy, dict[str, Run]]
) -> None:
    original, rewrite = paired[policy]["normal"], paired[policy]["same-key-rewrite"]
    report = verify_all(original.bundle, original.trust, plugins=(build_plugin(),))
    assert report.v_hist.status == report.v_claim.status == report.v_bind.status == V
    assert verify_signed_log_only(original.bundle.package, original.trust).status == V
    assert original.trust == rewrite.trust
    assert original.bundle.snapshot == rewrite.bundle.snapshot
    assert original.bundle.response_observation != rewrite.bundle.response_observation
    assert rewrite.report.v_claim.reason == "ticket_mismatch"
    registry = original.trust.registry
    assert {k.observer.actor_id for k in registry} == set(services.ACTORS)
    for before, after in zip(
        original.bundle.package.scopes, rewrite.bundle.package.scopes, strict=True
    ):
        assert before.scope.scope_id == after.scope.scope_id
        assert before.dag.root_hash != after.dag.root_hash
        assert before.checkpoints[-1].header.tree_root != after.checkpoints[-1].header.tree_root
        assert all(
            verify_receipt(n.event, n.receipt, registry, original.trust.context)
            for n in after.dag.nodes
        )
        assert all(cp.header.domain == original.trust.domain for cp in after.checkpoints)
    _assert_anchored_rejection(rewrite)


@pytest.mark.parametrize("policy", list(CheckpointPolicy))
def test_same_key_single_commitment_resigned_fails_anchored(
    policy: CheckpointPolicy, paired: dict[CheckpointPolicy, dict[str, Run]]
) -> None:
    original, edited = paired[policy]["normal"], paired[policy]["same-key-single-edit"]
    assert original.trust == edited.trust
    assert original.bundle.snapshot == edited.bundle.snapshot
    assert original.bundle.external_observations == edited.bundle.external_observations
    assert edited.report.v_claim.status == V
    old = {n.event.event_id: n for p in original.bundle.package.scopes for n in p.dag.nodes}
    new = {n.event.event_id: n for p in edited.bundle.package.scopes for n in p.dag.nodes}
    assert old.keys() == new.keys()
    # Exactly one raw event changes. The seal is a derived normalized disclosure.
    (changed,) = (
        n
        for key, n in new.items()
        if n.event.representation == Representation.RAW and n.event != old[key].event
    )
    assert changed.event.kind == EventKind.DECISION
    previous = old[changed.event.event_id]
    assert changed.receipt.signature != previous.receipt.signature
    assert (
        previous.event.model_copy(update={"raw_commitment": changed.event.raw_commitment})
        == changed.event
    )
    for run, node in ((original, previous), (edited, changed)):
        trace = run.telemetry["orchestrator"]
        assert isinstance(trace, list)
        (record,) = (
            r
            for r in trace
            if isinstance(r, dict) and r.get("vmas.event_id") == changed.event.event_id
        )
        assert record["vmas.commitment"] == node.event.raw_commitment
    opened, rejected = verify_openings(edited.bundle.package, edited.bundle.openings)
    assert not rejected
    selected = Flight.model_validate_json(opened[f"root/{changed.event.event_id}"].raw_bytes)
    assert selected == max(
        LocalFlightCatalogSource().search().flights, key=lambda f: f.round_trip_krw
    )
    _assert_anchored_rejection(edited)


class _Row(BaseModel):
    otel: AxisVerdict
    signed_log: AxisVerdict
    proposed: AxisVerdict
    v_claim: AxisVerdict
    v_bind: AxisVerdict
    original_checkpoints_replay: AxisVerdict | None = None


@pytest.mark.parametrize("policy", list(CheckpointPolicy))
def test_otel_vs_signed_log_vs_proposed_comparison(
    policy: CheckpointPolicy, paired: dict[CheckpointPolicy, dict[str, Run]]
) -> None:
    comparison = run_same_key_comparison(policy=policy)
    assert comparison["same_public_keys"] is comparison["root_hashes_differ"] is True
    assert comparison["policy"] == policy.value
    snapshot = paired[policy]["normal"].bundle.snapshot
    assert snapshot is not None and comparison["checkpoint_count"] == len(snapshot.registrations)
    cases = TypeAdapter(dict[str, _Row]).validate_json(json.dumps(comparison["cases"]))
    assert {
        name: (
            row.otel.status,
            row.signed_log.status,
            row.proposed.status,
            row.v_claim.status,
            row.v_bind.status,
        )
        for name, row in cases.items()
    } == {
        "normal": (V, V, V, V, V),
        "same-key-rewrite": (V, V, F, F, I),
        "same-key-single-edit": (V, V, F, V, I),
        "scope-omission": (V, I, I, V, I),
    }
    assert cases["scope-omission"].signed_log.reason == "missing_declared_scope"
    for name in ("same-key-rewrite", "same-key-single-edit"):
        assert cases[name].proposed.reason == "checkpoint_equivocation"
        assert cases[name].original_checkpoints_replay == AxisVerdict(
            status=F, reason="prefix_root_mismatch"
        )


@pytest.mark.parametrize("policy", list(CheckpointPolicy))
def test_same_key_rewrite_on_anvil(policy: CheckpointPolicy) -> None:
    with anvil_registry(ephemeral=True) as chain:
        run = asyncio.run(
            run_case(Scenario.SAME_KEY_REWRITE, policy=policy, evm=chain, tcp=True, otel=True)
        )
        assert run.trust.domain.registry_address == chain.registry_address
        # The off-chain alternate must not have submitted a second history to Anvil.
        assert (
            EvmIntegrityRegistryBackend(chain).snapshot(run.trust.task.task_id)
            == run.bundle.snapshot
        )
    assert verify_otel_trace(run.telemetry).status == V
    _assert_anchored_rejection(run)


def _replace_scope(package: ExecutionPackage, changed: ScopeProof) -> ExecutionPackage:
    scopes = tuple(changed if p.scope == changed.scope else p for p in package.scopes)
    return package.model_copy(update={"scopes": scopes})


def test_signed_log_checks_every_scope_and_disclosure(
    paired: dict[CheckpointPolicy, dict[str, Run]],
) -> None:
    original = paired[CheckpointPolicy.PER_EVENT]["normal"]
    package, trust = original.bundle.package, original.trust
    # A log can be checked without any snapshot pin.
    assert (
        verify_signed_log_only(
            package, trust.model_copy(update={"expected_snapshot_pin": None})
        ).status
        == V
    )
    for change in (
        {"task": trust.task.model_copy(update={"task_id": "different"})},
        {"context": trust.context.model_copy(update={"run_id": "different"})},
        {"execution_id": "different"},
        {"root_scope_id": "different"},
    ):
        assert verify_signed_log_only(package, trust.model_copy(update=change)).status == F

    last = trust.registry[-1].model_copy(update={"public_key_hex": "00" * 32})
    wrong_key = trust.model_copy(update={"registry": (*trust.registry[:-1], last)})
    assert verify_signed_log_only(package, wrong_key).status == F
    child = package.scopes[-1]
    nodes = child.dag.nodes
    receipt = nodes[-1].receipt.model_copy(update={"signature": "00" * 64})
    bad_node = nodes[-1].model_copy(update={"receipt": receipt})
    bad_dag = child.dag.model_copy(update={"nodes": (*nodes[:-1], bad_node)})
    checkpoints = child.checkpoints
    bad_cp = checkpoints[-1].model_copy(update={"signature_hex": "00" * 64})
    statements = child.statements
    exchanges = child.exchanges
    bad_statement = statements[-1].model_copy(update={"opening_hex": "01" * 32})
    bad_exchange = exchanges[-1].model_copy(update={"opening_hex": "02" * 32})
    for change, reason in (
        ({"dag": bad_dag}, "invalid_receipt"),
        ({"dag": child.dag.model_copy(update={"root_hash": "01" * 32})}, "dag_mismatch"),
        ({"checkpoints": (*checkpoints[:-1], bad_cp)}, "invalid_checkpoint_signature"),
        ({"statements": (*statements[:-1], bad_statement)}, "disclosure_opening_mismatch"),
        ({"exchanges": (*exchanges[:-1], bad_exchange)}, "disclosure_opening_mismatch"),
    ):
        verdict = verify_signed_log_only(
            _replace_scope(package, child.model_copy(update=change)), trust
        )
        assert (verdict.status, verdict.reason) == (F, reason)

    unclosed = build_dag(
        tuple((n.event, n.receipt) for n in nodes[:-1]), trust.context, trust.registry
    )
    for change in (
        {"dag": unclosed},
        {"checkpoints": checkpoints[:-1]},
        {"exchanges": exchanges[:-1]},
    ):
        assert (
            verify_signed_log_only(
                _replace_scope(package, child.model_copy(update=change)), trust
            ).status
            == I
        )

    other = paired[CheckpointPolicy.PER_EVENT]["same-key-rewrite"].bundle.package.scopes[0]
    mixed = other.model_copy(update={"checkpoints": package.scopes[0].checkpoints})
    verdict = verify_signed_log_only(_replace_scope(package, mixed), trust)
    assert (verdict.status, verdict.reason) == (F, "prefix_root_mismatch")


def test_signed_log_rejects_an_authentically_signed_wrong_seal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def incorrect_digest(_: SignedCheckpoint) -> str:
        return "00" * 32

    # Corrupt only seal construction before the actor signs it and closes the DAG.
    monkeypatch.setattr(services, "checkpoint_digest", incorrect_digest)
    run = asyncio.run(run_case(Scenario.NORMAL))
    verdict = verify_signed_log_only(run.bundle.package, run.trust)
    assert (verdict.status, verdict.reason) == (F, "execution_seal_closure_mismatch")


def test_otel_requires_correlated_actor_records(
    paired: dict[CheckpointPolicy, dict[str, Run]],
) -> None:
    telemetry = paired[CheckpointPolicy.PER_EVENT]["normal"].telemetry
    assert verify_otel_trace({**telemetry, "search": []}).status == I
    records = telemetry["search"]
    assert isinstance(records, list) and isinstance(records[0], dict)
    first = records[0]
    assert verify_otel_trace({**telemetry, "search": [{}]}).status == I
    assert (
        verify_otel_trace({**telemetry, "search": [{**first, "vmas.task_id": "unrelated"}]}).status
        == F
    )
    # A syntactically complete record with a changed payload remains observable.
    assert (
        verify_otel_trace(
            {**telemetry, "search": [{**first, "vmas.commitment": "11" * 32}, *records[1:]]}
        ).status
        == V
    )


class _CliReport(BaseModel):
    report: TriAxisReport


def test_export_replays_offline_without_signing_keys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seeds: list[bytes] = []
    secrets_hex: list[str] = []

    def actor_seed(size: int) -> bytes:
        seed = secrets.token_bytes(size)
        seeds.append(seed)
        return seed

    def private_token(size: int) -> str:
        token = secrets.token_hex(size)
        secrets_hex.append(token)
        return token

    monkeypatch.setattr(runner, "token_bytes", actor_seed)
    monkeypatch.setattr(runner, "token_hex", private_token)
    comparison = run_same_key_comparison(export_dir=tmp_path)
    assert len(seeds) == len(services.ACTORS)
    output = tmp_path / "same_key_rewrite"
    assert {path.name for path in output.iterdir()} == {
        "bundle.json",
        "trust.json",
        "expected.json",
        "comparison.json",
    }
    for path in output.iterdir():
        raw = path.read_text()
        assert all(seed.hex() not in raw and b64encode(seed).decode() not in raw for seed in seeds)
        assert all(secret not in raw for secret in secrets_hex)
        assert all(
            field not in raw
            for field in ('"seed"', '"seed_hex"', '"private_key"', '"private_key_hex"')
        )
    assert json.loads((output / "comparison.json").read_bytes()) == comparison
    bundle_path = output / "bundle.json"
    trust_path = output / "trust.json"
    bundle = EvidenceBundle.model_validate_json(bundle_path.read_bytes())
    trust = VerifierTrust.model_validate_json(trust_path.read_bytes())
    assert verify_signed_log_only(bundle.package, trust).status == V
    process = subprocess.run(
        [
            "vmas",
            "verify",
            "--bundle",
            str(bundle_path),
            "--trust",
            str(trust_path),
            "--plugin",
            "examples.flight_mas.plugin:build_plugin",
            "--json",
        ],
        env={**os.environ, "PYTHONPATH": str(Path.cwd())},
        check=False,
        capture_output=True,
    )
    replay = _CliReport.model_validate_json(process.stdout).report
    assert replay == verify_all(bundle, trust, plugins=(build_plugin(),))
    assert (replay.v_hist.status, replay.v_hist.reason, process.returncode) == (
        F,
        "checkpoint_equivocation",
        2,
    )
    assert json.loads((output / "expected.json").read_bytes()) == {
        "v_hist": replay.v_hist.status,
        "v_bind": replay.v_bind.status,
        "v_claim": replay.v_claim.status,
        "exit_code": process.returncode,
    }


def test_rewrite_stays_separate_from_existing_suite() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "examples.flight_mas.runner", "--scenario", "suite"],
        capture_output=True,
        check=True,
    )
    rows = TypeAdapter(list[dict[str, object]]).validate_json(result.stdout)
    assert [row["scenario"] for row in rows] == [
        "normal",
        "ticket-substitution",
        "false-completion",
        "concealment",
        "candidate-injection",
        "history-tamper",
        "scope-omission",
    ]
