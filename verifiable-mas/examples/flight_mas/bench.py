import argparse
import asyncio
import sys
from collections.abc import Sequence
from math import isfinite
from pathlib import Path
from statistics import mean, median, quantiles, stdev
from time import perf_counter_ns, sleep

import httpx
from pydantic import BaseModel, Field, TypeAdapter

from verifiable_mas.anchor import CheckpointPolicy, EvmConfig
from verifiable_mas.core import ChainSnapshot
from verifiable_mas.verify import TriAxisReport

from .anvil import anvil_registry
from .attacks import Scenario
from .llm import LLMClient
from .runner import ModelOptions, Run, add_model_options, model_client, run_case
from .timings import Stage, StageTimings


class _Receipt(BaseModel):
    transactionHash: str
    blockHash: str
    status: str
    gasUsed: str


class _Transaction(BaseModel):
    hash: str
    to: str
    blockHash: str
    input: str = Field(pattern=r"^0x(?:[a-fA-F0-9]{2})+$")


class _RpcResult[T: BaseModel](BaseModel):
    id: int
    result: T


def rpc[T: BaseModel](client: httpx.Client, method: str, tx: str, schema: type[_RpcResult[T]]) -> T:
    response = client.post("", json={"id": 1, "jsonrpc": "2.0", "method": method, "params": [tx]})
    _ = response.raise_for_status()
    result = schema.model_validate_json(response.content)
    if result.id != 1:
        raise ValueError("unexpected JSON-RPC request ID")
    return result.result


class PublicationCost(BaseModel):
    tx_hash: str
    gas_used: int
    calldata_bytes: int


def publication_costs(evm: EvmConfig, snapshot: ChainSnapshot) -> list[PublicationCost]:
    costs: list[PublicationCost] = []
    seen: set[str] = set()
    with httpx.Client(base_url=evm.rpc_url, timeout=evm.timeout_seconds, trust_env=False) as client:
        for registration in snapshot.registrations:
            publication = registration.publication
            tx_hash = publication.tx_hash.lower()
            receipt = rpc(client, "eth_getTransactionReceipt", tx_hash, _RpcResult[_Receipt])
            tx = rpc(client, "eth_getTransactionByHash", tx_hash, _RpcResult[_Transaction])
            if (
                tx_hash in seen
                or receipt.transactionHash.lower() != tx_hash
                or tx.hash.lower() != tx_hash
                or tx.to.lower() != evm.registry_address.lower()
                or receipt.blockHash.lower() != publication.block_hash.lower()
                or tx.blockHash.lower() != publication.block_hash.lower()
                or int(receipt.status, 16) != 1
            ):
                raise ValueError(f"registration and transaction disagree for {tx_hash}")
            seen.add(tx_hash)
            costs.append(
                PublicationCost(
                    tx_hash=tx_hash,
                    gas_used=int(receipt.gasUsed, 16),
                    calldata_bytes=len(bytes.fromhex(tx.input[2:])),
                )
            )
    return costs


class Metrics(BaseModel):
    checkpoint_count: int
    total_gas_used: int
    total_calldata_bytes: int
    llm_ms: float
    offchain_record_ms: float
    onchain_anchor_ms: float
    offline_verify_ms: float
    total_ms: float


class Measurement(Metrics):
    repetition: int
    execution_id: str
    report: TriAxisReport
    transactions: list[PublicationCost]


class Range(BaseModel):
    n: int
    mean: float
    std: float
    iqr: float
    min: int | float
    median: int | float
    max: int | float

    @classmethod
    def from_values(cls, values: Sequence[int | float]) -> "Range":
        n = len(values)
        if not n:
            raise ValueError("empty measurement series")
        iqr = 0.0
        if n >= 2:
            q1, _, q3 = quantiles(values, n=4, method="inclusive")
            iqr = q3 - q1
        return cls(
            n=n,
            mean=mean(values),
            std=stdev(values) if n >= 2 else 0.0,
            iqr=iqr,
            min=min(values),
            median=median(values),
            max=max(values),
        )


class PolicyResults(BaseModel):
    runs: list[Measurement] = Field(default_factory=list)
    summary: dict[str, Range] = Field(default_factory=dict)

    def summarize(self) -> None:
        fields = set(Metrics.model_fields)
        numeric_fields = TypeAdapter(dict[str, int | float])
        rows = [numeric_fields.validate_python(run.model_dump(include=fields)) for run in self.runs]
        for name in Metrics.model_fields:
            values = [row[name] for row in rows]
            self.summary[name] = Range.from_values(values)


class Results(BaseModel):
    schema_version: int = 1
    llm_provider: str
    llm_model: str | None
    search_source: str
    transport: str
    backend: str = "anvil"
    repetitions: int
    policies: dict[CheckpointPolicy, PolicyResults]


class BenchOptions(ModelOptions):
    max_transient_retries: int = 0
    cooldown_seconds: float = 0.0
    policies: str
    repetitions: int
    export_dir: Path | None
    out: Path | None
    transport: str
    backend: str


