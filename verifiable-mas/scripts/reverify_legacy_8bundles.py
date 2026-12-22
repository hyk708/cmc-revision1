"""Replay archived booking histories and measure publication costs on isolated Anvil.

Run from the repository root with --legacy-runs-dir pointing to researcher-rule-selection/runs.
Only the snapshot registration set changes between verifier policies. All proof checkpoints,
including the declarations referenced by child scopes, remain in the off-chain package.
"""

from __future__ import annotations

import argparse
import json
import sys
from hashlib import sha256
from pathlib import Path
from time import monotonic, sleep
from typing import TYPE_CHECKING, Final

from pydantic import BaseModel, TypeAdapter

from verifiable_mas import core
from verifiable_mas.anchor import (
    CheckpointPolicy,
    compute_snapshot_pin,
    deploy_integrity_registry,
    task_key,
)
from verifiable_mas.verify import AxisVerdict, VerifierTrust, verify_history

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

if TYPE_CHECKING:
    import httpx

    from examples.flight_mas.bench import Range

RUNS: Final = tuple(f"{label}-{i:02}" for label in ("N", "F_A") for i in range(1, 5))


class LegacyPin(BaseModel):
    task: core.TaskBinding
    context: core.RunContext
    execution_id: str
    snapshot_sha256: str
    root_scope_id: str
    orchestrator_actor_id: str
    registry: tuple[core.RegisteredKey, ...]


def adapt_legacy(
    submitted: bytes, prior: bytes, pin_bytes: bytes
) -> tuple[core.ExecutionPackage, core.ChainSnapshot, VerifierTrust]:
    pin = LegacyPin.model_validate_json(pin_bytes)
    if sha256(prior).hexdigest() != pin.snapshot_sha256:
        raise ValueError("legacy snapshot SHA-256 mismatch")
    package = core.ExecutionPackage.model_validate_json(submitted)
    snapshot = core.ChainSnapshot.model_validate_json(prior)
    # Fail closed if a model default, conversion or duplicate key would change signed data.
    same_package = core.canonical_json(submitted) == core.package_bytes(package)
    same_snapshot = core.canonical_json(prior) == core.canonical_bytes(snapshot)
    if not same_package or not same_snapshot:
        raise ValueError("legacy wire bytes changed")
    trust = VerifierTrust(
        task=pin.task,
        context=pin.context,
        execution_id=pin.execution_id,
        root_scope_id=pin.root_scope_id,
        root_actor_id=pin.orchestrator_actor_id,
        registry=pin.registry,
        domain=snapshot.domain,
        expected_snapshot_pin=compute_snapshot_pin(snapshot),
    )
    return package, snapshot, trust


def terminal_snapshot(snapshot: core.ChainSnapshot) -> core.ChainSnapshot:
    closed = tuple(r for r in snapshot.registrations if r.checkpoint.header.closed)
    return snapshot.model_copy(update={"registrations": closed})


def verify_policies(
    package: core.ExecutionPackage, snapshot: core.ChainSnapshot, trust: VerifierTrust
) -> dict[str, AxisVerdict]:
    close = terminal_snapshot(snapshot)
    sparse = trust.model_copy(update={"expected_snapshot_pin": compute_snapshot_pin(close)})
    close_trust = sparse.model_copy(update={"checkpoint_policy": CheckpointPolicy.SCOPE_CLOSE})
    return {
        "per_event": verify_history(package, snapshot, trust),
        "scope_close": verify_history(package, close, close_trust),
        "scope_close_as_per_event": verify_history(package, close, sparse),
    }


class Transaction(BaseModel):
    hash: str
    to: str | None
    input: str


class Envelope(BaseModel):
    transaction: Transaction


class Block(BaseModel):
    transactions: list[Envelope]


class Info(BaseModel):
    transaction_hash: str
    gas_used: int
    contract_address: str | None


class Receipt(BaseModel):
    status: str
    cumulativeGasUsed: str


class Mined(BaseModel):
    block_hash: str
    block_number: int
    info: Info
    receipt: Receipt


class Archive(BaseModel):
    blocks: list[Block]
    transactions: list[Mined]


class Cost(BaseModel):
    transactions: int
    gas_used: int
    calldata_bytes: int


def calldata(task_id: str, digest: str, proof: bytes) -> bytes:
    from eth_abi.abi import encode
    from eth_hash.auto import keccak

    return keccak(b"publishPackage(bytes32,bytes32,bytes)")[:4] + encode(
        ["bytes32", "bytes32", "bytes"],
        [bytes.fromhex(task_key(task_id)), bytes.fromhex(digest), proof],
    )


