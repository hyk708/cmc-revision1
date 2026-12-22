import subprocess
import sys
from collections.abc import Callable
from functools import partial
from hashlib import sha256
from pathlib import Path
from secrets import token_hex
from typing import cast

import httpx
import pytest
from eth_abi.abi import decode, encode
from eth_account.datastructures import SignedTransaction
from eth_account.signers.local import LocalAccount
from eth_account.types import TransactionDictType
from eth_hash.auto import keccak
from pydantic import BaseModel, JsonValue, TypeAdapter
from typer.testing import CliRunner

from verifiable_mas.anchor import (
    AnchorError,
    DeployResult,
    EvmConfig,
    EvmIntegrityRegistryBackend,
    compute_snapshot_pin,
    deploy_integrity_registry_detailed,
)
from verifiable_mas.anchor.evm import account_quote, monitor_transactions
from verifiable_mas.cli.main import app
from verifiable_mas.cli.schemas import CliDeployOutput, CliSnapshotOutput, RegistryArtifact
from verifiable_mas.core import ChainSnapshot, RegistryDomain, SignedCheckpoint

pytest_plugins = ("test_evm_anvil",)

type Checkpoint = Callable[[RegistryDomain, str, int], SignedCheckpoint]

_ADDRESS = "0x" + "ab" * 20
_BLOCK_HASH = "0x" + "cc" * 32
_MOCK_CONFIG = EvmConfig(
    rpc_url="http://mock.invalid",
    registry_address=_ADDRESS,
    chain_id=11_155_111,
    runtime_code_sha256=sha256(b"\x01").hexdigest(),
    private_key_hex=token_hex(32),
    from_block=100,
    log_chunk_size=50,
)


class Request(BaseModel):
    method: str
    params: list[JsonValue]


class MockChain:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.ranges: list[tuple[int, int]] = []
        self.transactions: list[TransactionDictType] = []
        self.raw: list[bytes] = []
        self.throttled: int = 0
        self.reject: bool = False
        self.base_fee: int | None = 123
        self.priority_unsupported: bool = False
        self.priority_unavailable: bool = False
        self.pending: int = 7
        self.balance: int = 5 * 10**16
        self.unmined: int = 0
        self.transient: list[int | None] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        data = Request.model_validate_json(request.content)
        method = data.method
        self.calls.append(method)
        reply: dict[str, object] = {"id": 1, "jsonrpc": "2.0"}
        if self.transient:
            status = self.transient.pop(0)
            if status is None:
                raise httpx.ReadTimeout("transport unavailable", request=request)
            return httpx.Response(status)
        if method == "eth_getLogs" and self.throttled > 0:
            self.throttled -= 1
            return httpx.Response(429)
        if method == "eth_sendRawTransaction" and self.reject:
            return httpx.Response(400)
        if method == "eth_maxPriorityFeePerGas" and self.priority_unavailable:
            return httpx.Response(503)
        if method == "eth_maxPriorityFeePerGas" and self.priority_unsupported:
            reply["error"] = {"code": -32601, "message": "Method not found"}
        else:
            reply["result"] = self.result(method, data.params)
        return httpx.Response(200, json=reply)

    def result(self, method: str, params: list[JsonValue]) -> object:
        match method:
            case "eth_chainId":
                return hex(_MOCK_CONFIG.chain_id)
            case "eth_getBalance":
                return hex(self.balance)
            case "eth_getCode":
                return "0x01"
            case "eth_blockNumber":
                return hex(220)
            case "eth_getBlockByNumber":
                block = {"number": hex(220), "hash": _BLOCK_HASH}
                if self.base_fee is not None:
                    block["baseFeePerGas"] = hex(self.base_fee)
                return block
            case "eth_getLogs":
                filters = TypeAdapter(dict[str, JsonValue]).validate_python(params[0])
                start, end = filters["fromBlock"], filters["toBlock"]
                assert isinstance(start, str) and isinstance(end, str)
                self.ranges.append((int(start, 16), int(end, 16)))
                return []
            case "eth_estimateGas":
                return hex(200_000)
            case "eth_getTransactionCount":
                assert params[1] == "pending"
                return hex(self.pending)
            case "eth_maxPriorityFeePerGas":
                return hex(17)
            case "eth_gasPrice":
                return hex(37)
            case "eth_sendRawTransaction":
                assert isinstance(params[0], str)
                raw = bytes.fromhex(params[0][2:])
                self.raw.append(raw)
                return "0x" + keccak(raw).hex()
            case "eth_getTransactionReceipt":
                if self.unmined:
                    self.unmined -= 1
                    return None
                assert isinstance(params[0], str)
                return self.receipt(params[0])
            case _:
                pytest.fail(f"Unexpected RPC method {method}")

    def receipt(self, tx: str) -> dict[str, object]:
        data = self.transactions[-1]["data"]
        assert isinstance(data, bytes)
        key, digest, proof = cast(
            tuple[bytes, bytes, bytes], decode(["bytes32", "bytes32", "bytes"], data[4:])
        )
        event = keccak(b"PackagePublished(uint256,address,bytes32,bytes32,bytes)")
        location = {"transactionHash": tx, "blockHash": _BLOCK_HASH, "blockNumber": hex(220)}
        log = {
            **location,
            "address": _ADDRESS,
            "topics": ["0x" + event.hex(), "0x" + "00" * 32, "0x" + "00" * 32, "0x" + key.hex()],
            "data": "0x" + encode(["bytes32", "bytes"], [digest, proof]).hex(),
            "logIndex": "0x0",
        }
        return {
            **location,
            "status": "0x1",
            "contractAddress": None,
            "logs": [log],
            "gasUsed": hex(180_000),
        }