def _measure_once(
    args: BenchOptions, llm: LLMClient | None, repetition: int, policy: CheckpointPolicy
) -> tuple[Measurement, Run]:
    with anvil_registry() as evm:
        times = StageTimings()
        with times.watch():
            start = perf_counter_ns()
            run = asyncio.run(
                run_case(
                    Scenario.NORMAL,
                    evm=evm,
                    policy=policy,
                    tcp=args.transport == "tcp",
                    llm=llm,
                    search_source=args.search_source,
                    timings=times,
                )
            )
            total_ms = (perf_counter_ns() - start) / 1_000_000
        snapshot = run.bundle.snapshot
        if snapshot is None or not snapshot.registrations or snapshot.ignored_registration_count:
            raise ValueError("missing or incomplete task snapshot")
        costs = publication_costs(evm, snapshot)
    row = Measurement(
        repetition=repetition,
        execution_id=run.trust.execution_id,
        checkpoint_count=len(snapshot.registrations),
        total_gas_used=sum(t.gas_used for t in costs),
        total_calldata_bytes=sum(t.calldata_bytes for t in costs),
        llm_ms=times.milliseconds(Stage.LLM),
        offchain_record_ms=times.milliseconds(Stage.RECORD),
        onchain_anchor_ms=times.milliseconds(Stage.ANCHOR),
        offline_verify_ms=times.milliseconds(Stage.VERIFY),
        total_ms=total_ms,
        transactions=costs,
        report=run.report,
    )
    return row, run


def _measure(
    args: BenchOptions, llm: LLMClient | None, repetition: int, policy: CheckpointPolicy
) -> tuple[Measurement, Run]:
    attempt = 0
    delay = 2.0
    while True:
        try:
            return _measure_once(args, llm, repetition, policy)
        except (httpx.HTTPStatusError, httpx.TransportError) as exc:
            if attempt >= args.max_transient_retries:
                raise
            status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
            # TCP actors surface an upstream provider error as a local HTTP 500.
            if status is not None and status not in {429, 500, 502, 503, 504}:
                raise
            attempt += 1
            print(
                f"retry repetition={repetition} policy={policy.value}",
                f"attempt={attempt} status={status or 'transport'}",
                file=sys.stderr,
            )
            sleep(delay)
            delay = min(30.0, delay * 2)


def main() -> None:
    p = argparse.ArgumentParser(description="Measure flight checkpoint policies on Anvil")
    add_model_options(p, key_env="VMAS_CLOUD_API_KEY")
    _ = p.add_argument("--transport", choices=("asgi", "tcp"), default="asgi")
    _ = p.add_argument("--backend", choices=("anvil",), default="anvil")
    _ = p.add_argument("--policies", default=",".join(CheckpointPolicy))
    _ = p.add_argument("--repetitions", type=int, default=5)
    _ = p.add_argument(
        "--max-transient-retries",
        type=int,
        default=0,
        help="Retries per failed policy run for transport errors and HTTP 429/500/502/503/504",
    )
    _ = p.add_argument(
        "--cooldown-seconds",
        type=float,
        default=0.0,
        help="Seconds to wait between completed policy runs",
    )
    _ = p.add_argument("--export-dir", type=Path)
    _ = p.add_argument("--out", type=Path)
    args = BenchOptions.model_validate(vars(p.parse_args()))
    try:
        policies = [CheckpointPolicy(s.strip()) for s in args.policies.split(",")]
    except ValueError as exc:
        p.error(str(exc))
    if args.repetitions < 1 or len(set(policies)) != len(policies):
        p.error("use a positive repetition count and distinct policies")
    if args.max_transient_retries < 0:
        p.error("--max-transient-retries must be nonnegative")
    if not isfinite(args.cooldown_seconds) or args.cooldown_seconds < 0:
        p.error("--cooldown-seconds must be finite and nonnegative")
    llm = model_client(args, p)
    result = Results(
        llm_provider=args.llm_provider,
        llm_model=args.llm_model if llm else None,
        search_source=args.search_source,
        transport=args.transport,
        repetitions=args.repetitions,
        policies={policy: PolicyResults() for policy in policies},
    )
    for repetition in range(1, args.repetitions + 1):
        for policy in policies:
            if args.cooldown_seconds and (repetition > 1 or policy != policies[0]):
                sleep(args.cooldown_seconds)
            row, run = _measure(args, llm, repetition, policy)
            result.policies[policy].runs.append(row)
            if repetition == 1 and args.export_dir:
                directory = args.export_dir / policy.value
                directory.mkdir(parents=True, exist_ok=True)
                _ = (directory / "bundle.json").write_text(run.bundle.model_dump_json() + "\n")
                _ = (directory / "trust.json").write_text(run.trust.model_dump_json() + "\n")
    for group in result.policies.values():
        group.summarize()
    output = result.model_dump_json(indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        _ = args.out.write_text(output + "\n")
    print(output)


if __name__ == "__main__":
    main()
