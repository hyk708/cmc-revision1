import os
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import override

import pytest
from pydantic import TypeAdapter
from typer.testing import CliRunner

from verifiable_mas.anchor import CheckpointPolicy, EvmConfig, compute_snapshot_pin
from verifiable_mas.cli.main import app
from verifiable_mas.cli.schemas import (
    CliDemoOutput,
    CliInspectOutput,
    CliSnapshotOutput,
    CliVerifyOutput,
)
from verifiable_mas.core import ChainSnapshot, Verdict
from verifiable_mas.verify import (
    AxisVerdict,
    ClaimEvaluator,
    EventOpening,
    EvidenceBundle,
    OpenedPayload,
    VerifierPlugin,
    VerifierTrust,
)

pytest_plugins = ("anchor.test_evm_anvil",)


class PayloadEvaluator(ClaimEvaluator):
    name: str = "test_payload"

    @override
    def evaluate(
        self, bundle: EvidenceBundle, trust: VerifierTrust, openings: Mapping[str, OpenedPayload]
    ) -> AxisVerdict:
        if not openings:
            raise ValueError("missing test payload")
        return AxisVerdict(
            status=Verdict.VERIFIED,
            reason="opened_payload_present",
            details={"applicable": True, "evidence_status": "valid"},
        )


def payload_plugin() -> VerifierPlugin:
    print("initializing test plugin")
    return VerifierPlugin(claim_evaluators=(PayloadEvaluator(),))


def empty_plugin() -> VerifierPlugin:
    return VerifierPlugin()


def run(args: list[str], code: int = 0) -> str:
    result = CliRunner().invoke(app, args, catch_exceptions=False)
    assert result.exit_code == code, result.output
    return result.stdout


def check_demo(output: str, backend: str, policy: CheckpointPolicy) -> CliDemoOutput:
    demo = CliDemoOutput.model_validate_json(output)
    assert demo.all_passed and demo.backend == backend and demo.policy == policy
    assert {
        s.scenario: (s.report.v_hist.status, s.report.v_bind.status) for s in demo.scenarios
    } == {
        "normal": (Verdict.VERIFIED, Verdict.VERIFIED),
        "history-tamper": (Verdict.FALSIFIED, Verdict.INSUFFICIENT),
        "scope-omission": (Verdict.INSUFFICIENT, Verdict.INSUFFICIENT),
    }
    assert all(s.expected_passed for s in demo.scenarios)
    return demo


@pytest.mark.parametrize("policy", list(CheckpointPolicy))
def test_memory_demo(policy: CheckpointPolicy) -> None:
    _ = check_demo(run(["demo", "--policy", policy]), "memory", policy)


@pytest.fixture
def normal(tmp_path: Path) -> Path:
    _ = run(["demo", "--export-dir", str(tmp_path)])
    return tmp_path / "normal"


def test_verify_plugins(normal: Path) -> None:
    path = normal / "bundle.json"
    args = ["verify", "--bundle", str(path), "--trust", str(normal / "trust.json")]
    verified = CliVerifyOutput.model_validate_json(run(args))
    assert verified.report.v_hist.status == verified.report.v_bind.status == Verdict.VERIFIED
    assert verified.report.v_claim.reason == "no_claim_evaluator"
    with_plugin = CliVerifyOutput.model_validate_json(
        run([*args, "--plugin", __name__ + ":payload_plugin"])
    )
    assert with_plugin.report.v_claim.status == Verdict.VERIFIED
    plugin_args = [*args, "--plugin", __name__ + ":empty_plugin"]
    assert (
        CliVerifyOutput.model_validate_json(run(plugin_args, 3)).report.v_claim.status
        == Verdict.INSUFFICIENT
    )
    assert (
        CliVerifyOutput.model_validate_json(
            run([*plugin_args, "--plugin", __name__ + ":payload_plugin"])
        ).report.v_claim.status
        == Verdict.VERIFIED
    )


def test_console_script_loads_plugin_from_cwd(normal: Path, tmp_path: Path) -> None:
    _ = (tmp_path / "local_plugin.py").write_text(
        "from verifiable_mas.verify import VerifierPlugin as build_plugin\n"
    )
    env = os.environ.copy()
    _ = env.pop("PYTHONPATH", None)
    result = subprocess.run(
        [
            str(Path(sys.executable).with_name("vmas")),
            "verify",
            "--bundle",
            str(normal / "bundle.json"),
            "--trust",
            str(normal / "trust.json"),
            "--plugin",
            "local_plugin:build_plugin",
            "--json",
        ],
        check=False,
        env=env,
        cwd=tmp_path,
        capture_output=True,
    )
    assert result.returncode == 3, result.stderr
    report = CliVerifyOutput.model_validate_json(result.stdout).report
    assert report.v_claim.status == Verdict.INSUFFICIENT
    assert report.v_hist.status == report.v_bind.status == Verdict.VERIFIED