@pytest.fixture
def chain(monkeypatch: pytest.MonkeyPatch) -> MockChain:
    rpc = MockChain()
    sign = LocalAccount.sign_transaction

    def record(account: LocalAccount, tx: TransactionDictType) -> SignedTransaction:
        rpc.transactions.append(tx.copy())
        return sign(account, tx)

    monkeypatch.setattr(LocalAccount, "sign_transaction", record)
    monkeypatch.setattr(httpx, "Client", partial(httpx.Client, transport=httpx.MockTransport(rpc)))
    return rpc


def test_chunked_get_logs_and_429_retry(chain: MockChain, monkeypatch: pytest.MonkeyPatch) -> None:
    chain.throttled = 2
    delays: list[float] = []
    monkeypatch.setattr("verifiable_mas.anchor.evm.sleep", delays.append)
    backend = EvmIntegrityRegistryBackend(_MOCK_CONFIG)
    snap = backend.snapshot("task")
    assert snap.registrations == () and snap.block_number == 220
    assert chain.calls.count("eth_getLogs") == 5
    assert chain.ranges == [(100, 149), (150, 199), (200, 220)]
    assert delays == [0.1, 0.2]
    future = EvmIntegrityRegistryBackend(_MOCK_CONFIG.model_copy(update={"from_block": 221}))
    assert future.snapshot("task").registrations == ()
    assert chain.calls.count("eth_getLogs") == 5


def test_nonce_monotonic_under_stale_pending(chain: MockChain, checkpoint: Checkpoint) -> None:
    backend = EvmIntegrityRegistryBackend(_MOCK_CONFIG)
    for i in range(1, 4):
        _ = backend.publish_checkpoint(checkpoint(backend.domain, "task", i))
    assert [tx["nonce"] for tx in chain.transactions] == [7, 8, 9]
    chain.reject = True
    with pytest.raises(AnchorError, match="rpc_failed:eth_sendRawTransaction") as error:
        _ = backend.publish_checkpoint(checkpoint(backend.domain, "task", 4))
    assert error.value.status == "INSUFFICIENT"
    chain.reject = False
    _ = backend.publish_checkpoint(checkpoint(backend.domain, "task", 4))
    assert [tx["nonce"] for tx in chain.transactions[-2:]] == [10, 7]
    chain.pending = 20
    _ = backend.publish_checkpoint(checkpoint(backend.domain, "task", 5))
    assert chain.transactions[-1]["nonce"] == 20