def archived_costs(
    archive: Archive, snapshot: core.ChainSnapshot
) -> tuple[str, Cost, Cost, list[bytes]]:
    # Anvil serializes blocks and receipts in arbitrary order. These runs mine one tx per block.
    if any(len(b.transactions) > 1 for b in archive.blocks):
        raise ValueError("expected at most one transaction per block")
    txs = {t.transaction.hash: t.transaction for b in archive.blocks for t in b.transactions}
    receipts = {r.info.transaction_hash: r for r in archive.transactions}
    (deployment,) = (tx for tx in txs.values() if tx.to is None)
    address = snapshot.domain.registry_address.lower()
    if receipts[deployment.hash].info.contract_address != address:
        raise ValueError("registry deployment mismatch")
    seen = {deployment.hash}
    gas = size = terminal_gas = 0
    terminal: list[bytes] = []
    for reg in sorted(snapshot.registrations, key=lambda r: r.publication.index):
        pub, cp = reg.publication, reg.checkpoint
        tx = txs[pub.tx_hash]
        mined = receipts[tx.hash]
        data = bytes.fromhex(tx.input.removeprefix("0x"))
        if (
            tx.hash in seen
            or tx.to != address
            or mined.block_number != pub.block_number
            or mined.block_hash != pub.block_hash
            or mined.receipt.status != "0x1"
            or int(mined.receipt.cumulativeGasUsed, 16) != mined.info.gas_used
            or data
            != calldata(
                cp.header.scope.task.task_id, core.checkpoint_digest(cp), core.checkpoint_bytes(cp)
            )
        ):
            raise ValueError("archived transaction disagrees with published checkpoint")
        seen.add(tx.hash)
        gas += mined.info.gas_used
        size += len(data)
        if cp.header.closed:
            terminal.append(data)
            terminal_gas += mined.info.gas_used
    if (
        seen != txs.keys()
        or seen != receipts.keys()
        or len(seen) != len(archive.transactions)
        or len(seen) != sum(len(block.transactions) for block in archive.blocks)
    ):
        raise ValueError("unaccounted transaction in archive")
    per_event = Cost(transactions=len(snapshot.registrations), gas_used=gas, calldata_bytes=size)
    subset = Cost(
        transactions=len(terminal), gas_used=terminal_gas, calldata_bytes=sum(map(len, terminal))
    )
    return deployment.input, per_event, subset, terminal


class RpcReply[T](BaseModel):
    result: T


class ReplayReceipt(BaseModel):
    transactionHash: str
    to: str
    gasUsed: str
    status: str


def rpc[T](client: httpx.Client, method: str, params: list[object], schema: type[RpcReply[T]]) -> T:
    response = client.post("", json={"jsonrpc": "2.0", "method": method, "params": params, "id": 1})
    _ = response.raise_for_status()
    return schema.model_validate_json(response.content).result


def replay(deployment: str, code_hash: str, inputs: list[bytes]) -> Cost:
    import httpx

    from examples.flight_mas.anvil import anvil_registry

    # Never inherit VMAS_ANVIL_URL. Deploy the original bytecode on an isolated local chain.
    with (
        anvil_registry(ephemeral=True) as evm,
        httpx.Client(base_url=evm.rpc_url, trust_env=False) as client,
    ):
        if evm.private_key_hex is None:
            raise ValueError("missing ephemeral Anvil account")
        address, runtime, _ = deploy_integrity_registry(
            evm.rpc_url, evm.private_key_hex, deployment
        )
        if runtime != code_hash:
            raise ValueError("legacy runtime mismatch")
        payer = rpc(client, "eth_accounts", [], RpcReply[list[str]])[0]
        gas = 0
        for data in inputs:
            request = {
                "from": payer,
                "to": address,
                "data": "0x" + data.hex(),
                "gas": hex(10_000_000),
            }
            tx = rpc(client, "eth_sendTransaction", [request], RpcReply[str])
            deadline = monotonic() + 30
            while True:
                receipt = rpc(
                    client, "eth_getTransactionReceipt", [tx], RpcReply[ReplayReceipt | None]
                )
                if receipt is not None:
                    break
                if monotonic() >= deadline:
                    raise TimeoutError("Anvil publication timed out")
                sleep(0.01)
            if (
                receipt.status != "0x1"
                or receipt.transactionHash != tx
                or receipt.to.lower() != address
            ):
                raise ValueError("failed Anvil publication")
            gas += int(receipt.gasUsed, 16)
    return Cost(transactions=len(inputs), gas_used=gas, calldata_bytes=sum(map(len, inputs)))


