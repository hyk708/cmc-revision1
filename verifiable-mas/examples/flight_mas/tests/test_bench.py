import subprocess
import sys
from pathlib import Path
from statistics import mean, median, stdev

from pytest import CaptureFixture

from verifiable_mas.anchor import CheckpointPolicy
from verifiable_mas.core import Verdict
from verifiable_mas.verify import EvidenceBundle, VerifierTrust, verify_all

from ..bench import Range, Results
from ..plugin import build_plugin


def test_single_measurement() -> None:
    assert Range.from_values([7]) == Range(n=1, mean=7, std=0, iqr=0, min=7, median=7, max=7)


def test_policy_costs(tmp_path: Path, capsys: CaptureFixture[str]) -> None:
    output = tmp_path / "bench.json"
    process = subprocess.run(
        [
            sys.executable,
            "-m",
            "examples.flight_mas.bench",
            "--llm-provider",
            "mock",
            "--repetitions",
            "2",
            "--backend",
            "anvil",
            "--transport",
            "asgi",
            "--export-dir",
            str(tmp_path),
            "--out",
            str(output),
        ],
        check=True,
        capture_output=True,
    )
    assert process.stdout == output.read_bytes()
    results = Results.model_validate_json(process.stdout)
    assert set(results.policies) == set(CheckpointPolicy)
    counts: dict[CheckpointPolicy, list[tuple[int, int, int]]] = {}
    for policy, group in results.policies.items():
        assert [run.repetition for run in group.runs] == [1, 2]
        counts[policy] = []
        for run in group.runs:
            assert run.checkpoint_count == len({tx.tx_hash for tx in run.transactions}) > 0
            assert run.total_gas_used == sum(tx.gas_used for tx in run.transactions) > 0
            assert run.total_calldata_bytes == sum(tx.calldata_bytes for tx in run.transactions) > 0
            stages = (
                run.llm_ms,
                run.offchain_record_ms,
                run.onchain_anchor_ms,
                run.offline_verify_ms,
            )
            assert min(stages) > 0
            assert run.total_ms >= sum(stages)
            assert (
                run.report.v_claim.status
                == run.report.v_hist.status
                == run.report.v_bind.status
                == Verdict.VERIFIED
            )
            counts[policy].append(
                (run.checkpoint_count, run.total_gas_used, run.total_calldata_bytes)
            )
        costs = [run.total_gas_used for run in group.runs]
        summary = group.summary["total_gas_used"]
        assert summary.n == len(costs)
        assert summary.mean == mean(costs)
        assert summary.std == stdev(costs)
        assert summary.iqr == (max(costs) - min(costs)) / 2
        assert (summary.min, summary.median, summary.max) == (min(costs), median(costs), max(costs))
        pair = tmp_path / policy
        bundle = EvidenceBundle.model_validate_json((pair / "bundle.json").read_bytes())
        trust = VerifierTrust.model_validate_json((pair / "trust.json").read_bytes())
        first = group.runs[0]
        assert trust.checkpoint_policy == policy
        assert trust.execution_id == first.execution_id
        assert verify_all(bundle, trust, plugins=(build_plugin(),)) == first.report
        assert bundle.snapshot is not None
        assert [reg.publication.tx_hash for reg in bundle.snapshot.registrations] == [
            tx.tx_hash for tx in first.transactions
        ]
        with capsys.disabled():
            print(
                f"\n{policy} (checkpoints, gas, calldata B): {counts[policy]} | VERIFIED/VERIFIED/VERIFIED"
            )
    for repetition in range(2):
        for metric in range(3):
            assert (
                counts[CheckpointPolicy.PER_EVENT][repetition][metric]
                > counts[CheckpointPolicy.TRANSITION][repetition][metric]
                > counts[CheckpointPolicy.SCOPE_CLOSE][repetition][metric]
            )