def test_eip1559_fee_tx_and_legacy_fallback(chain: MockChain, checkpoint: Checkpoint) -> None:
    backend = EvmIntegrityRegistryBackend(_MOCK_CONFIG)
    _ = backend.publish_checkpoint(checkpoint(backend.domain, "task", 1))
    tx = chain.transactions[-1]
    assert tx["type"] == chain.raw[-1][0] == 2
    assert tx["maxFeePerGas"] == 2 * 123 + 17
    assert tx["maxPriorityFeePerGas"] == 17 and "gasPrice" not in tx
    chain.priority_unsupported = True
    _ = backend.publish_checkpoint(checkpoint(backend.domain, "task", 2))
    tx = chain.transactions[-1]
    assert tx["maxPriorityFeePerGas"] == 1_000_000_000
    assert tx["maxFeePerGas"] == 2 * 123 + 1_000_000_000
    chain.base_fee = None
    _ = backend.publish_checkpoint(checkpoint(backend.domain, "task", 3))
    chain.base_fee = 123
    legacy = EvmIntegrityRegistryBackend(_MOCK_CONFIG.model_copy(update={"eip1559": False}))
    _ = legacy.publish_checkpoint(checkpoint(legacy.domain, "task", 1))
    for signed, raw in zip(chain.transactions[-2:], chain.raw[-2:], strict=True):
        assert raw[0] >= 0xC0 and signed["gasPrice"] == 37
        assert not {"type", "maxFeePerGas", "maxPriorityFeePerGas"}.intersection(signed)
    assert chain.calls.count("eth_maxPriorityFeePerGas") == 2


def test_priority_rpc_transport_failure_does_not_trigger_fallback(
    chain: MockChain, checkpoint: Checkpoint, monkeypatch: pytest.MonkeyPatch
) -> None:
    delays: list[float] = []
    monkeypatch.setattr("verifiable_mas.anchor.evm.sleep", delays.append)
    chain.priority_unavailable = True
    backend = EvmIntegrityRegistryBackend(_MOCK_CONFIG)
    with pytest.raises(AnchorError, match="eth_maxPriorityFeePerGas") as error:
        _ = backend.publish_checkpoint(checkpoint(backend.domain, "task", 1))
    assert error.value.status == "INSUFFICIENT"
    assert len(delays) == 3 and not chain.transactions
    assert "eth_sendRawTransaction" not in chain.calls


def test_rpc_failure_is_bounded_and_redacted(
    chain: MockChain, monkeypatch: pytest.MonkeyPatch
) -> None:
    delays: list[float] = []
    monkeypatch.setattr("verifiable_mas.anchor.evm.sleep", delays.append)
    chain.throttled = 4
    with pytest.raises(AnchorError) as error:
        _ = EvmIntegrityRegistryBackend(_MOCK_CONFIG).snapshot("task")
    assert chain.calls.count("eth_getLogs") == 4 and delays == [0.1, 0.2, 0.4]
    assert error.value.status == "INSUFFICIENT"
    assert _MOCK_CONFIG.rpc_url not in str(error.value)


def test_retries_transport_and_gateway_failures_and_polls_receipts(
    chain: MockChain, checkpoint: Checkpoint, monkeypatch: pytest.MonkeyPatch
) -> None:
    delays: list[float] = []
    monkeypatch.setattr("verifiable_mas.anchor.evm.sleep", delays.append)
    chain.transient = [None, 502, 503, 504]
    chain.unmined = 2
    config = _MOCK_CONFIG.model_copy(update={"max_rpc_retries": 4, "poll_interval_seconds": 0.25})
    backend = EvmIntegrityRegistryBackend(config)
    _ = backend.publish_checkpoint(checkpoint(backend.domain, "task", 1))
    assert delays == [0.1, 0.2, 0.4, 0.8, 0.25, 0.25]
    assert chain.calls.count("eth_getTransactionReceipt") == 3
    chain.transient = [503]
    disabled = _MOCK_CONFIG.model_copy(update={"max_rpc_retries": 0})
    with pytest.raises(AnchorError) as error:
        _ = EvmIntegrityRegistryBackend(disabled)
    assert error.value.status == "INSUFFICIENT"
    assert len(delays) == 6


