import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path
from statistics import mean, median, stdev

import httpx
import pytest
from pytest import CaptureFixture

from verifiable_mas.anchor import CheckpointPolicy
from verifiable_mas.core import Verdict
from verifiable_mas.verify import EvidenceBundle, VerifierTrust, verify_all

from .. import bench
from ..attacks import Scenario
from ..bench import Range, Results
from ..plugin import build_plugin
from ..runner import Run, run_case
from ..timings import Stage, StageTimings


def test_single_measurement() -> None:
    assert Range.from_values([7]) == Range(n=1, mean=7, std=0, iqr=0, min=7, median=7, max=7)


def test_retry_discards_failed_timings_and_cools_down_between_runs(
    monkeypatch: pytest.MonkeyPatch, capsys: CaptureFixture[str]
) -> None:
    sleeps: list[float] = []
    attempts: list[StageTimings] = []

    async def flaky(
        scenario: Scenario, *, policy: CheckpointPolicy, timings: StageTimings, **_kwargs: object
    ) -> Run:
        attempts.append(timings)
        if len(attempts) == 1:
            timings.nanoseconds[Stage.LLM] = 10**12
            raise httpx.ReadTimeout("sensitive details")
        return await run_case(scenario, policy=policy)

    def no_costs(*_args: object) -> list[bench.PublicationCost]:
        return []

    argv = ["bench", "--policies=scope_close", "--repetitions=2"]
    argv.extend(["--max-transient-retries=1", "--cooldown-seconds=0.5"])
    monkeypatch.setattr(sys, "argv", argv)
    monkeypatch.setattr(bench, "sleep", sleeps.append)
    monkeypatch.setattr(bench, "anvil_registry", nullcontext)
    monkeypatch.setattr(bench, "run_case", flaky)
    monkeypatch.setattr(bench, "publication_costs", no_costs)
    bench.main()
    output = capsys.readouterr()
    assert output.err == "retry repetition=1 policy=scope_close attempt=1 status=transport\n"
    runs = Results.model_validate_json(output.out).policies[CheckpointPolicy.SCOPE_CLOSE].runs
    assert [r.repetition for r in runs] == [1, 2]
    assert [r.llm_ms for r in runs] == [t.milliseconds(Stage.LLM) for t in attempts[1:]]
    assert len(set(attempts)) == 3
    assert sleeps == [2.0, 0.5]


@pytest.mark.parametrize(
    "status,limit,expected",
    [
        (503, 2, [2.0, 4.0]),
        (500, 1, [2.0]),
        (502, 1, [2.0]),
        (504, 1, [2.0]),
        (429, 6, [2.0, 4.0, 8.0, 16.0, 30.0, 30.0]),
        (429, 0, []),
        (401, 2, []),
    ],
)
def test_retry_exhaustion_and_fail_fast(
    status: int,
    limit: int,
    expected: list[float],
    monkeypatch: pytest.MonkeyPatch,
    capsys: CaptureFixture[str],
) -> None:
    sleeps: list[float] = []
    calls = 0

    def unavailable() -> None:
        nonlocal calls
        calls += 1
        request = httpx.Request("POST", "https://example.invalid/private")
        _ = httpx.Response(status, request=request).raise_for_status()

    argv = ["bench", "--policies", "per_event"]
    if limit:
        argv.extend(["--max-transient-retries", str(limit)])
    monkeypatch.setattr(sys, "argv", argv)
    monkeypatch.setattr(bench, "anvil_registry", unavailable)
    monkeypatch.setattr(bench, "sleep", sleeps.append)
    with pytest.raises(httpx.HTTPStatusError) as exc:
        bench.main()
    assert exc.value.response.status_code == status
    assert calls == 1 + len(expected)
    assert sleeps == expected
    assert capsys.readouterr().err.splitlines() == [
        f"retry repetition=1 policy=per_event attempt={i} status={status}" for i in range(1, calls)
    ]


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
