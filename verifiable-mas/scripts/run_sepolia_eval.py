"""Measure the flight MAS on a fresh local Anvil or an explicitly selected Sepolia account.

Confirmation time spans the first broadcast attempt through the canonical receipt check.
Policy wall time includes the flight workflow, snapshot confirmation and in-process verification.
The totals include deployment when applicable, counting creation bytecode as transaction input.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import logging
import os
import re
import subprocess
import sys
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from select import select
from threading import Lock
from time import perf_counter
from types import TracebackType
from typing import TYPE_CHECKING, Final, Literal, Protocol, cast

import httpx
from eth_account import Account
from eth_account.signers.local import LocalAccount
from pydantic import BaseModel, Field, JsonValue, ValidationError

from verifiable_mas.anchor import (
    AnchorError,
    CheckpointPolicy,
    DeployResult,
    EvmConfig,
    EvmIntegrityRegistryBackend,
    deploy_integrity_registry_detailed,
)
from verifiable_mas.anchor.evm import (
    AccountQuote,
    Address,
    FeeQuote,
    account_quote,
    monitor_transactions,
)
from verifiable_mas.cli.schemas import CliVerifyOutput, RegistryArtifact
from verifiable_mas.core import Verdict
from verifiable_mas.verify import TriAxisReport

if TYPE_CHECKING:
    from examples.flight_mas.runner import Run

ROOT: Final = Path(__file__).resolve().parents[1]
SEPOLIA: Final = 11_155_111
ANVIL: Final = 31_337
WEI: Final = 10**18
DEPLOY_GAS: Final = 400_000
POLICY_GAS: Final = {
    CheckpointPolicy.SCOPE_CLOSE: 1_300_000,
    CheckpointPolicy.TRANSITION: 9_500_000,
    CheckpointPolicy.PER_EVENT: 14_000_000,
}


class EvaluationError(RuntimeError):
    """Only diagnostic messages safe to print, without paths, credentials or provider data."""


class Options(BaseModel):
    out_dir: Path
    dry_run_anvil: bool
    rpc_url_env: str | None
    private_key_env: str | None
    confirmations: int = Field(ge=1)
    poll_interval: float = Field(gt=0, allow_inf_nan=False)
    timeout: float = Field(gt=0, allow_inf_nan=False)
    log_chunk_size: int = Field(gt=0)
    max_budget_eth: Decimal = Field(gt=0, max_digits=36, decimal_places=18, allow_inf_nan=False)
    policies: tuple[CheckpointPolicy, ...]
    registry: Address | None
    from_block: int | None = Field(ge=0)
    include_same_key_rewrite: bool


def parse_options(argv: Sequence[str] | None = None) -> Options:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    _ = mode.add_argument("--dry-run-anvil", action="store_true")
    _ = mode.add_argument("--rpc-url-env", metavar="ENV", help="Sepolia RPC environment variable")
    _ = parser.add_argument("--private-key-env", metavar="ENV")
    _ = parser.add_argument("--out-dir", type=Path, required=True)
    _ = parser.add_argument("--confirmations", type=int, help="Default 2 on Sepolia, 1 on Anvil")
    _ = parser.add_argument(
        "--poll-interval", type=float, help="Seconds, default 2 on Sepolia, 0.1 on Anvil"
    )
    _ = parser.add_argument("--timeout", type=float, default=180.0)
    _ = parser.add_argument("--log-chunk-size", type=int, default=2000)
    _ = parser.add_argument("--max-budget-eth", default="0.045")
    _ = parser.add_argument("--policies", default=",".join(POLICY_GAS))
    _ = parser.add_argument("--registry", help="Existing registry address, requires --from-block")
    _ = parser.add_argument("--from-block", type=int, help="Deployment block for --registry")
    _ = parser.add_argument("--include-same-key-rewrite", action="store_true")
    args = dict[str, object](vars(parser.parse_args(argv)))
    dry = bool(args["dry_run_anvil"])
    if dry and (args["private_key_env"] or args["registry"] or args["from_block"] is not None):
        parser.error("Anvil dry runs always use a new ephemeral key and registry")
    if not dry and not args["private_key_env"]:
        parser.error("--rpc-url-env requires --private-key-env")
    if (args["registry"] is None) != (args["from_block"] is None):
        parser.error("supply --registry and --from-block together")
    if args["confirmations"] is None:
        args["confirmations"] = 1 if dry else 2
    if args["poll_interval"] is None:
        args["poll_interval"] = 0.1 if dry else 2.0
    try:
        requested = [CheckpointPolicy(name.strip()) for name in str(args["policies"]).split(",")]
    except ValueError:
        parser.error(
            "--policies must be a comma-separated list of scope_close, transition, per_event"
        )
    if len(requested) != len(set(requested)):
        parser.error("duplicate checkpoint policy")
    args["policies"] = tuple(policy for policy in POLICY_GAS if policy in requested)
    try:
        return Options.model_validate(args)
    except ValidationError as exc:
        fields = ", ".join(str(e["loc"][0]) for e in exc.errors(include_input=False))
        parser.error(f"invalid values for {fields}")


def eth(wei: int) -> str:
    return format(Decimal(wei) / WEI, "f")


class Budget(BaseModel):
    balance_wei: int
    max_budget_wei: int
    estimated_gas: int
    estimated_wei: int
    fees: FeeQuote

    def describe(self) -> str:
        return (
            f"{self.estimated_gas:,} gas at up to {self.fees.max_fee_per_gas:,} wei/gas, "
            f"estimated {eth(self.estimated_wei)} ETH, budget {eth(self.max_budget_wei)} ETH, "
            f"balance {eth(self.balance_wei)} ETH, "
            f"required with 20% reserve {eth((self.estimated_wei * 6 + 4) // 5)} ETH"
        )


def check_budget(options: Options, quote: AccountQuote, *, extra_gas: int = 0) -> Budget:
    if quote.chain_id != (ANVIL if options.dry_run_anvil else SEPOLIA):
        raise EvaluationError("Unexpected chain ID. No transaction sent.")
    gas = sum(POLICY_GAS[p] for p in options.policies) + extra_gas
    if options.registry is None:
        gas += DEPLOY_GAS
    budget = Budget(
        balance_wei=quote.balance_wei,
        max_budget_wei=int(options.max_budget_eth * WEI),
        estimated_gas=gas,
        estimated_wei=gas * quote.fees.max_fee_per_gas,
        fees=quote.fees,
    )
    if (
        budget.estimated_wei > budget.max_budget_wei
        or 5 * budget.balance_wei < 6 * budget.estimated_wei
    ):
        raise EvaluationError(f"Budget guard stopped before broadcast. {budget.describe()}.")
    return budget


class Transaction(BaseModel):
    tx_hash: str
    block_number: int
    block_hash: str
    gas_used: int
    gas_limit: int
    calldata_bytes: int
    max_fee_per_gas_wei: int
    effective_gas_price_wei: int | None
    confirmation_seconds: float


@dataclass(frozen=True)
class Pending:
    started: float
    gas_limit: int
    fee_cap: int
    calldata_bytes: int


class SpendingGuard:
    """Reserve each signed maximum until its receipt establishes the actual charge."""

    def __init__(self, chain_id: int, budget: Budget) -> None:
        self.chain_id: int = chain_id
        self.remaining: int = min(budget.max_budget_wei, budget.balance_wei * 5 // 6)
        self.transactions: list[Transaction] = []
        self._pending: dict[str, Pending] = {}
        self._lock: Lock = Lock()

    def before_broadcast(
        self,
        tx_hash: str,
        *,
        chain_id: int,
        gas_limit: int,
        max_fee_per_gas: int,
        calldata_bytes: int,
    ) -> None:
        with self._lock:
            if chain_id != self.chain_id:
                raise EvaluationError("Chain ID changed before broadcast.")
            reserve = gas_limit * max_fee_per_gas
            if reserve > self.remaining:
                raise EvaluationError(
                    f"Budget guard refused the next transaction. Signed maximum {eth(reserve)} ETH "
                    + f"exceeds the remaining {eth(self.remaining)} ETH."
                )
            self.remaining -= reserve
            self._pending[tx_hash] = Pending(
                perf_counter(), gas_limit, max_fee_per_gas, calldata_bytes
            )

    def confirmed(
        self,
        tx_hash: str,
        *,
        block_number: int,
        block_hash: str,
        gas_used: int,
        effective_gas_price: int | None,
    ) -> None:
        ended = perf_counter()
        with self._lock:
            tx = self._pending.pop(tx_hash)
            price = tx.fee_cap if effective_gas_price is None else effective_gas_price
            if not 0 < gas_used <= tx.gas_limit or not 0 <= price <= tx.fee_cap:
                raise EvaluationError("Receipt exceeds the signed transaction limits.")
            self.remaining += tx.gas_limit * tx.fee_cap - gas_used * price
            self.transactions.append(
                Transaction(
                    tx_hash=tx_hash,
                    block_number=block_number,
                    block_hash=block_hash,
                    gas_used=gas_used,
                    gas_limit=tx.gas_limit,
                    calldata_bytes=tx.calldata_bytes,
                    max_fee_per_gas_wei=tx.fee_cap,
                    effective_gas_price_wei=effective_gas_price,
                    confirmation_seconds=ended - tx.started,
                )
            )


def subprocess_env() -> dict[str, str]:
    return {"PATH": os.environ["PATH"], "HOME": str(Path.home()), "FOUNDRY_OFFLINE": "true"}


def build_artifact() -> RegistryArtifact:
    _ = subprocess.run(
        ["forge", "build", "--offline", "--root", "contracts"],
        cwd=ROOT,
        env=subprocess_env(),
        check=True,
        capture_output=True,
        timeout=60,
    )
    path = ROOT / "contracts/out/IntegrityRegistry.sol/IntegrityRegistry.json"
    return RegistryArtifact.model_validate_json(path.read_bytes())


class AnvilReply(BaseModel):
    jsonrpc: Literal["2.0"]
    id: Literal[1]
    result: None


@contextmanager
def local_anvil(confirmations: int) -> Generator[tuple[str, str]]:
    args = [
        "anvil",
        "--host",
        "127.0.0.1",
        "--port",
        "0",
        "--accounts",
        "0",
        "--no-cors",
        "--chain-id",
        str(ANVIL),
        "--base-fee",
        "100000000",
    ]
    if confirmations > 1:
        args.extend(["--block-time", "0.1"])
    with subprocess.Popen(
        args, env=subprocess_env(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    ) as proc:
        try:
            stream = proc.stdout
            assert stream is not None
            deadline = perf_counter() + 15
            output = b""
            while not (match := re.search(rb"Listening on (127\.0\.0\.1:\d+)\s", output)):
                left = deadline - perf_counter()
                if left <= 0 or not select([stream], [], [], left)[0]:
                    raise EvaluationError("Anvil listener timed out.")
                chunk = os.read(stream.fileno(), 4096)
                if not chunk:
                    raise EvaluationError("Anvil exited before opening its listener.")
                output += chunk
            url = "http://" + match[1].decode("ascii")
            payer = cast(LocalAccount, Account.create())
            with httpx.Client(trust_env=False, timeout=5) as client:
                for method, params in (
                    ("anvil_setLoggingEnabled", [False]),
                    ("anvil_setBalance", [payer.address, hex(WEI // 20)]),
                ):
                    response = client.post(
                        url,
                        json={
                            "jsonrpc": "2.0",
                            "id": 1,
                            "method": method,
                            "params": params,
                        },
                    )
                    _ = response.raise_for_status()
                    _ = AnvilReply.model_validate_json(response.content)
            yield url, payer.key.hex()
        finally:
            proc.terminate()
            try:
                _ = proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                _ = proc.wait()


@contextmanager
def connection(options: Options) -> Generator[tuple[str, str]]:
    if options.dry_run_anvil:
        with local_anvil(options.confirmations) as credentials:
            yield credentials
    else:
        url = os.getenv(options.rpc_url_env or "")
        key = os.getenv(options.private_key_env or "")
        if not url or not key:
            raise EvaluationError("Missing Sepolia RPC or signing key environment variable.")
        yield url, key


def registry_config(
    options: Options, url: str, key: str, chain_id: int, artifact: RegistryArtifact
) -> tuple[EvmConfig, DeployResult | None]:
    code_hash = artifact.runtime_code_sha256
    if code_hash is None:
        raise EvaluationError("Foundry artifact lacks registry runtime code.")
    deployed = None
    if options.registry is None:
        deployed = deploy_integrity_registry_detailed(
            url,
            key,
            artifact.bytecode,
            confirmations=options.confirmations,
            timeout_seconds=options.timeout,
            poll_interval_seconds=options.poll_interval,
        )
        if deployed.runtime_code_sha256 != code_hash or deployed.chain_id != chain_id:
            raise EvaluationError(
                "Deployed registry differs from the local build or selected chain."
            )
        address, start = deployed.address, deployed.block_number
    else:
        assert options.from_block is not None
        address, start = options.registry, options.from_block
    evm = EvmConfig(
        rpc_url=url,
        private_key_hex=key,
        chain_id=chain_id,
        registry_address=address,
        runtime_code_sha256=code_hash,
        from_block=start,
        confirmations=options.confirmations,
        log_chunk_size=options.log_chunk_size,
        timeout_seconds=options.timeout,
        poll_interval_seconds=options.poll_interval,
    )
    if deployed is None:
        # Both the current and the supplied historical code must match before publishing.
        _ = EvmIntegrityRegistryBackend(evm).snapshot("registry-check", block_number=start)
    return evm, deployed


def write_json(path: Path, data: object) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    _ = tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    _ = tmp.replace(path)


class Expected(BaseModel):
    v_hist: Verdict
    v_bind: Verdict
    v_claim: Verdict
    exit_code: int


def replay(directory: Path) -> tuple[TriAxisReport, float]:
    expected = Expected.model_validate_json((directory / "expected.json").read_bytes())
    start = perf_counter()
    process = subprocess.run(
        [
            str(Path(sys.executable).with_name("vmas")),
            "verify",
            "--bundle",
            str(directory / "bundle.json"),
            "--trust",
            str(directory / "trust.json"),
            "--plugin",
            "examples.flight_mas.plugin:build_plugin",
            "--json",
        ],
        cwd=ROOT,
        env=subprocess_env(),
        check=False,
        capture_output=True,
        timeout=120,
    )
    duration = perf_counter() - start
    report = CliVerifyOutput.model_validate_json(process.stdout).report
    actual = Expected(
        v_hist=report.v_hist.status,
        v_bind=report.v_bind.status,
        v_claim=report.v_claim.status,
        exit_code=process.returncode,
    )
    if actual != expected:
        raise EvaluationError(
            "Offline vmas verify did not match the expected verdicts or exit code."
        )
    return report, duration


def export_and_replay(run: Run, directory: Path) -> float:
    directory.mkdir(mode=0o700, parents=True)
    for name, model in (("bundle", run.bundle), ("trust", run.trust)):
        _ = (directory / f"{name}.json").write_text(
            model.model_dump_json() + "\n", encoding="utf-8"
        )
    write_json(
        directory / "expected.json",
        {"v_hist": "VERIFIED", "v_bind": "VERIFIED", "v_claim": "VERIFIED", "exit_code": 0},
    )
    report, duration = replay(directory)
    if report != run.report:
        raise EvaluationError("Offline replay differed from in-process verification.")
    return duration


def totals(transactions: Sequence[Transaction]) -> dict[str, int | float | None]:
    prices = [t.effective_gas_price_wei for t in transactions]
    return {
        "transaction_count": len(transactions),
        "total_gas_used": sum(t.gas_used for t in transactions),
        "total_calldata_bytes": sum(t.calldata_bytes for t in transactions),
        "confirmation_seconds": sum(t.confirmation_seconds for t in transactions),
        "total_fee_wei": None
        if None in prices
        else sum(t.gas_used * (t.effective_gas_price_wei or 0) for t in transactions),
    }


def run_policy(
    policy: CheckpointPolicy, evm: EvmConfig, guard: SpendingGuard, out_dir: Path
) -> dict[str, object]:
    from examples.flight_mas.attacks import Scenario
    from examples.flight_mas.runner import run_case

    offset = len(guard.transactions)
    start = perf_counter()
    run = asyncio.run(run_case(Scenario.NORMAL, evm=evm, policy=policy))
    elapsed = perf_counter() - start
    snapshot = run.bundle.snapshot
    transactions = guard.transactions[offset:]
    if snapshot is None or snapshot.ignored_registration_count or not transactions:
        raise EvaluationError("Missing or incomplete flight snapshot.")
    publications = [r.publication for r in snapshot.registrations]
    if len({tx.tx_hash for tx in transactions}) != len(transactions) or [
        (tx.tx_hash, tx.block_number, tx.block_hash) for tx in transactions
    ] != [(p.tx_hash, p.block_number, p.block_hash) for p in publications]:
        raise EvaluationError("The snapshot and confirmed transaction receipts disagree.")
    replay_seconds = export_and_replay(run, out_dir / "policies" / policy.value)
    metrics = totals(transactions)
    print(
        f"{policy.value} completed with {len(transactions)} transactions, "
        + f"{metrics['total_gas_used']} gas and {metrics['confirmation_seconds']:.3f} s "
        + "cumulative confirmation time. Offline verification passed.",
        flush=True,
    )
    return {
        **metrics,
        "wall_seconds": elapsed,
        "offline_verify_seconds": replay_seconds,
        "task_id": run.trust.task.task_id,
        "checkpoint_count": len(publications),
        "snapshot_block_number": snapshot.block_number,
        "snapshot_pin": run.trust.expected_snapshot_pin,
        "report": run.report.model_dump(mode="json"),
        "transactions": [t.model_dump() for t in transactions],
    }


class SameKeyRunner(Protocol):
    async def __call__(
        self,
        *,
        policy: CheckpointPolicy,
        evm: EvmConfig,
        export_dir: Path,
        allow_remote_registry: bool = False,
    ) -> dict[str, JsonValue]: ...


def same_key_runner() -> SameKeyRunner | None:
    module = "examples.flight_mas.baselines"
    try:
        baselines = importlib.import_module(module)
    except ModuleNotFoundError as exc:
        if exc.name != module:
            raise
        return None
    runner = cast(object, getattr(baselines, "run_same_key_comparison_async", None))
    return cast(SameKeyRunner, runner) if callable(runner) else None


def run_same_key(
    runner: SameKeyRunner,
    evm: EvmConfig,
    guard: SpendingGuard,
    root: Path,
    *,
    allow_remote_registry: bool,
) -> dict[str, object]:
    offset = len(guard.transactions)
    started = perf_counter()
    comparison = asyncio.run(
        runner(
            policy=CheckpointPolicy.SCOPE_CLOSE,
            evm=evm,
            export_dir=root,
            allow_remote_registry=allow_remote_registry,
        )
    )
    elapsed = perf_counter() - started
    txs = guard.transactions[offset:]
    report, duration = replay(root / "same_key_rewrite")
    if (
        not txs
        or comparison.get("checkpoint_count") != len(txs)
        or comparison.get("same_public_keys") is not True
        or comparison.get("root_hashes_differ") is not True
        or report.v_hist.status != Verdict.FALSIFIED
    ):
        raise EvaluationError("Same-key rewrite did not reproduce the anchored history conflict.")
    return {
        "status": "completed",
        "policy": CheckpointPolicy.SCOPE_CLOSE.value,
        "comparison_path": "same_key_rewrite/comparison.json",
        **totals(txs),
        "wall_seconds": elapsed,
        "offline_verify_seconds": duration,
        "report": report.model_dump(mode="json"),
        "transactions": [t.model_dump() for t in txs],
    }


def evaluate(options: Options) -> None:
    root = options.out_dir.resolve()
    if options.out_dir.is_symlink() or (
        root.exists() and (not root.is_dir() or any(root.iterdir()))
    ):
        raise EvaluationError("Choose a new or empty --out-dir to avoid mixing evidence.")
    same_key = same_key_runner() if options.include_same_key_rewrite else None
    if options.include_same_key_rewrite and same_key is None:
        print("Same-key comparison is unavailable in this checkout. Running the selected policies.")
    rewrite: dict[str, object] = {
        "status": "unavailable" if options.include_same_key_rewrite else "not_requested"
    }
    with connection(options) as (url, key):
        quote = account_quote(url, key, timeout_seconds=options.timeout)
        extra = POLICY_GAS[CheckpointPolicy.SCOPE_CLOSE] if same_key else 0
        budget = check_budget(options, quote, extra_gas=extra)
        print(f"Preflight passed. {budget.describe()}.", flush=True)
        # Fail before deploying if the local workflow or verification executable is missing.
        _ = importlib.import_module("examples.flight_mas.runner")
        if not Path(sys.executable).with_name("vmas").is_file():
            raise EvaluationError("The offline vmas verifier is missing.")
        artifact = build_artifact()
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        guard = SpendingGuard(quote.chain_id, budget)
        started = perf_counter()

        def persist_summary(
            evm_cfg: EvmConfig,
            deploy_info: dict[str, object] | None,
            policy_results: dict[str, dict[str, object]],
            rewrite_info: dict[str, object],
        ) -> dict[str, int | float | None]:
            current_metrics = totals(guard.transactions)
            write_json(
                root / "summary.json",
                {
                    "schema_version": 1,
                    "backend": "anvil" if options.dry_run_anvil else "sepolia",
                    "dry_run_anvil": options.dry_run_anvil,
                    "chain_id": evm_cfg.chain_id,
                    "registry_address": evm_cfg.registry_address,
                    "runtime_code_sha256": evm_cfg.runtime_code_sha256,
                    "from_block": evm_cfg.from_block,
                    "log_chunk_size": evm_cfg.log_chunk_size,
                    "confirmations": evm_cfg.confirmations,
                    "poll_interval_seconds": evm_cfg.poll_interval_seconds,
                    "timeout_seconds": evm_cfg.timeout_seconds,
                    "budget": budget.model_dump(mode="json"),
                    "deployment": deploy_info,
                    "policies": policy_results,
                    "same_key_rewrite": rewrite_info,
                    "totals": {**current_metrics, "wall_seconds": perf_counter() - started},
                },
            )
            return current_metrics

        with monitor_transactions(guard):
            evm, deployed = registry_config(options, url, key, quote.chain_id, artifact)
            deployment: dict[str, object] | None = None
            if deployed is not None:
                (tx,) = guard.transactions
                if tx.tx_hash != deployed.tx_hash or tx.gas_used != deployed.gas_used:
                    raise EvaluationError("Deployment receipt mismatch.")
                deployment = {**deployed.model_dump(), **tx.model_dump()}
                print(
                    f"Deployed registry {deployed.address} at block {deployed.block_number} "
                    + f"in transaction {deployed.tx_hash}.",
                    flush=True,
                )
            results: dict[str, dict[str, object]] = {}
            _ = persist_summary(evm, deployment, results, rewrite)
            for p in options.policies:
                results[p.value] = run_policy(p, evm, guard, root)
                _ = persist_summary(evm, deployment, results, rewrite)
            if same_key is not None:
                rewrite = run_same_key(
                    same_key,
                    evm,
                    guard,
                    root,
                    allow_remote_registry=not options.dry_run_anvil,
                )
        metrics = persist_summary(evm, deployment, results, rewrite)
    _ = subprocess.run(
        [sys.executable, "scripts/sanitize_repro.py", str(root)],
        cwd=ROOT,
        env=subprocess_env(),
        check=True,
        capture_output=True,
        timeout=60,
    )
    print(
        f"Screened evidence and created the manifest. Totals including deployment {json.dumps(metrics)}"
    )


def safe_exception(
    kind: type[BaseException], error: BaseException, _traceback: TracebackType | None
) -> None:
    # HTTP and validation exceptions can include credentials, provider responses and paths.
    if isinstance(error, EvaluationError):
        print(str(error), file=sys.stderr)
    elif isinstance(error, AnchorError):
        print(f"Anchor failure ({error.status}) {error.reason}", file=sys.stderr)
    else:
        print(
            f"Evaluation aborted ({kind.__name__}). No further transactions will be sent.",
            file=sys.stderr,
        )


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    sys.excepthook = safe_exception
    logging.disable(logging.CRITICAL)
    evaluate(parse_options())