def test_live_budget_stops_before_send_and_rechecks_fee_spikes(
    chain: MockChain, checkpoint: Checkpoint, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(sys, "path", [str(Path(__file__).resolve().parents[2]), *sys.path])
    from scripts import run_sepolia_eval as evaluation

    assert _MOCK_CONFIG.private_key_hex is not None
    monkeypatch.setenv("MOCK_CHAIN", _MOCK_CONFIG.rpc_url)
    monkeypatch.setenv("MOCK_PAYER", _MOCK_CONFIG.private_key_hex)
    # The guard must run even when the apparent balance alone covers the estimate.
    args = [
        "--rpc-url-env",
        "MOCK_CHAIN",
        "--private-key-env",
        "MOCK_PAYER",
        "--out-dir",
        str(tmp_path / "evidence"),
        "--policies",
        "per_event,transition,scope_close",
    ]
    options = evaluation.parse_options(args)
    assert list(options.policies) == ["scope_close", "transition", "per_event"]
    chain.base_fee = 500_000_000
    estimate = 25_200_000 * (2 * chain.base_fee + 17)
    with pytest.raises(evaluation.EvaluationError, match="Budget guard") as error:
        evaluation.evaluate(evaluation.parse_options([*args, "--max-budget-eth", "0.001"]))
    assert _MOCK_CONFIG.private_key_hex not in str(error.value)
    assert _MOCK_CONFIG.rpc_url not in str(error.value)
    chain.balance = estimate * 6 // 5 - 1
    with pytest.raises(evaluation.EvaluationError, match="20% reserve"):
        evaluation.evaluate(options)
    assert (
        chain.calls
        == [
            "eth_chainId",
            "eth_getBalance",
            "eth_getBlockByNumber",
            "eth_maxPriorityFeePerGas",
        ]
        * 2
    )
    assert not options.out_dir.exists() and not chain.transactions
    chain.balance += 1
    quote = account_quote(_MOCK_CONFIG.rpc_url, _MOCK_CONFIG.private_key_hex)
    budget = evaluation.check_budget(options, quote)
    assert budget.estimated_wei == estimate
    reused = evaluation.parse_options([*args, "--registry", _ADDRESS, "--from-block", "100"])
    assert evaluation.check_budget(reused, quote).estimated_gas == 24_800_000
    guard = evaluation.SpendingGuard(quote.chain_id, budget)
    backend = EvmIntegrityRegistryBackend(_MOCK_CONFIG)
    chain.base_fee = 10**12
    with (
        monitor_transactions(guard),
        pytest.raises(evaluation.EvaluationError, match="Signed maximum"),
    ):
        _ = backend.publish_checkpoint(checkpoint(backend.domain, "task", 1))
    assert "eth_sendRawTransaction" not in chain.calls
    assert guard.remaining == estimate


@pytest.fixture
def artifact(tmp_path: Path) -> Path:
    root = Path(__file__).resolve().parents[2] / "contracts"
    relative = Path("IntegrityRegistry.sol/IntegrityRegistry.json")
    path = root / "out" / relative
    if not path.exists():
        _ = subprocess.run(
            [
                "forge",
                "build",
                "--offline",
                "--root",
                str(root),
                "--out",
                str(tmp_path / "out"),
                "--cache-path",
                str(tmp_path / "cache"),
            ],
            check=True,
            capture_output=True,
        )
        path = tmp_path / "out" / relative
    return path


def test_cli_deploy_rejects_invalid_settings_before_signing(
    chain: MockChain, artifact: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _MOCK_CONFIG.private_key_hex is not None
    args = [
        "anchor",
        "deploy",
        "--rpc-url",
        _MOCK_CONFIG.rpc_url,
        "--private-key-env",
        "MOCK_PAYER",
        "--artifact",
        str(artifact),
    ]
    monkeypatch.delenv("MOCK_PAYER", raising=False)
    runner = CliRunner()
    assert runner.invoke(app, args).exit_code == 1
    monkeypatch.setenv("MOCK_PAYER", _MOCK_CONFIG.private_key_hex)
    for flag, invalid in (("--confirmations", "0"), ("--timeout", "nan"), ("--poll-interval", "0")):
        result = runner.invoke(app, [*args, flag, invalid])
        assert result.exit_code != 0 and not result.stdout
        assert _MOCK_CONFIG.rpc_url not in result.output
        assert _MOCK_CONFIG.private_key_hex not in result.output
    assert not chain.calls and not chain.transactions


def config_for(registry: EvmConfig, deploy: DeployResult) -> EvmConfig:
    assert deploy.chain_id == registry.chain_id
    assert deploy.runtime_code_sha256 == registry.runtime_code_sha256
    assert deploy.gas_used > 0 and deploy.block_number > 0
    assert deploy.address != registry.registry_address
    return registry.model_copy(
        update={
            "registry_address": deploy.address,
            "from_block": deploy.block_number,
            "log_chunk_size": 2,
        }
    )


def test_deploy_detailed_and_from_block_on_anvil(
    registry: EvmConfig, checkpoint: Checkpoint, artifact: Path
) -> None:
    build = RegistryArtifact.model_validate_json(artifact.read_bytes())
    assert registry.private_key_hex is not None
    deployment = deploy_integrity_registry_detailed(
        registry.rpc_url,
        registry.private_key_hex,
        build.bytecode,
        confirmations=1,
        timeout_seconds=15,
        poll_interval_seconds=0.02,
    )
    backend = EvmIntegrityRegistryBackend(config_for(registry, deployment))
    records = tuple(
        backend.publish_checkpoint(checkpoint(backend.domain, "task", i)) for i in range(1, 4)
    )
    heights = [r.publication.block_number for r in records]
    assert deployment.block_number < heights[0] < heights[1] < heights[2]
    snapshot = backend.snapshot("task")
    assert snapshot.registrations == records
    backend.confirm_snapshot(snapshot)
    assert backend.snapshot("task", block_number=deployment.block_number - 1).registrations == ()


def test_cli_anchor_deploy_and_snapshot_from_block(
    registry: EvmConfig,
    checkpoint: Checkpoint,
    artifact: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    assert registry.private_key_hex is not None
    monkeypatch.setenv("TEST_PAYER", registry.private_key_hex)
    runner = CliRunner()
    common = [
        "--rpc-url",
        registry.rpc_url,
        "--timeout",
        "15",
        "--confirmations",
        "1",
        "--poll-interval",
        "0.02",
    ]
    result = runner.invoke(
        app,
        [
            "anchor",
            "deploy",
            *common,
            "--private-key-env",
            "TEST_PAYER",
            "--artifact",
            str(artifact),
        ],
    )
    assert result.exit_code == 0, result.output
    assert registry.private_key_hex not in result.output and registry.rpc_url not in result.output
    deployment = CliDeployOutput.model_validate_json(result.stdout)
    backend = EvmIntegrityRegistryBackend(config_for(registry, deployment))
    first = backend.publish_checkpoint(checkpoint(backend.domain, "cli", 1))
    second = backend.publish_checkpoint(checkpoint(backend.domain, "cli", 2))
    path = tmp_path / "snapshot.json"
    result = runner.invoke(
        app,
        [
            "anchor",
            "snapshot",
            *common,
            "--registry",
            deployment.address,
            "--chain-id",
            str(deployment.chain_id),
            "--code-hash",
            deployment.runtime_code_sha256,
            "--task-id",
            "cli",
            "--from-block",
            str(first.publication.block_number + 1),
            "--log-chunk-size",
            "1",
            "--out",
            str(path),
        ],
    )
    assert result.exit_code == 0, result.output
    summary = CliSnapshotOutput.model_validate_json(result.stdout)
    snapshot = ChainSnapshot.model_validate_json(path.read_bytes())
    assert snapshot.registrations == (second,)
    assert summary.registration_count == 1
    assert summary.snapshot_pin == compute_snapshot_pin(snapshot)