def test_inspect(normal: Path) -> None:
    path = normal / "bundle.json"
    evidence = EvidenceBundle.model_validate_json(path.read_bytes())
    verified = CliVerifyOutput.model_validate_json(
        run(["verify", "--bundle", str(path), "--trust", str(normal / "trust.json")])
    )
    inspect_args = ["inspect", "--package", str(normal / "package.json")]
    info = CliInspectOutput.model_validate_json(run(inspect_args))
    assert info.scope_count == 2 and info.disclosure_stats.opened_events == 0
    assert info.event_count == sum(len(s.dag.nodes) for s in evidence.package.scopes)
    assert info.checkpoint_count == sum(len(s.checkpoints) for s in evidence.package.scopes)
    assert {s.scope_id: s.parent_scope_id for s in info.scopes} == {
        p.scope.scope_id: p.scope.parent_scope_id for p in evidence.package.scopes
    }
    opening_file = normal / "openings.json"
    _ = opening_file.write_bytes(TypeAdapter(tuple[EventOpening, ...]).dump_json(evidence.openings))
    info = CliInspectOutput.model_validate_json(
        run([*inspect_args, "--openings", str(opening_file)])
    )
    assert info.disclosure_stats == verified.disclosure_stats
    assert info.disclosure_stats.opened_events == 1 and info.disclosure_stats.opened_bytes > 0


def test_verify_exit_codes(normal: Path) -> None:
    path = normal / "bundle.json"
    args = ["verify", "--bundle", str(path), "--trust", str(normal / "trust.json")]
    evidence = EvidenceBundle.model_validate_json(path.read_bytes())

    def replace(**updates: object) -> None:
        _ = path.write_text(evidence.model_copy(update=updates).model_dump_json())

    replace(response_observation=None)
    assert (
        CliVerifyOutput.model_validate_json(run(args)).report.v_bind.status == Verdict.INSUFFICIENT
    )
    replace(snapshot=None)
    assert (
        CliVerifyOutput.model_validate_json(run(args, 3)).report.v_hist.status
        == Verdict.INSUFFICIENT
    )
    observation = evidence.response_observation
    assert observation is not None
    replace(response_observation=observation.model_copy(update={"body_base64": ""}))
    assert (
        CliVerifyOutput.model_validate_json(run(args, 2)).report.v_bind.status == Verdict.FALSIFIED
    )
    replace(response_observation=observation.model_copy(update={"body_base64": ""}), openings=())
    mixed = CliVerifyOutput.model_validate_json(
        run([*args, "--plugin", __name__ + ":payload_plugin"], 2)
    )
    assert (
        mixed.report.v_bind.status == Verdict.FALSIFIED
        and mixed.report.v_claim.status == Verdict.ERROR
    )
    replace(openings=())
    assert (
        CliVerifyOutput.model_validate_json(
            run([*args, "--plugin", __name__ + ":payload_plugin"], 1)
        ).report.v_claim.status
        == Verdict.ERROR
    )


def test_verify_rejects_bad_arguments() -> None:
    result = CliRunner().invoke(app, ["verify", "--unexpected"])
    assert result.exit_code == 1 and not result.stdout
    assert "--unexpected" in result.stderr


@pytest.mark.parametrize("spec", ["missing.module:factory", "malformed", __name__ + ":run"])
def test_invalid_plugin(normal: Path, spec: str) -> None:
    result = CliRunner().invoke(
        app,
        [
            "verify",
            "--bundle",
            str(normal / "bundle.json"),
            "--trust",
            str(normal / "trust.json"),
            "--plugin",
            spec,
        ],
    )
    assert result.exit_code == 1 and not result.stdout
    assert spec in result.stderr


def test_anvil_demo_snapshot(
    registry: EvmConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert registry.private_key_hex is not None
    monkeypatch.setenv("VMAS_TEST_KEY", registry.private_key_hex)
    options = [
        "--rpc-url",
        registry.rpc_url,
        "--registry",
        registry.registry_address,
        "--chain-id",
        str(registry.chain_id),
        "--code-hash",
        registry.runtime_code_sha256,
    ]
    demo = check_demo(
        run(
            ["demo", *options, "--private-key-env", "VMAS_TEST_KEY", "--export-dir", str(tmp_path)]
        ),
        "evm",
        CheckpointPolicy.PER_EVENT,
    )
    bundle = EvidenceBundle.model_validate_json((tmp_path / "normal/bundle.json").read_bytes())
    snap = bundle.snapshot
    assert snap is not None
    out = tmp_path / "snapshot.json"
    summary = CliSnapshotOutput.model_validate_json(
        run(
            [
                "anchor",
                "snapshot",
                *options,
                "--task-id",
                bundle.package.task.task_id,
                "--block-number",
                str(snap.block_number),
                "--out",
                str(out),
            ]
        )
    )
    assert ChainSnapshot.model_validate_json(out.read_bytes()) == snap
    assert summary.snapshot_pin == compute_snapshot_pin(snap)
    assert summary.block_hash == snap.block_hash and summary.snapshot_path == str(out)
    normal_run = next(s for s in demo.scenarios if s.scenario == "normal")
    assert summary.registration_count == normal_run.checkpoint_count > 0