class RunMetadata(BaseModel):
    condition: str


class RunReport(BaseModel):
    trial: str
    condition: str
    package_digest: str
    snapshot_sha256: str
    verdicts: dict[str, AxisVerdict]
    costs: dict[str, Cost]


def evaluate(run: Path) -> RunReport:
    metadata = RunMetadata.model_validate_json((run / "run.json").read_bytes())
    if metadata.condition != run.name.split("-")[0]:
        raise ValueError("archive condition and directory disagree")
    source = run / "inputs/sources"
    prior = (source / "proof_prior.json").read_bytes()
    package, snapshot, trust = adapt_legacy(
        (source / "proof_submitted.json").read_bytes(),
        prior,
        (source / "proof_pin.json").read_bytes(),
    )
    verdicts = verify_policies(package, snapshot, trust)
    mismatch = verdicts["scope_close_as_per_event"]
    if (
        verdicts["per_event"].status != core.Verdict.VERIFIED
        or verdicts["scope_close"].status != core.Verdict.VERIFIED
        or mismatch.status != core.Verdict.INSUFFICIENT
        or mismatch.reason != "missing_checkpoint"
    ):
        raise ValueError(f"{run.name}: unexpected history verdicts {verdicts}")
    archive = Archive.model_validate_json((run / "chain/anvil-state.json").read_bytes())
    deployment, per_event, subset, terminal = archived_costs(archive, snapshot)
    proof = core.build_public_proof(package)
    full = calldata(package.task.task_id, proof.package_digest, core.public_proof_bytes(proof))
    return RunReport(
        trial=run.name,
        condition=metadata.condition,
        package_digest=proof.package_digest,
        snapshot_sha256=sha256(prior).hexdigest(),
        verdicts=verdicts,
        costs={
            "full_package": replay(deployment, snapshot.domain.code_hash, [full]),
            "per_event": per_event,
            "scope_close": replay(deployment, snapshot.domain.code_hash, terminal),
            "archived_terminal_subset": subset,
        },
    )


def summarize(runs: list[RunReport]) -> dict[str, dict[str, Range]]:
    from examples.flight_mas.bench import Range

    return {
        name: {
            "gas_used": Range.from_values([run.costs[name].gas_used for run in runs]),
            "calldata_bytes": Range.from_values([run.costs[name].calldata_bytes for run in runs]),
        }
        for name in runs[0].costs
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    _ = parser.add_argument("--legacy-runs-dir", "--runs-dir", type=Path, required=True)
    _ = parser.add_argument("--out", type=Path, required=True)
    opts = TypeAdapter(dict[str, Path]).validate_python(vars(parser.parse_args()))
    runs = [evaluate(opts["legacy_runs_dir"] / name) for name in RUNS]
    if len({r.package_digest for r in runs}) != len(RUNS):
        raise ValueError("duplicate archived package")
    report = {
        "method": {
            "verification": "History only. SHA-256 checked against archived proof_pin, then SDK pins computed for the original and terminal-only registration sets. Registry trust is archive supplied.",
            "scope_close_as_per_event": "Terminal-only snapshot with the per-event verifier. Missing intermediate registrations leave history evidence insufficient.",
            "per_event": "Archived Anvil transactions matched by hash and checked against signed checkpoint calldata.",
            "scope_close": "Original terminal calldata replayed on a fresh local deployment of the archived registry.",
            "full_package": "One publishPackage of the canonical v2 public proof on a fresh local deployment of the archived registry.",
            "gas": "Successful publications only, excluding deployments. Each fresh counter starts at zero. The first SSTORE changes zero to nonzero. Later increments update a nonzero slot. Cold/warm access resets per transaction.",
            "archived_terminal_subset": "Terminal receipts within per_event already have a nonzero counter. This warm-state subset omits the first-write cost.",
            "statistics": "Sample standard deviation and inclusive Q3 minus Q1 over run totals.",
        },
        "runs": [r.model_dump(mode="json") for r in runs],
        "dispersion": {
            k: {m: v.model_dump() for m, v in group.items()} for k, group in summarize(runs).items()
        },
    }
    _ = opts["out"].write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
